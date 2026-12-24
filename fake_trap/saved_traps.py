"""Makes the example data: traps 2 to 16, and the past days of trap 1. load_past_weather.py runs it.

Traps 2 to 16 do not send messages, so an online demo stays inside the free limit. Every status comes
from the server's own rules and formulas, run hour by hour. What is made up: the egg counts of the
past, what staff did and when, the problem that each trap has now, and its recent weather.
"""
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from typing import NamedTuple

from app import drain, live_twin
from app.cleaning import clean_reading
from app.egg_counter import count_photo, read_photo, to_png
from app.traps import DEVICES
from app.twin import TrapEggs
from fake_trap import EMPTY_LEVEL, FakeTrap

ROOT = Path(__file__).resolve().parents[1]
PICTURES = ROOT / "data" / "ovitrap_photos" / "pics" / "ovitrap_sample_pics"
REAL_TIME = 1 / 3600       # twin hours in 1 second: this data is not sped up
STAFF = ("Teh", "Ben")
WORK = range(9, 17)        # made up: the hours in which staff answer
ANSWERS = ("allow", "allow", "wait", "nobody")  # made up: what staff do with one alert after another
HISTORY_DAYS = 36          # longer than the replay, so its first day is already in the middle of things
START_DAYS = 7             # made up: the traps started on different days of a week, not all together
WEATHER_DAYS = 10          # made up: how long a sunny or shady place has been different
ENDS = timedelta(minutes=5)  # the last steps, such as draining, happen in the last 5 minutes


class Now(NamedTuple):
    """How a trap looks now. Growth: 0 = eggs just laid, 1 = hatched, 2 = pupa."""
    growth: float | None        # None: until the trap drains by itself
    picture: str | None         # a photo from the part used to choose the counter's settings
    ending: str = ""
    warmer: float = 0           # C, compared with Penang weather in the last 10 days
    wetter: float = 0           # % humidity, the same


NOW = {
    2: Now(0.30, "2-CE-7"),
    3: Now(0.45, "3-NO-10", warmer=1, wetter=5),       # a photo without eggs
    4: Now(0.80, "2-NE-15", warmer=2, wetter=-10),     # near hatching, nobody answered yet
    5: Now(0.40, "2-CE-16", "dry", warmer=3, wetter=-15),
    6: Now(1.10, "3-CE-11", "wait", warmer=-1, wetter=5),   # hatched after Wait
    7: Now(0.85, "2-NO-1", "wait", wetter=5),
    8: Now(0.20, "2-NO-8", warmer=1),
    9: Now(0.03, None, warmer=-1),                     # clean stick, no photo yet
    10: Now(0.90, "3-CE-17", "draining", warmer=2, wetter=5),
    11: Now(0.50, "3-NE-7", "probe_unplugged", wetter=-5),
    12: Now(0.85, "2-NE-17", "empty", warmer=-2, wetter=10),
    13: Now(None, "3-NO-18", "draining", warmer=1, wetter=-5),
    14: Now(0.35, "3-SE-7", "flooded", warmer=-2, wetter=15),
    15: Now(0.55, "3-SE-11", "offline"),
    16: Now(0.90, "3-NE-17", "drain_stuck", warmer=2),
}
LAST_HOURS = {"dry": 3, "flooded": 3, "probe_unplugged": 3, "offline": 6}  # made up


class Example:
    """One trap and its staff, run with the server's own rules."""

    def __init__(self, number, device, settings):
        self.number, self.settings = number, settings
        self.trap = FakeTrap("normal", device, seed=number)
        self.trap.interval_s = settings.interval_s
        self.record, self.last = drain.new_record(), None
        self.sticks = self.alerts = self.presses = number  # so the traps do not all do the same

    def new_stick(self):
        self.record = drain.new_record() | {name: self.record[name]
                                            for name in ("decisions", "events", "days")}
        self.trap.drain_state, self.trap.level = "closed", self.trap.full_level
        self.sticks += 1

    def read(self, time, hours=0.0, weather=None):
        trap = self.trap
        if weather:
            trap.water_temp, trap.air_temp, trap.humidity = weather
        message = trap.build_message()
        cleaned = clean_reading(message["raw"], message["clean"], self.settings.level_dry_below,
                                self.settings.level_flooded_above)
        self.obey(drain.on_reading(self.record, message, cleaned, time, hours, REAL_TIME))
        trap.led = message["led"] = drain.led(self.record)
        self.last = time, message, cleaned

    def obey(self, commands):
        if ("DRAIN", None) in commands:
            self.trap.drain_state = "draining"

    def press(self, decision, time):
        who = STAFF[self.presses % len(STAFF)]
        self.presses += 1
        self.obey(drain.decide(self.record, self.record["alert"]["id"], decision, who, time))

    def drain_until(self, time, phase):
        for step in range(1, 60):
            if self.record["phase"] == phase:
                return
            self.trap.tick(5)
            self.read(time + timedelta(seconds=5 * step), 5 * REAL_TIME)

    def photo(self, time, eggs, steps=None, name="past"):
        drain.on_photo(self.record, {"id": name, "aedes_count": eggs, "steps": steps or {}}, time)

    def past(self, weather, first, last):
        """Ordinary weeks: photo, alert, a decision, drain, clean stick. Hours from first to last."""
        for hour, reading in enumerate(weather):
            time = first + timedelta(hours=hour)
            if time > last:
                return
            self.read(time, 1 if hour else 0, reading)
            record = self.record
            if record["phase"] == "IDLE" and record["photo"] is None:
                self.photo(time, (self.sticks * 7) % 23)  # made up: 0 to 22 eggs
            if record["phase"] == "ALLOWED":  # nobody answered, so the trap drains by itself
                self.alerts += 1
                self.drain_until(time, "EMPTY")
                continue
            alert = record["alert"]
            if time.hour not in WORK or alert is None:
                continue
            if alert["kind"] == "empty":
                self.press("allow", time)
                self.new_stick()
            elif alert["decision"] is None:
                answer = ANSWERS[self.alerts % len(ANSWERS)]
                if alert["kind"] == "hatched":
                    answer = "allow" if answer == "wait" else answer
                if answer == "nobody":
                    continue
                self.press(answer, time)
                if answer == "allow":
                    self.alerts += 1
                    self.drain_until(time, "EMPTY")


def history_hours(number):
    return 24 * (HISTORY_DAYS + number % START_DAYS)


def example_picture(code):
    return next(PICTURES.rglob(f"{code}.*"), None)


def save_photo(storage, number, picture):
    """Count an example picture. The same name every time, so old copies do not pile up."""
    eggs, steps = count_photo(read_photo(picture.read_bytes()))
    name = f"example{number:02d}"
    storage.save_photo(name, {step: to_png(image) for step, image in steps.items()})
    return eggs, {step: f"/api/v1/photos/{name}/{step}" for step in steps}, name


def hours_to_reach(weather, growth):
    """How many hours ago the eggs must have been laid to have grown this far now."""
    for hours in range(1, len(weather)):
        eggs = TrapEggs()
        for water, _, _ in weather[-hours:]:
            eggs.grow(water, 1)
        if (eggs.days_to_pupa() <= drain.PUPA_MARGIN_DAYS if growth is None
                else eggs.grown >= growth):
            return hours


def place_weather(past, plan):
    """Penang weather, a little different in the last days, like a sunny or a shady place."""
    start = len(past) - 24 * WEATHER_DAYS
    return [(water + plan.warmer, air + plan.warmer, min(max(humidity + plan.wetter, 0), 100))
            if hour >= start else (water, air, humidity)
            for hour, (water, air, humidity) in enumerate(past)]


def current_stick(example, plan, weather, hours, now, photo):
    """The hours since the last clean stick, up to the problem that this trap has now."""
    trap, end = example.trap, now - ENDS
    example.new_stick()
    silent = LAST_HOURS["offline"] if plan.ending == "offline" else 0
    for back in range(hours, silent - 1, -1):
        time = end - timedelta(hours=back)
        if back < LAST_HOURS.get(plan.ending, 0):
            if plan.ending == "probe_unplugged":
                trap.scenario = plan.ending
            else:
                trap.level = {"dry": EMPTY_LEVEL, "flooded": 3400}.get(plan.ending, trap.level)
        example.read(time, 0 if back == hours else 1, weather[-1 - back])
        if back == hours and photo:
            example.photo(time, *photo)
        alert = example.record["alert"]
        if plan.ending == "wait" and alert and alert["kind"] == "near_hatching" and not alert["decision"]:
            example.press("wait", time + timedelta(minutes=20))
        if example.record["phase"] == "ALLOWED":
            break  # it reached the safety limit
    if plan.ending in ("draining", "empty", "drain_stuck"):
        if example.record["alert"]:
            example.press("allow", time)
        trap.scenario = "drain_stuck" if plan.ending == "drain_stuck" else "normal"
        example.drain_until(time, {"draining": "DRAINING", "empty": "EMPTY",
                                   "drain_stuck": "FAILED"}[plan.ending])
    return time


def simulated_trap(number, past, now, settings, photo=None):
    """The complete saved record of one simulated trap, its last reading and its weather."""
    plan, weather = NOW[number], place_weather(past, NOW[number])
    hours = hours_to_reach(weather, plan.growth)
    while True:
        example = Example(number, DEVICES[number][0], settings)
        first = now - ENDS - timedelta(hours=history_hours(number))
        stick = now - ENDS - timedelta(hours=hours)
        example.past(weather[-1 - history_hours(number):], first, stick - timedelta(hours=1))
        time = current_stick(example, plan, weather, hours, now, photo)
        # The real rules decide when it drains by itself, so the first guess can be an hour off.
        if plan.growth is not None:
            break
        early = round((now - ENDS - time) / timedelta(hours=1))
        if example.record["phase"] == "DRAINING":
            if not early:
                break
            hours -= early
        else:
            hours += 1
    example.record["saved_at"] = now.isoformat()
    return example.record, example.last, weather


def past_of_trap_1(device, past, now, settings, real_days):
    """Example days for trap 1, up to yesterday. A day on which the trap really ran stays as it was."""
    example = Example(1, device, settings)
    first = now - timedelta(hours=history_hours(1))
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    example.past(past[-1 - history_hours(1):], first, midnight - timedelta(seconds=1))
    real = [day for day in real_days if not day.get("example")]
    taken = {day["day"] for day in real}
    mark = {"example": True}
    days = [day | mark for day in example.record["days"] if day["day"] not in taken] + real
    record = drain.new_record() | {"days": sorted(days, key=lambda day: day["day"])[-drain.KEEP_DAYS:]}
    for name in ("decisions", "events"):
        record[name] = [entry | mark for entry in example.record[name] if entry["time"][:10] not in taken]
    return record


def save_all(storage, normal, past, first_hour, now, settings):
    # All places had the same weather until 10 days ago, so that part is calculated only once.
    shared = live_twin.start(normal, past[:-24 * WEATHER_DAYS], first_hour)
    for device in DEVICES[1]:
        real_days = (storage.load_trap(device) or {}).get("days", [])
        storage.save_trap(device, past_of_trap_1(device, past, now, settings, real_days))
    for number, plan in NOW.items():
        picture = example_picture(plan.picture) if plan.picture else None
        if plan.picture and not picture:
            print(f"Picture {plan.picture} is not in {PICTURES}, so trap {number} has no photo.")
        photo = save_photo(storage, number, picture) if picture else None
        record, (time, message, cleaned), weather = simulated_trap(number, past, now, settings, photo)
        twin = live_twin.add_past(deepcopy(shared), weather[-24 * WEATHER_DAYS:])
        device = DEVICES[number][0]
        storage.save_twin(device, twin)
        storage.save_trap(device, record)
        storage.save_reading(time.isoformat(), message, cleaned)
        what = (record["alert"] or {}).get("kind") or "; ".join(record["attention"]) or record["phase"]
        print(f"Trap {number}: {drain.map_status(record)}, {what}, eggs {record['eggs']['count']}, "
              f"adults {live_twin.show(twin)['adult_change_pct']:+.1f}%")
