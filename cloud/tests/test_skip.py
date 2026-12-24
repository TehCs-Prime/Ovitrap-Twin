"""The Skip button, at the real demo speed: 1 second is 1 minute."""
import pytest

from app import live_twin
from app.config import Settings
from conftest import Server
from fake_trap import FakeTrap
from test_drain import NO_EGGS, STAFF, ours, press, send_photo
from test_interval import send
from test_live_twin import FIRST, PENANG


def skip(server, headers=STAFF, device="fake-trap-01"):
    return server.client.post("/api/v1/skip", data={"device_id": device}, headers=headers)


@pytest.fixture
def demo(tmp_path):
    return Server(tmp_path, Settings)


@pytest.fixture
def filled(demo):
    demo.storage.save_twin("fake-trap-01", live_twin.start(PENANG, PENANG * 100, FIRST))
    trap = FakeTrap("normal", seed=1)
    send(demo, trap, 5)
    send(demo, trap, 15)
    return trap


def test_whole_demo_in_a_minute(demo, filled):
    send_photo(demo)
    before = ours(demo)
    hours = skip(demo).json()["skipped_hours"]
    after = ours(demo)
    assert after["alert"]["kind"] == "near_hatching" and 0.9 < after["days_to_hatch"] <= 1
    # Everything moved by the same time, with the normal formulas.
    assert before["days_to_hatch"] - after["days_to_hatch"] == pytest.approx(hours / 24, abs=0.06)
    assert before["days_to_safety_drain"] - after["days_to_safety_drain"] == pytest.approx(hours / 24, abs=0.2)
    assert after["days_since_service"] == pytest.approx(hours / 24, abs=0.1)
    assert after["missed_hours"] < 0.5  # skipped time is not missed time
    assert demo.state()["population"]["trap_hours"] == hours
    assert after["decisions"][0] | {"time": 0} == {"alert": f"{hours / 24:.1f} days",
                                                   "decision": "skip", "who": "Aina", "time": 0}
    send(demo, filled, 15)
    assert filled.led == "red"
    press(demo, "allow")
    seconds = 0
    while ours(demo)["phase"] != "EMPTY":
        send(demo, filled, 5)
        seconds += 5
        assert seconds < 40
    press(demo, "allow")
    send(demo, filled, 15)
    send(demo, filled, 15)
    assert ours(demo)["days_since_service"] < 0.1  # the new stick starts from 0


def test_skip_gives_the_same_growth_as_waiting(tmp_path):
    grown = []
    for name in ("skip", "wait"):
        server, trap = Server(tmp_path / name, Settings), FakeTrap("normal", seed=1)
        trap.water_temp = 29.0
        send(server, trap, 5)
        send_photo(server)
        if name == "skip":
            hours = skip(server).json()["skipped_hours"]
        else:
            for _ in range(4 * hours):
                send(server, trap, 15)
        grown.append(server.storage.load_trap("fake-trap-01")["eggs"]["grown"])
    assert grown[0] == pytest.approx(grown[1], rel=0.03)  # waiting: the water changes a little


def test_second_skip_drains_the_trap_by_itself(demo, filled):
    send_photo(demo)
    skip(demo)
    press(demo, "wait")
    assert skip(demo).status_code == 200
    assert ours(demo)["drain_reason"].startswith("safety limit")
    send(demo, filled, 15)
    assert filled.drain_state == "draining" and filled.led == "blue"
    assert skip(demo).status_code == 409


def test_skip_is_refused_when_there_is_nothing_to_skip_to(demo, tmp_path):
    assert "water" in skip(demo).json()["detail"]  # no reading yet
    trap = FakeTrap("normal", seed=1)
    send(demo, trap, 5)
    assert "photo" in skip(demo).json()["detail"]
    send_photo(demo, NO_EGGS)
    assert "photo" in skip(demo).json()["detail"]
    send_photo(demo)
    assert skip(demo, headers={}).status_code == 401
    assert skip(demo, device="trap-99").status_code == 404
    trap.scenario = "probe_unplugged"
    send(demo, trap, 15)
    assert "water temperature sensor fault" in skip(demo).json()["detail"]
    trap.scenario = "normal"
    send(demo, trap, 15)
    demo.clock.advance(60)
    assert "offline" in skip(demo).json()["detail"]
    assert ours(demo)["alert"] is None and ours(demo)["decisions"] == []


def test_no_skip_in_real_use(tmp_path):
    server, trap = Server(tmp_path, Settings, demo_mode=False), FakeTrap("normal", seed=1)
    send(server, trap, 900)
    send_photo(server)
    assert skip(server).status_code == 409


def test_skip_gives_up_when_larvae_hardly_grow(demo, filled):
    send_photo(demo)
    filled.water_temp = 58.0
    send(demo, filled, 15)
    before = ours(demo)
    assert before["alert"]  # eggs still grow in the formula, so the next event is the limit
    reply = skip(demo)
    assert reply.status_code == 409 and "hardly grow" in reply.json()["detail"]
    assert ours(demo)["decisions"] == before["decisions"]
