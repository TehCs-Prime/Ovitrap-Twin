"""Start every trap's population twin from the last 12 weeks of Penang weather. Run it before the demo.

python load_past_weather.py

It replaces the saved twins, restarts trap 1 with example days in its past, and makes the saved data of
the 15 simulated traps (fake_trap/saved_traps.py). The live readings of trap 1 are then added to its
own twin. Restart the server afterwards, or wait 5 minutes.
Weather: Open-Meteo (https://open-meteo.com/, CC BY 4.0). These are weather model estimates. The past
water temperature is estimated from the air (water_from_air).
"""
import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "cloud"), str(ROOT / "evaluation"), str(ROOT / "fake_trap")]
from penang_history import (  # noqa: E402
    NORMAL_UNTIL, SETTLING_WEEKS, WATER_HOURS, download, load_weather, water_from_air)

from app import live_twin  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.storage import get_storage  # noqa: E402
from app.traps import DEVICES  # noqa: E402
from saved_traps import save_all  # noqa: E402

MALAYSIA = timezone(timedelta(hours=8))


def recent_weather(now):
    """Hourly (water, air, humidity) for the 12 weeks up to now, and the time of the first one."""
    now = now.replace(minute=0, second=0, microsecond=0)  # leave out the unfinished hour
    first = now - timedelta(weeks=SETTLING_WEEKS)
    earlier = first - timedelta(hours=WATER_HOURS)  # the first water value needs the day before
    hourly = download(earlier.date(), now.date())
    air, humidity = [], []
    for time, a, h in zip(hourly["time"], hourly["temperature_2m"], hourly["relative_humidity_2m"]):
        if earlier <= datetime.fromisoformat(time).replace(tzinfo=MALAYSIA) < now:
            if a is None or h is None:
                raise SystemExit(f"The weather service has no value for {time}. Nothing was saved.")
            air.append(a)
            humidity.append(h)
    readings = list(zip(water_from_air(air).tolist(), air, humidity))
    return readings[WATER_HOURS:], first


if __name__ == "__main__":
    times, weather = load_weather()
    normal = weather[[t < NORMAL_UNTIL for t in times]]
    now, settings = datetime.now(MALAYSIA), load_settings()
    past, first = recent_weather(now)
    record = live_twin.start(normal, past, first)
    storage = get_storage(settings)
    for device in DEVICES[1]:
        storage.save_twin(device, record)
    save_all(storage, normal, past, first, now, replace(settings, demo_mode=False))

    shown = live_twin.show(record)
    print(f"Loaded {len(past)} hours of past weather, up to {record['twin_time'][:16]}")
    print(f"Trap 1 adults: {shown['adult_change_pct']:+.1f}% in 7 days, {shown['words']}")
