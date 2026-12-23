import pytest

from app.cleaning import clean_reading, clean_samples, level_state


def test_example_from_the_plan():
    result = clean_samples("water_temp_c", [28.4, 28.5, -127.0, 28.4, 28.4])
    assert result["value"] == 28.4
    assert result["rejected"] == [{"value": -127.0, "reason": "probe disconnected"}]


@pytest.mark.parametrize("name, bad", [
    ("water_temp_c", -127), ("water_temp_c", 85), ("water_temp_c", -0.1), ("water_temp_c", 60.1),
    ("air_temp_c", None), ("air_temp_c", 50.1), ("humidity_pct", None), ("humidity_pct", 101),
    ("water_level_adc", -1), ("water_level_adc", 4096),
])
def test_bad_samples_are_rejected(name, bad):
    result = clean_samples(name, [20, bad, 22])
    assert result["accepted"] == [20, 22]
    assert result["value"] == 21


@pytest.mark.parametrize("name, edges", [
    ("water_temp_c", [0, 60]), ("air_temp_c", [0, 50]),
    ("humidity_pct", [0, 100]), ("water_level_adc", [0, 4095]),
])
def test_values_on_the_limit_are_kept(name, edges):
    assert clean_samples(name, edges)["accepted"] == edges


@pytest.mark.parametrize("samples", [[], [28.0], [28.0, -127, -127], [None, None]])
def test_fewer_than_two_valid_samples_is_a_fault(samples):
    result = clean_samples("water_temp_c", samples)
    assert result["value"] is None
    assert result["status"] == "sensor fault"


def test_level_states():
    assert [level_state(v, 500, 2800) for v in (None, 499, 500, 2800, 2801)] == [
        "unknown", "dry", "normal", "normal", "flooded"]


def test_difference_from_the_trap_is_flagged():
    raw = {"water_temp_c": [28, 28], "air_temp_c": [30, 30],
           "humidity_pct": [75, 75], "water_level_adc": [1800, 1800]}
    trap = {"water_temp_c": 31, "air_temp_c": 30, "humidity_pct": None, "water_level_adc": 1801}
    sensors = clean_reading(raw, trap, 500, 2800)["sensors"]
    assert {n: s["differs_from_trap"] for n, s in sensors.items()} == {
        "water_temp_c": True, "air_temp_c": False, "humidity_pct": True, "water_level_adc": False}
