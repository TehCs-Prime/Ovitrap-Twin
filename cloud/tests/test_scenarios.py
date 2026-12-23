"""Each fake trap scenario must show correct values in /api/v1/state."""
import pytest

from fake_trap import SCENARIOS, FakeTrap


def run(server, scenario, rounds=3):
    trap = FakeTrap(scenario, seed=1)
    server.run(trap, rounds)
    return trap, server.state()


def test_before_any_reading(server):
    state = server.state()
    assert state["trap"] is None
    assert state["blocked_by"] == ["no reading received yet"]


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_fake_trap_is_labelled_and_agrees_with_the_server(server, scenario):
    _, state = run(server, scenario, rounds=6)
    assert state["trap"]["simulated"] is True
    assert not any(s["differs_from_trap"] for s in state["trap"]["sensors"].values())


@pytest.mark.parametrize("scenario, low, high", [("normal", 28, 30), ("hot", 37, 39), ("cool", 23, 25)])
def test_temperature_scenarios(server, scenario, low, high):
    _, state = run(server, scenario)
    water = state["trap"]["sensors"]["water_temp_c"]
    assert low <= water["value"] <= high
    assert water["status"] == "ok"
    assert state["trap"]["level_state"] == "normal"
    assert state["trap"]["online"] and state["sensor_ready"]


def test_one_bad_sample_is_shown_as_rejected(server):
    _, state = run(server, "normal", rounds=5)
    water = state["trap"]["sensors"]["water_temp_c"]
    assert water["rejected"] == [{"value": -127.0, "reason": "probe disconnected"}]
    assert water["status"] == "ok"


def test_dry(server):
    _, state = run(server, "dry")
    assert state["trap"]["level_state"] == "dry"
    assert state["trap"]["sensors"]["water_temp_c"]["status"] == "not in water"
    assert not state["sensor_ready"]


def test_flooded(server):
    _, state = run(server, "flooded")
    assert state["trap"]["level_state"] == "flooded"
    assert state["sensor_ready"]


def test_probe_unplugged(server):
    _, state = run(server, "probe_unplugged")
    water = state["trap"]["sensors"]["water_temp_c"]
    assert water["value"] is None
    assert water["status"] == "sensor fault"
    assert state["blocked_by"] == ["water temperature sensor fault"]


def test_offline(server):
    _, state = run(server, "offline", rounds=3)
    assert state["trap"]["online"]
    _, state = run(server, "offline", rounds=7)  # 3 readings, then 20 seconds of silence
    assert not state["trap"]["online"]
    assert state["trap"]["seq"] == 3
    assert state["blocked_by"] == ["trap is offline"]


def test_led_and_drain(server):
    trap = FakeTrap("normal", seed=1)
    server.run(trap, 1)
    server.storage.add_command(trap.device_id, "SET_LED", "blue")
    server.storage.add_command(trap.device_id, "DRAIN")
    server.run(trap, 2)
    state = server.state()["trap"]
    assert (state["led"], state["drain_state"]) == ("blue", "draining")
    assert server.storage.pending_commands(trap.device_id) == []

    server.run(trap, 5)
    state = server.state()["trap"]
    assert (state["drain_state"], state["level_state"]) == ("open", "dry")

    server.storage.add_command(trap.device_id, "CLOSE_DRAIN")
    server.run(trap, 2)
    assert server.state()["trap"]["drain_state"] == "closed"


def test_drain_stuck(server):
    trap = FakeTrap("drain_stuck", seed=1)
    server.storage.add_command(trap.device_id, "DRAIN")
    server.run(trap, 30)  # 150 seconds
    state = server.state()["trap"]
    assert (state["drain_state"], state["level_state"]) == ("draining", "normal")
