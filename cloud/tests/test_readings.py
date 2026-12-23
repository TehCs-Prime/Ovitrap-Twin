import copy

import pytest

# The agreed example message.
EXAMPLE = {
    "device_id": "trap-01", "seq": 1042, "uptime_ms": 5210000,
    "raw": {
        "water_temp_c": [28.4, 28.5, -127.0, 28.4, 28.4], "air_temp_c": [29.0, 29.0, 29.0],
        "humidity_pct": [74, 74, 75], "water_level_adc": [1810, 1822, 1815, 1809, 1818],
    },
    "clean": {"water_temp_c": 28.4, "air_temp_c": 29.0, "humidity_pct": 74, "water_level_adc": 1815},
    "drain_state": "closed", "led": "off", "last_command_id": "cmd-0031",
}


def test_example_message_and_reply(server):
    first = server.storage.add_command("trap-01", "SET_LED", "red")
    second = server.storage.add_command("trap-01", "DRAIN")
    reply = server.post(EXAMPLE)
    assert reply.status_code == 200
    assert reply.json() == {
        "ok": True, "server_time": "2026-12-28T10:00:00+08:00", "interval_s": 5,
        "commands": [{"id": first, "type": "SET_LED", "value": "red"}, {"id": second, "type": "DRAIN"},
                     # The server adds this itself: the trap is fine, but its LED is off.
                     {"id": "cmd-0003", "type": "SET_LED", "value": "green"}],
    }


def test_raw_message_is_stored_unchanged(server):
    server.post(EXAMPLE)
    assert server.storage.latest_reading()["message"] == EXAMPLE


@pytest.mark.parametrize("key", ["", "wrong"])
def test_wrong_key_is_refused_and_not_stored(server, key):
    assert server.post(EXAMPLE, key=key).status_code == 401
    assert server.storage.latest_reading() is None


@pytest.mark.parametrize("change", [
    {"led": "yellow"}, {"drain_state": "half"}, {"extra": 1}, {"seq": -1},
    {"raw": {}}, {"device_id": ""},
])
def test_wrong_format_is_refused(server, change):
    assert server.post(copy.deepcopy(EXAMPLE) | change).status_code == 422
    assert server.storage.latest_reading() is None


def test_command_repeats_until_done(server):
    done = server.storage.add_command("trap-01", "SET_LED", "blue")
    later = server.storage.add_command("trap-01", "DRAIN")
    other = server.storage.add_command("trap-02", "DRAIN")

    def sent(last_id):
        reply = server.post(EXAMPLE | {"last_command_id": last_id}).json()
        # Leave out the LED commands that the server adds itself.
        return [c["id"] for c in reply["commands"] if c["id"] in (done, later, other)]

    assert sent(None) == [done, later]
    assert sent(None) == [done, later]
    assert sent("cmd-9999") == [done, later]  # an ID we never sent changes nothing
    assert sent(other) == [done, later]       # nor does another trap's ID
    assert sent(done) == [later]
    assert sent(None) == [later]              # a restarted trap does not redo old commands
    assert sent(later) == []


def test_data_survives_a_restart(server, tmp_path):
    from app.storage.local import LocalStorage
    server.post(EXAMPLE)
    assert LocalStorage(tmp_path).latest_reading()["message"]["seq"] == 1042
