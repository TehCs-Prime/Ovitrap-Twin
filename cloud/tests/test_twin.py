import pytest

from app import twin
from app.twin import Twin

NORMAL = (27.3, 27.3, 85)  # Penang average, 2016-2025, water assumed as warm as the air
WEEK = 7 * 24


def run(readings, hours, start=None):
    model = start or Twin([NORMAL] * 24)
    for _ in range(hours):
        model.hour(*readings)
    return model


def total(model):
    return sum(model.stages().values())


def test_humidity_formula_matches_the_paper():
    # Schmidt et al. 2018, page 12: risk at 27.5 C compared with fully humid air.
    for humidity, published in ((67, 4.76), (33, 6.65), (0, 9.18)):
        assert twin.dryness_risk(27.5, humidity) == pytest.approx(published, rel=0.01)


def test_temperature_curves_stop_where_the_paper_says():
    # Mordecai et al. 2017, Table B: lowest and highest temperature of each curve.
    for curve, low, high in ((twin.egg_to_adult_survival, 13.56, 38.29),
                             (twin.adult_life_days, 9.16, 37.73),
                             (twin.eggs_per_female_per_day, 14.58, 34.61),
                             (twin.egg_laying_cycles_per_day, 13.35, 40.08)):
        assert curve(low - 0.1) == curve(high + 0.1) == 0
        assert curve(28) > 0


def test_two_sources_agree_on_the_time_from_egg_to_adult():
    # Mordecai's separate curve (MDR) is not used by the twin, so it is an independent check.
    for t in (24, 26, 28, 30, 32):
        ours = 1 / twin.egg_growth(t) + 1 / twin.larva_growth(t) + 1 / twin.pupa_growth(t)
        assert ours == pytest.approx(1 / twin.briere(t, 0.0000786, 11.36, 39.17), rel=0.25)


def test_population_stays_steady_in_normal_weather():
    model = run(NORMAL, 8 * WEEK)
    assert total(model) == pytest.approx(100, abs=0.5)
    assert sum(model.shares().values()) == pytest.approx(100)


def test_dry_air_lowers_and_humid_air_raises_the_population():
    assert total(run((27.3, 27.3, 70), 3 * WEEK)) < 95
    assert total(run((27.3, 27.3, 95), 3 * WEEK)) > 105


def test_deadly_heat_lowers_every_stage():
    before, after = Twin([NORMAL] * 24).stages(), run((38, 38, 85), WEEK).stages()
    assert all(after[stage] < before[stage] for stage in before)


def test_past_weather_still_matters():
    dry_then_normal = run(NORMAL, 24, start=run((27.3, 27.3, 65), 2 * WEEK))
    assert total(dry_then_normal) < total(run(NORMAL, 2 * WEEK + 24)) - 1


def test_growth_cannot_run_away():
    assert total(run((29, 29, 95), 52 * WEEK)) < 1000


def test_small_changes_are_normal_and_big_ones_are_not():
    assert twin.describe_change(2.7) == twin.describe_change(-2.7) == "normal fluctuation"
    assert twin.describe_change(2.8) == "going up"
    assert twin.describe_change(-2.8) == "going down"
