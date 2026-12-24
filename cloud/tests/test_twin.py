import pytest

from app import twin
from app.twin import FASTEST_WATER, TrapEggs, Twin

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


def trap_after(days, water, eggs):
    trap = TrapEggs()
    for _ in range(round(days * 24)):
        trap.grow(water, 1)
    trap.add_count(eggs)
    return trap


def test_eggs_hatch_when_the_formula_says():
    # Valdez et al. 2017: about 3.4 days at 28 C.
    assert trap_after(3.3, 28, 12).status()["stage"] == "egg"
    assert trap_after(3.5, 28, 12).status()["stage"] == "larva"
    assert trap_after(0, 28, 12).status()["days_to_hatch"] is None  # no water reading yet


def test_advice_comes_one_day_before_hatching():
    assert not trap_after(2.2, 28, 12).status()["advise_drain"]
    assert trap_after(2.6, 28, 12).status()["advise_drain"]
    assert trap_after(5, 28, 12).status()["advise_drain"]  # and stays on after hatching


def test_warm_water_brings_the_advice_forward():
    assert trap_after(2, 32, 12).status()["advise_drain"]
    assert not trap_after(2, 24, 12).status()["advise_drain"]


def test_no_eggs_means_no_advice():
    for eggs in (None, 0):
        assert not trap_after(4, 28, eggs).status()["advise_drain"]


def test_time_before_the_photo_counts():
    # The stick was in for 3 days before the first photo, so the eggs may already be 3 days old.
    trap = trap_after(3, 28, 1)
    assert trap.status()["advise_drain"]
    trap.new_stick()
    trap.grow(28, 1)
    trap.add_count(5)
    assert not trap.status()["advise_drain"]


def test_first_pupa_comes_soonest_at_the_fastest_water():
    def days(water):
        eggs = TrapEggs()
        eggs.water = water
        return eggs.days_to_pupa()
    assert days(FASTEST_WATER) == pytest.approx(min(days(w / 10) for w in range(100, 601)), abs=0.01)
    assert days(None) == days(FASTEST_WATER)


@pytest.mark.parametrize("waters", [[24], [29], [33], [40, 24], [40, 31], [45, 31], [24, 36]])
def test_limit_is_before_any_pupa_even_if_the_water_changes(waters):
    """The water has the first temperature for 2 days, then the last one."""
    eggs = TrapEggs()
    for hour in range(24 * 30):
        water = waters[0] if hour < 48 else waters[-1]
        eggs.grow(water, 1)
        if eggs.days_to_pupa() <= 1:
            break
    assert eggs.grown < 2 and eggs.days_to_pupa() > 0.9  # about a day is still left
