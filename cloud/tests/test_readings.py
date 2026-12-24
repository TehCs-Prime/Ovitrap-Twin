import copy

import pytest

from fake_trap import FakeTrap
from test_drain import send_photo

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
    assert server.storage.latest_reading("trap-01")["message"] == EXAMPLE


@pytest.mark.parametrize("key", ["", "wrong"])
def test_wrong_key_is_refused_and_not_stored(server, key):
    assert server.post(EXAMPLE, key=key).status_code == 401
    assert server.storage.latest_reading("trap-01") is None


@pytest.mark.parametrize("change", [
    {"led": "yellow"}, {"drain_state": "half"}, {"extra": 1}, {"seq": -1},
    {"raw": {}}, {"device_id": ""},
])
def test_wrong_format_is_refused(server, change):
    assert server.post(copy.deepcopy(EXAMPLE) | change).status_code == 422
    assert server.storage.latest_reading("trap-01") is None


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
    assert LocalStorage(tmp_path).latest_reading("trap-01")["message"]["seq"] == 1042


def test_the_working_on_the_page_gives_the_same_answer_as_the_twin(server):
    from app import twin
    trap = FakeTrap("normal", seed=1)
    server.run(trap, 2)
    send_photo(server)
    server.run(trap, 6)
    state = server.state()
    clock, growth = state["working"]["egg_clock"], state["working"]["growth"]
    curve = {point["water"]: point for point in state["working"]["growth_curve"]}
    assert curve[24]["egg"] == round(100 * twin.egg_growth(24), 1)
    days = (100 - clock["grown_pct"]) / clock["per_day_pct"]
    assert days == pytest.approx(state["our_trap"]["days_to_hatch"], abs=0.1)
    # Without gaps both egg clocks agree: egg days left + larva days - 1 = days to the safety drain.
    safety = days + growth["larva"]["days"] - state["working"]["pupa_margin_days"]
    assert safety == pytest.approx(state["our_trap"]["days_to_safety_drain"], abs=0.3)
    assert growth["egg"]["days"] == pytest.approx(100 / growth["egg"]["per_day_pct"], abs=0.1)


@pytest.mark.parametrize("scenario", ["probe_unplugged", "dry"])
def test_no_growth_rate_without_a_water_temperature(server, scenario):
    server.run(FakeTrap(scenario, seed=1), 2)
    assert server.state()["working"]["growth"] is None
