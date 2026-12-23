"""Start the population twin from the last 12 weeks of Penang weather. Run it before the demo.

python load_past_weather.py

It replaces the saved twin and restarts the timing of our trap, so the live trap readings are then added on top of a fresh history.
Weather: Open-Meteo (https://open-meteo.com/, CC BY 4.0). These are weather model estimates, and
the water is assumed to be as warm as the air.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / "cloud"), str(ROOT / "evaluation")]
from penang_history import NORMAL_UNTIL, SETTLING_WEEKS, download, load_weather  # noqa: E402

from app import live_twin  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.storage import get_storage  # noqa: E402

MALAYSIA = timezone(timedelta(hours=8))


def recent_weather(now):
    """Hourly (water, air, humidity) for the 12 weeks up to now, and the time of the first one."""
    now = now.replace(minute=0, second=0, microsecond=0)  # leave out the unfinished hour
    first = now - timedelta(weeks=SETTLING_WEEKS)
    hourly = download(first.date(), now.date())
    readings = []
    for time, air, humidity in zip(hourly["time"], hourly["temperature_2m"],
                                   hourly["relative_humidity_2m"]):
        if first <= datetime.fromisoformat(time).replace(tzinfo=MALAYSIA) < now:
            if air is None or humidity is None:
                raise SystemExit(f"The weather service has no value for {time}. Nothing was saved.")
            readings.append((air, air, humidity))
    return readings, first


if __name__ == "__main__":
    times, weather = load_weather()
    normal = weather[[t < NORMAL_UNTIL for t in times]]
    past, first = recent_weather(datetime.now(MALAYSIA))
    record = live_twin.start(normal, past, first)
    storage = get_storage(load_settings())
    storage.save_twin(record)
    storage.save_trap(None)  # the trap also starts again, as just filled with a clean stick

    shown = live_twin.show(record)
    print(f"Loaded {len(past)} hours of past weather, up to {record['twin_time'][:16]}")
    print(f"Adults: {shown['adult_change_pct']:+.1f}% in 7 days, {shown['words']}")
