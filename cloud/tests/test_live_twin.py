"""The population twin: past weather first, then live readings from the trap."""
from datetime import datetime

import pytest

from app import live_twin
from app.config import Settings
from app.twin import Twin
from fake_trap import FakeTrap

PENANG = [(27, 27, 85), (28, 28, 80), (26, 26, 90)]
FIRST = datetime.fromisoformat("2026-12-01T00:00:00+08:00")


@pytest.fixture
def record():
    return live_twin.start(PENANG, PENANG * 100, FIRST)


def test_past_weather_gives_the_same_result_as_the_twin_alone(record):
    twin = Twin(PENANG)
    for reading in PENANG * 100:
        twin.hour(*reading)
    assert record["history"][-1] == twin.stages()
    assert live_twin.show(record)["twin_time"] == "2026-12-13T12:00:00+08:00"  # 300 hours later


def test_change_compares_with_exactly_7_days_ago(record):
    twin = Twin(PENANG)
    sizes = []
    for reading in PENANG * 100:
        twin.hour(*reading)
        sizes.append(twin.stages()["adult"])
    assert live_twin.show(record)["adult_change_pct"] == round(
        100 * (sizes[-1] / sizes[-1 - 168] - 1), 1)


def test_chart_starts_at_zero_and_ends_at_the_shown_change(record):
    shown = live_twin.show(record)
    assert len(shown["history_pct"]["adult"]) == 169  # 7 days and the hour before them
    assert list(shown["history_pct"]) == ["egg", "larva", "pupa", "adult"]
    assert shown["history_pct"]["adult"][0] == 0
    assert round(shown["history_pct"]["adult"][-1], 1) == pytest.approx(shown["adult_change_pct"], abs=.1)


def test_dashboard_opens_without_a_password(server):
    page = server.client.get("/")
    assert page.status_code == 200 and "Ovitrap Twin" in page.text


def test_saving_and_loading_changes_nothing():
    twin = Twin(PENANG)
    copy = Twin.load(twin.save())
    for t in (twin, copy):
        t.hour(30, 31, 70)
    assert copy.stages() == twin.stages()


def test_an_hour_uses_the_average_of_its_readings():
    a, b = (live_twin.start(PENANG, PENANG, FIRST) for _ in range(2))
    live_twin.add_reading(a, (26, 27, 80), 0.5)
    assert a["trap_hours"] == 0  # the hour is not finished
    live_twin.add_reading(a, (30, 29, 90), 0.5)
    live_twin.add_reading(b, (28, 28, 85), 1)
    assert a["trap_hours"] == b["trap_hours"] == 1
    assert a["history"][-1] == pytest.approx(b["history"][-1])


def test_the_demo_is_real_use_60_times_faster():
    demo, real = Settings("k"), Settings("k", demo_mode=False)
    assert real.twin_hours_per_second * 3600 == 1 and real.interval_s == 15 * 60
    assert demo.twin_hours_per_second * 60 == 1 and demo.interval_s == 15
    # One message stands for the same time in both: 15 minutes.
    assert demo.interval_s * demo.twin_hours_per_second == real.interval_s * real.twin_hours_per_second


def test_no_past_weather_means_no_population(server):
    server.run(FakeTrap("normal", seed=1), 2)
    assert server.state()["population"] is None


def test_live_readings_are_added_on_top(server, record):
    server.storage.save_twin("fake-trap-01", record)
    server.run(FakeTrap("normal", seed=1), 5)
    population = server.state()["population"]
    # The first reading only starts the clock. Then 4 gaps of 5 seconds, 1 hour per second.
    assert (population["past_weather_hours"], population["trap_hours"]) == (300, 20)
    assert sum(s["share_pct"] for s in population["stages"].values()) == pytest.approx(100, abs=.3)


@pytest.mark.parametrize("scenario", ["dry", "probe_unplugged"])
def test_twin_waits_when_the_water_reading_cannot_be_used(server, record, scenario):
    server.storage.save_twin("fake-trap-01", record)
    server.run(FakeTrap(scenario, seed=1), 5)
    assert server.state()["population"]["trap_hours"] == 0
    assert server.state()["blocked_by"]


def test_twin_waits_when_the_air_sensor_fails(server, record):
    server.storage.save_twin("fake-trap-01", record)
    trap = FakeTrap("normal", seed=1)
    server.run(trap, 1)
    message = trap.build_message()
    for name in ("air_temp_c", "humidity_pct"):
        message["raw"][name], message["clean"][name] = [None] * 3, None
    server.clock.advance(5)
    assert server.post(message).status_code == 200
    assert server.state()["population"]["trap_hours"] == 0
    assert server.state()["blocked_by"] == ["air temperature sensor fault", "humidity sensor fault"]


def test_time_offline_is_left_out(server, record):
    server.storage.save_twin("fake-trap-01", record)
    trap = FakeTrap("normal", seed=1)
    server.run(trap, 2)
    server.clock.advance(3600)
    server.run(trap, 2)  # the first one only restarts the clock
    assert server.state()["population"]["trap_hours"] == 10


def test_climate_chart_shows_the_hours_the_twin_used(record):
    assert len(live_twin.show(record)["climate"]) == 168
    live_twin.add_reading(record, (30, 31, 70), 1)
    assert live_twin.show(record)["climate"][-1] == [30, 31, 70]
