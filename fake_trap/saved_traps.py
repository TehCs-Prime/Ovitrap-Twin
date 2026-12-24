"""Makes the saved data of the 15 simulated traps (2 to 16). load_past_weather.py runs it.

These traps do not send messages, so an online demo stays inside the free limit. Their weather and
egg timing are real calculations with the same code as the server. What is made up: the days on which
sticks were changed, the older egg counts, and the problems of traps 5 and 15.
"""
import csv
from datetime import timedelta
from pathlib import Path

from app import drain
from app.cleaning import clean_reading
from app.egg_counter import count_photo, read_photo, to_png
from app.traps import DEVICES
from app.twin import TrapEggs
from fake_trap import FakeTrap

ROOT = Path(__file__).resolve().parents[1]
PICTURES = ROOT / "data" / "ovitrap_photos" / "pics" / "ovitrap_sample_pics"
# Made-up choices for the demo, so that the map shows different states.
SCENARIO = {5: "dry", 15: "offline"}         # all others: normal
WITH_EGGS = {2, 4, 6, 7, 8, 10, 12, 13, 16}  # the others get no photo, so they show no eggs
SILENT_HOURS = 6                             # how long the offline trap has been silent
STAGGER = 5                                  # how many different starting days the past has
REAL_TIME = 1 / 3600                         # twin hours in 1 second: this data is not sped up


def example_pictures():
    """Photos from the part used to choose the counter's settings. The test photos stay unused."""
    with open(ROOT / "evaluation" / "split.csv", newline="") as file:
        codes = sorted(row["code"] for row in csv.DictReader(file) if row["part"] == "dev")
    found = {path.stem: path for path in PICTURES.rglob("*.*")}
    return [found[code] for code in codes if code in found]


def made_up_days(past, number, now):
    """The days before today, so that the replay has something to show, and the age of the stick."""
    days, age = [], 0
    # Each trap starts up to 4 days earlier than the next, so they do not all drain on one day.
    for back in range(drain.KEEP_DAYS - 1 + number % STAGGER, 0, -1):
        count = (number * 7 + (back // STAGGER) * 5) % 23  # made up: 0 to 22 eggs
        eggs = TrapEggs()
        eggs.add_count(count)
        end = len(past) - 24 * back
        for water, _, _ in past[end - 24 * age:end]:
            eggs.grow(water, 1)
        drained = eggs.days_to_pupa() <= drain.PUPA_MARGIN_DAYS or (days and days[-1]["status"] == "attention")
        status = "draining" if drained else "attention" if eggs.status()["advise_drain"] else "fine"
        days.append({"day": (now - timedelta(days=back)).date().isoformat(), "status": status,
                     "eggs": 0 if drained else count})
        age = 0 if drained else age + 1
    return days[-(drain.KEEP_DAYS - 1):], age


def save_photo(storage, number, picture):
    """Count an example picture. The same name every time, so old copies do not pile up."""
    eggs, steps = count_photo(read_photo(picture.read_bytes()))
    name = f"example{number:02d}"
    storage.save_photo(name, {step: to_png(image) for step, image in steps.items()})
    return {"id": name, "aedes_count": eggs,
            "steps": {step: f"/api/v1/photos/{name}/{step}" for step in steps}}


def last_days(past, number, photo, now, settings):
    """Run one trap through the hours since its last clean stick, with the server's own rules."""
    device = DEVICES[number][0]
    days, age = made_up_days(past, number, now)
    record = drain.new_record() | {"days": days}
    trap = FakeTrap(SCENARIO.get(number, "normal"), device, seed=number)
    trap.interval_s = settings.interval_s
    hours = 24 * age + 12  # made up: sticks are changed around the middle of the day
    end = SILENT_HOURS if trap.scenario == "offline" else 0
    for back in range(hours + end, end - 1, -1):
        time = now - timedelta(hours=back)
        trap.water_temp, trap.air_temp, trap.humidity = past[-1 - back]
        trap.tick(3600)
        message = trap.build_message()
        cleaned = clean_reading(message["raw"], message["clean"], settings.level_dry_below,
                                settings.level_flooded_above)
        first = back == hours + end
        for type, _ in drain.on_reading(record, message, cleaned, time, 0 if first else 1, REAL_TIME):
            if type == "DRAIN":
                trap.drain_state = "draining"
        if first and photo:
            drain.on_photo(record, photo, time)
        trap.led = message["led"] = drain.led(record)
    record["saved_at"] = now.isoformat()
    return device, record, (time.isoformat(), message, cleaned)


def save_all(storage, past, now, settings):
    pictures = example_pictures()
    if not pictures:
        print(f"No example pictures in {PICTURES}, so no simulated trap has eggs.")
    for number in range(2, 17):
        photo = (save_photo(storage, number, pictures[number % len(pictures)])
                 if pictures and number in WITH_EGGS else None)
        device, record, reading = last_days(past, number, photo, now, settings)
        storage.save_trap(device, record)
        storage.save_reading(*reading)
        print(f"Trap {number}: {drain.map_status(record)}, eggs {record['eggs']['count']}")
