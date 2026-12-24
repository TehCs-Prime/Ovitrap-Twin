"""Builds what the dashboard shows from the newest reading."""
from datetime import datetime

from . import drain, live_twin, twin
from .traps import is_simulated

MISSED_BEFORE_OFFLINE = 3  # design choice: one or two lost messages are normal on Wi-Fi


def seconds_since(latest, now):
    return (now - datetime.fromisoformat(latest["received_at"])).total_seconds()


def is_online(age_s, settings):
    return age_s <= settings.interval_s * MISSED_BEFORE_OFFLINE


def twin_blockers(online, cleaned):
    """Plain-English reasons why the twin must wait. It never fills in a missing reading."""
    if not online:
        return ["trap is offline"]
    reasons = []
    if cleaned["sensors"]["water_temp_c"]["status"] == "sensor fault":
        reasons.append("water temperature sensor fault")
    if cleaned["sensors"]["air_temp_c"]["status"] == "sensor fault":
        reasons.append("air temperature sensor fault")
    if cleaned["sensors"]["humidity_pct"]["status"] == "sensor fault":
        reasons.append("humidity sensor fault")
    if cleaned["level_state"] == "dry":
        reasons.append("trap is dry, so the probe is not in water")
    if cleaned["level_state"] == "unknown":
        reasons.append("water level sensor fault, so we cannot tell if the probe is in water")
    return reasons


def _growth(water):
    """Growth of each young stage at this water temperature."""
    stages = {}
    for stage, formula in zip(twin.STAGES, twin.GROWTH):
        rate = formula(water)
        stages[stage] = {"per_day_pct": round(100 * rate, 1), "days": round(1 / rate, 1)}
    return stages


# For the chart only: 20 to 36 °C covers Penang water, cool nights and a trap in the sun.
GROWTH_CURVE = [{"water": t, **{name: round(100 * rate(t), 1) for name, rate in zip(twin.STAGES, twin.GROWTH)}}
                for t in range(20, 37)]


def working(cleaned, trap_record, settings):
    """The steps between a reading and the results, for the "How it works" page."""
    sensors = cleaned["sensors"]
    water, air = sensors["water_temp_c"], sensors["air_temp_c"]
    eggs = trap_record["eggs"] if trap_record else None
    return {
        "level_dry_below": settings.level_dry_below,
        "level_flooded_above": settings.level_flooded_above,
        "growth": _growth(water["value"]) if water["status"] == "ok" else None,
        "growth_numbers": twin.GROWTH_NUMBERS,
        "growth_curve": GROWTH_CURVE,
        "egg_to_adult_pct": round(100 * twin.egg_to_adult_survival(water["value"]), 1)
        if water["status"] == "ok" else None,
        "adult_life_days": round(max(twin.adult_life_days(air["value"]), 1), 1)
        if air["status"] == "ok" else None,
        "eggs_per_female_per_day": round(twin.eggs_per_female_per_day(air["value"]), 1)
        if air["status"] == "ok" else None,
        # The egg clock keeps the last good water temperature, so it may differ from the one above.
        "egg_clock": {"grown_pct": round(100 * min(eggs["grown"], 1), 1), "water_temp_c": eggs["water"],
                      "per_day_pct": round(100 * twin.egg_growth(eggs["water"]), 1)}
        if eggs and eggs["water"] is not None else None,
        "alert_days": twin.ALERT_DAYS,
        "pupa_margin_days": drain.PUPA_MARGIN_DAYS,
        "fastest_water_c": twin.FASTEST_WATER,
    }


def build_state(device_id, latest, twin_record, trap_record, now, settings):
    state = {
        "device_id": device_id,
        "server_time": now.isoformat(timespec="seconds"),
        "demo_mode": settings.demo_mode,
        "twin_hours_per_second": settings.twin_hours_per_second,
        "population": live_twin.show(twin_record) if twin_record else None,
        "our_trap": drain.show(trap_record, now, settings.twin_hours_per_second)
        if trap_record else None,
    }
    if latest is None:
        return state | {
            "trap": None,
            "working": None,
            "sensor_ready": False,
            "blocked_by": ["no reading received yet"],
        }

    message, cleaned = latest["message"], latest["cleaned"]
    age_s = seconds_since(latest, now)
    online = is_online(age_s, settings)
    blockers = twin_blockers(online, cleaned)
    return state | {
        "trap": {
            "device_id": message["device_id"],
            "simulated": is_simulated(message["device_id"]),
            "online": online,
            "last_seen": latest["received_at"],
            "age_s": round(age_s, 1),
            "seq": message["seq"],
            "uptime_ms": message["uptime_ms"],
            "drain_state": message["drain_state"],
            "led": message["led"],
            "level_state": cleaned["level_state"],
            "sensors": cleaned["sensors"],
        },
        "working": working(cleaned, trap_record, settings),
        "sensor_ready": not blockers,
        "blocked_by": blockers,
    }


def trap_status(state):
    """One word for the map. Same meaning as the LED on the trap."""
    if state["trap"] is None:
        return "no_data"
    if not state["trap"]["online"]:
        return "offline"
    return state["our_trap"]["status"]


def summary(place, state):
    """One line of the trap list, from the full state of that trap."""
    trap, ours, population = state["trap"], state["our_trap"], state["population"]
    return {
        **place._asdict(),
        "device_id": state["device_id"],
        # Before the first reading, only the real board has no "fake-" name.
        "simulated": is_simulated(state["device_id"]),
        "saved": state["saved"],  # shows saved data and does not report
        "status": trap_status(state),
        "last_seen": trap["last_seen"] if trap else None,
        "eggs": ours["eggs"] if ours else None,
        "days_to_hatch": ours["days_to_hatch"] if ours else None,
        "alert": ours["alert"] if ours else None,
        "attention": ours["attention"] if ours else [],
        "events": ours["events"] if ours else [],
        "days": ours["days"] if ours else [],
        "adult_change_pct": population["adult_change_pct"] if population else None,
    }
