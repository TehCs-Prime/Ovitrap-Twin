"""Keeps the population twin up to date: past weather first, then each reading from our trap.

Everything the twin needs is kept in one record in storage, so a server restart loses nothing.
"""
from datetime import datetime, timedelta

from .twin import NORMAL_CHANGE, Twin, describe_change

WEEK = 7 * 24  # hours


def _next_hour(record, twin, reading):
    twin.hour(*reading)
    time = datetime.fromisoformat(record["twin_time"]) + timedelta(hours=1)
    record["twin_time"] = time.isoformat()
    # The last 7 days, plus the hour just before them to compare with.
    record["history"] = [*record["history"], twin.stages()][-(WEEK + 1):]
    record["climate"] = [*record.get("climate", []), [round(v, 1) for v in reading]][-WEEK:]


def start(normal_readings, past_readings, first_hour):
    """Build the record from past weather. Readings are hourly (water, air, humidity)."""
    twin = Twin(normal_readings)
    record = {
        "twin_time": first_hour.isoformat(),
        "history": [twin.stages()],
        "past_hours": 0,
        "trap_hours": 0,
        "part_hour": 0.0,          # how much of the current hour has been measured
        "part_sum": [0.0, 0.0, 0.0],  # readings in that part, for the hour's average
    }
    record["twin"] = twin.save()
    return add_past(record, past_readings)


def add_past(record, past_readings):
    """Add hours of past weather to a record that has no trap readings yet."""
    twin = Twin.load(record["twin"])
    for reading in past_readings:
        _next_hour(record, twin, reading)
    record["past_hours"] += len(past_readings)
    record["twin"] = twin.save()
    return record


def add_reading(record, reading, hours):
    """Add a trap reading (water, air, humidity) that stands for this many twin hours.

    The twin moves in whole hours, using the average of the readings in each hour.
    """
    twin = Twin.load(record["twin"])
    while hours > 1e-9:
        part = min(hours, 1 - record["part_hour"])
        record["part_hour"] += part
        record["part_sum"] = [s + part * v for s, v in zip(record["part_sum"], reading)]
        hours -= part
        if record["part_hour"] > 1 - 1e-9:
            _next_hour(record, twin, [s / record["part_hour"] for s in record["part_sum"]])
            record["trap_hours"] += 1
            record["part_hour"], record["part_sum"] = 0.0, [0.0, 0.0, 0.0]
    record["twin"] = twin.save()


def show(record):
    """What the dashboard shows about the population. Percentages only."""
    now, week_ago = record["history"][-1], record["history"][0]
    total = sum(now.values())
    change = {name: round(100 * (now[name] / week_ago[name] - 1), 1) for name in now}
    return {
        "adult_change_pct": change["adult"],
        "words": describe_change(change["adult"]),
        "stages": {name: {"share_pct": round(100 * now[name] / total, 1),
                          "change_pct": change[name]} for name in now},
        # Each stage in each hour of the last 7 days, compared with 7 days ago.
        "history_pct": {name: [round(100 * (hour[name] / week_ago[name] - 1), 2)
                               for hour in record["history"]] for name in now},
        "normal_change_pct": NORMAL_CHANGE,
        # (water, air, humidity) that the twin used in each of the last 7 days' hours.
        "climate": record.get("climate", []),
        "twin_time": record["twin_time"],
        "past_weather_hours": record["past_hours"],
        "trap_hours": record["trap_hours"],
    }
