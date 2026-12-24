"""How often a trap sends: fast in the demo, slow in real use, fast while it drains."""
from app.config import Settings
from conftest import Server
from fake_trap import FakeTrap
from test_drain import ours, press, send_photo


def send(server, trap, seconds):
    """Let time pass, send one reading and do what the server answers."""
    server.clock.advance(seconds)
    trap.tick(seconds)
    reply = server.post(trap.build_message()).json()
    trap.interval_s = reply["interval_s"]
    trap.run_commands(reply["commands"])
    return reply["interval_s"]


def raw_sizes(server):
    raw = server.storage.latest_reading("fake-trap-01")["message"]["raw"]
    return [len(raw[name]) for name in ("water_temp_c", "air_temp_c", "humidity_pct")]


def test_demo_sends_15_measurements_every_15_seconds(tmp_path):
    server, trap = Server(tmp_path, Settings), FakeTrap("normal", seed=1)
    for _ in range(3):
        assert send(server, trap, 15) == 15
    assert raw_sizes(server) == [15, 7, 7]  # the DHT11 needs 2 seconds for each value
    assert ours(server)["days_since_service"] * 24 * 60 < 60  # 30 s is 30 twin minutes
    server.clock.advance(44)
    assert server.state()["trap"]["online"]
    server.clock.advance(2)
    assert not server.state()["trap"]["online"]


def test_real_use_from_filling_to_an_empty_trap(tmp_path):
    server, trap = Server(tmp_path, Settings, demo_mode=False), FakeTrap("normal", seed=1)
    assert send(server, trap, 900) == 900
    assert raw_sizes(server)[0] == 5  # a trap starts fast, until the server answers
    send_photo(server)
    readings = 1
    while not ours(server)["alert"]:
        assert send(server, trap, 900) == 900
        readings += 1
        assert readings < 400
    assert raw_sizes(server) == [15, 15, 15]
    # At 29 C eggs hatch after 3.2 days, so the alert comes after 2.2 days of 96 readings.
    assert 200 < readings < 220
    assert ours(server)["missed_hours"] < 0.5  # 15 minutes between readings is not a gap

    press(server, "allow")
    assert send(server, trap, 5) == 5  # fast now
    seconds = 5
    while ours(server)["phase"] != "EMPTY":
        send(server, trap, 5)
        seconds += 5
        assert seconds < 60
    assert send(server, trap, 5) == 900  # slow again


def test_offline_after_three_missed_readings(tmp_path):
    server, trap = Server(tmp_path, Settings, demo_mode=False), FakeTrap("normal", seed=1)
    send(server, trap, 900)
    server.clock.advance(44 * 60)
    assert server.state()["trap"]["online"]
    server.clock.advance(2 * 60)
    assert not server.state()["trap"]["online"]
