"""Run 10 years of past Penang weather through the twin and record the weekly change in adults.

python evaluation/penang_history.py

Weather: Open-Meteo historical weather (https://open-meteo.com/, CC BY 4.0). These are weather
model estimates, not station or trap readings. There is no past water temperature, so it is
estimated from the air (see water_from_air).
"""
import csv
import json
import sys
import urllib.request
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
WEATHER = HERE.parent / "data" / "penang_weather.csv"
WEEKLY = HERE / "results" / "penang_weekly.csv"
sys.path.insert(0, str(HERE.parent / "cloud"))
from app.twin import Twin  # noqa: E402

URL = ("https://archive-api.open-meteo.com/v1/archive?latitude=5.30&longitude=100.27"
       "&start_date={}&end_date={}"
       "&hourly=temperature_2m,relative_humidity_2m&timezone=Asia%2FSingapore")
NORMAL_UNTIL = "2023"  # 2016-2022 set what is normal; 2023-2025 are only for checking
WEEK = 7 * 24
# Weeks left out at the start, while the assumed starting population still matters. 12 weeks is
# three adult lifetimes of 28 days.
SETTLING_WEEKS = 12
# One full day and night. Our choice, because shaded water follows the air slowly.
WATER_HOURS = 24


def download(first_day, last_day):
    """Hourly weather from Open-Meteo, with Malaysia times."""
    with urllib.request.urlopen(URL.format(first_day, last_day), timeout=120) as reply:
        return json.load(reply)["hourly"]


def water_from_air(air):
    """Estimated water temperature: the average air temperature of the last 24 hours.

    Steinhoff et al. 2016 (doi.org/10.1175/EI-D-15-0048.1): in mosquito containers the average water
    temperature was similar to the air, and in the shade it moved only about 2 C in a day.
    """
    total = np.concatenate([[0], np.cumsum(air)])
    end = np.arange(1, len(air) + 1)
    start = np.maximum(end - WATER_HOURS, 0)  # the first hours have fewer values
    return (total[end] - total[start]) / (end - start)


def load_weather():
    """Times, and hourly (water, air, humidity)."""
    if not WEATHER.exists():
        hourly = download("2016-01-01", "2025-12-31")
        WEATHER.parent.mkdir(exist_ok=True)
        with WEATHER.open("w", newline="") as file:
            writer = csv.writer(file, lineterminator="\n")
            writer.writerow(["time", "air_temp_c", "humidity_pct"])
            writer.writerows(zip(hourly["time"], hourly["temperature_2m"],
                                 hourly["relative_humidity_2m"]))
    with WEATHER.open(newline="") as file:
        rows = list(csv.DictReader(file))
    air = np.array([float(r["air_temp_c"]) for r in rows])
    humidity = np.array([float(r["humidity_pct"]) for r in rows])
    return [r["time"] for r in rows], np.column_stack([water_from_air(air), air, humidity])


if __name__ == "__main__":
    times, weather = load_weather()
    normal = weather[[t < NORMAL_UNTIL for t in times]]
    print(f"{len(times)} hours, normal weather: {normal[:, 0].mean():.1f} C, "
          f"{normal[:, 2].mean():.0f}% humidity")

    twin = Twin(normal)
    weekly = [("start", twin.stages())]
    for hour, reading in enumerate(weather, 1):
        twin.hour(*reading)
        if hour % WEEK == 0:
            weekly.append((times[hour - 1][:10], twin.stages()))

    with WEEKLY.open("w", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["week_ending", "egg", "larva", "pupa", "adult", "adult_change_pct"])
        for (_, before), (date, now) in list(zip(weekly, weekly[1:]))[SETTLING_WEEKS:]:
            change = 100 * (now["adult"] / before["adult"] - 1)
            writer.writerow([date, *(f"{size:.3f}" for size in now.values()), f"{change:.2f}"])
    print(f"Saved {len(weekly) - 1 - SETTLING_WEEKS} weeks in {WEEKLY}")
