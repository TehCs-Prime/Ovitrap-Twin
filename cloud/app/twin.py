"""Digital twin: the Aedes population around the trap, and the eggs inside it (TrapEggs).

All past environmental readings + the natural life cycle = the current population.
Egg -> larva -> pupa -> adult -> new eggs, moved forward one hour at a time.

The real population is unknown, so the twin starts at 100 and only its percentages mean anything.

Sources
  Valdez:   Valdez et al. 2017, arXiv 1711.07164, equation S2 and Table S3
  Mordecai: Mordecai et al. 2017, doi 10.1371/journal.pntd.0005568, S2 Text, Table B
  Schmidt:  Schmidt et al. 2018, doi 10.1186/s13071-018-2808-6, Additional file 3
  Magori:   Magori et al. 2009, doi 10.1371/journal.pntd.0000508: growth adds up until a stage is
            complete (method only, used in TrapEggs)
"""
import math

import numpy as np

HOUR = 1 / 24  # all rates are per day
# Our choice: small steps inside each young stage, so that they do not all grow up at random times.
STEPS = 10
EGG, LARVA, PUPA = (slice(i * STEPS, (i + 1) * STEPS) for i in range(3))
NEW_ADULT, LAYING_ADULT = 3 * STEPS, 3 * STEPS + 1  # new adults have not laid eggs yet
FEMALE_SHARE = 0.5  # our choice: half of the adults are female
# Weekly change in adults, in %. Found from 353 weeks of past Penang weather, 2016-2022, with natural
# breaks (evaluation/weekly_change_chart.py) and checked on 2023-2025 (evaluation/check_boundary.py).
NORMAL_CHANGE = 2.7


# --- Formulas from the papers -----------------------------------------------

def growth_rate(temperature, r, ha, hh, half):
    """Share of a stage completed per day (Valdez). 1 / rate = days in the stage."""
    kelvin, gas = temperature + 273.15, 1.987
    return (r * kelvin / 298 * math.exp(ha / gas * (1 / 298 - 1 / kelvin))
            / (1 + math.exp(hh / gas * (1 / half - 1 / kelvin))))


# r, ha, hh, half for each stage (Valdez, Table S3)
GROWTH_NUMBERS = {
    "egg": (0.24, 10798, 100000, 14184),
    "larva": (0.2088, 26018, 55990, 304.6),
    "pupa": (0.384, 14931, -472379, 148),
}


def egg_growth(t):
    return growth_rate(t, *GROWTH_NUMBERS["egg"])


def larva_growth(t):
    return growth_rate(t, *GROWTH_NUMBERS["larva"])


def pupa_growth(t):
    return growth_rate(t, *GROWTH_NUMBERS["pupa"])


def briere(t, c, low, high):
    return c * t * (t - low) * math.sqrt(high - t) if low < t < high else 0.0


def quadratic(t, c, low, high):
    return max(0.0, c * (t - low) * (high - t))


def egg_to_adult_survival(t):
    return quadratic(t, 0.00599, 13.56, 38.29)  # Mordecai pEA


def adult_life_days(t):
    return quadratic(t, 0.148, 9.16, 37.73)  # Mordecai lf


def eggs_per_female_per_day(t):
    return briere(t, 0.00856, 14.58, 34.61)  # Mordecai EFD


def egg_laying_cycles_per_day(t):
    return briere(t, 0.000202, 13.35, 40.08)  # Mordecai a


def dryness(t, humidity):
    """Saturation vapour pressure deficit in kPa: how strongly the air dries things out."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3)) * (1 - humidity / 100)


def dryness_risk(t, humidity):
    """Adult death risk compared with fully humid air (Schmidt, Aedes aegypti)."""
    d = dryness(t, humidity)

    def above(knot):
        return max(d - knot, 0) ** 3

    return math.exp(2.231304 * d - 1.301778 * above(0.127279) + 2.670574 * above(0.633498)
                    - 1.368082 * above(1.11352) - 0.0007133561 * above(3.823))


# --- One hour of life --------------------------------------------------------

def life_table(water, air, humidity, normal_humidity):
    """Rates of change per day between all the groups, without crowding."""
    size = 3 * STEPS + 2
    table = np.zeros((size, size))  # table[to, from]

    # Young stages live in the water. Mordecai gives survival from egg to adult; we spread those
    # deaths evenly over the whole growing time.
    growth = [egg_growth(water), larva_growth(water), pupa_growth(water)]
    survival = max(egg_to_adult_survival(water), 1e-6)  # 0 would mean endless deaths per hour
    young_deaths = -math.log(survival) / sum(1 / g for g in growth)
    for stage, rate in enumerate(growth):
        for step in range(stage * STEPS, (stage + 1) * STEPS):
            table[step, step] -= STEPS * rate + young_deaths
            table[step + 1, step] += STEPS * rate

    # Adults live in the air. The papers' lab humidity is already inside adult_life_days, so only
    # the difference from the site's normal humidity is added.
    life = max(adult_life_days(air), 1)  # at least a day, so an hour step stays stable
    deaths = dryness_risk(air, humidity) / dryness_risk(air, normal_humidity) / life
    first_laying = egg_laying_cycles_per_day(air)
    table[NEW_ADULT, NEW_ADULT] -= first_laying + deaths
    table[LAYING_ADULT, NEW_ADULT] += first_laying
    table[LAYING_ADULT, LAYING_ADULT] -= deaths
    table[0, LAYING_ADULT] += FEMALE_SHARE * eggs_per_female_per_day(air)
    return table


class Twin:
    """Give it the site's normal readings once, then one `hour` after another."""

    def __init__(self, normal_readings):
        """normal_readings: hourly (water, air, humidity). The population is assumed steady there.

        In a laboratory mosquitoes always increase. Outside, crowding, predators and lack of food
        hold them back. We do not measure those, so extra larval deaths are set to the amount that
        keeps the population steady in normal weather.
        """
        readings = np.array(normal_readings, dtype=float)
        self.normal_humidity = float(readings[:, 2].mean())
        table = np.mean([life_table(*r, self.normal_humidity) for r in readings], axis=0)
        larvae = np.zeros(len(table))
        larvae[LARVA] = 1

        low, high = 0.0, 50.0  # deaths per day; 50 would kill nearly all larvae within hours
        for _ in range(60):
            middle = (low + high) / 2
            values, vectors = np.linalg.eig(table - np.diag(larvae * middle))
            growing = values.real.max() > 0
            low, high = (middle, high) if growing else (low, middle)
        self.extra_deaths = middle
        people = np.abs(vectors[:, values.real.argmax()].real)
        self.groups = 100 * people / people.sum()
        self.normal_larvae = self.groups[LARVA].sum()

    def save(self):
        """Everything needed to continue later, as plain numbers."""
        return {name: value.tolist() if name == "groups" else float(value)
                for name, value in vars(self).items()}

    @classmethod
    def load(cls, saved):
        twin = cls.__new__(cls)  # skip __init__: the normal weather is already worked out
        vars(twin).update(saved, groups=np.array(saved["groups"]))
        return twin

    def hour(self, water, air, humidity):
        """Move the population forward one hour using that hour's average readings."""
        table = life_table(water, air, humidity, self.normal_humidity)
        # Crowding: twice the normal number of larvae means twice the extra deaths.
        crowding = self.extra_deaths * self.groups[LARVA].sum() / self.normal_larvae
        table[LARVA, LARVA] -= np.eye(STEPS) * crowding
        self.groups = np.maximum(self.groups + HOUR * table @ self.groups, 0)

    def stages(self):
        """Size of each stage. The whole population was 100 at the start."""
        return {
            "egg": float(self.groups[EGG].sum()),
            "larva": float(self.groups[LARVA].sum()),
            "pupa": float(self.groups[PUPA].sum()),
            "adult": float(self.groups[NEW_ADULT:].sum()),
        }

    def shares(self):
        """Percentage of the population in each stage. Adds up to 100."""
        stages = self.stages()
        total = sum(stages.values())
        return {name: 100 * size / total if total else 0.0 for name, size in stages.items()}


def describe_change(percent):
    """Words to show beside the 7-day change in adults. The number itself is always shown too."""
    if abs(percent) <= NORMAL_CHANGE:
        return "normal fluctuation"
    return "going up" if percent > 0 else "going down"


# --- The eggs in our own trap --------------------------------------------------

ALERT_DAYS = 1  # our choice: advise draining 1 day before hatching, so staff have time to act
# At this steady water temperature the formulas give the first pupa soonest (6.3 days). Time without
# a usable water temperature is counted as this warm, so a broken sensor drains the trap early.
FASTEST_WATER = 33.0
STAGES = ("egg", "larva", "pupa", "adult")
GROWTH = (egg_growth, larva_growth, pupa_growth)


class TrapEggs:
    """Works out how far eggs in the trap have grown, from the water temperature.

    A photo cannot show how old an egg is. The safest choice is to assume that the eggs were laid
    as soon as the clean stick was put in, so growth is followed from that moment.
    """

    def __init__(self):
        self.new_stick()

    def new_stick(self):
        """Call when a clean stick is put in, including after a drain."""
        self.count = None  # no photo yet
        self.grown = 0.0   # 0 = just laid, 1 = hatched, 2 = pupa, 3 = adult
        self.water = None

    def save(self):
        return dict(vars(self))

    @classmethod
    def load(cls, saved):
        eggs = cls()
        vars(eggs).update(saved)
        return eggs

    def grow(self, water, hours):
        """Add growth at this water temperature, in steps of an hour or less."""
        self.water = water
        while hours > 1e-9 and self.grown < 3:
            step = min(hours, 1)
            rate = GROWTH[int(self.grown)](water)
            self.grown = min(3.0, self.grown + HOUR * step * rate)
            hours -= step

    def days_to_pupa(self):
        """Days until the first pupa if the water stays as it is now."""
        water = FASTEST_WATER if self.water is None else self.water
        egg_left, larva_left = max(1 - self.grown, 0), min(max(2 - self.grown, 0), 1)
        return egg_left / egg_growth(water) + larva_left / larva_growth(water)

    def add_count(self, eggs):
        self.count = eggs

    def status(self):
        """Stage, days until hatching if the water stays as it is now, and the advice."""
        if not self.count:  # no photo yet, or no eggs in it
            return {"eggs": self.count, "stage": None, "days_to_hatch": None,
                    "advise_drain": False}
        days = None  # not known until the first water reading
        if self.grown >= 1:
            days = 0.0
        elif self.water is not None:
            days = (1 - self.grown) / egg_growth(self.water)
        return {"eggs": self.count, "stage": STAGES[int(self.grown)], "days_to_hatch": days,
                "advise_drain": days is not None and days <= ALERT_DAYS}
