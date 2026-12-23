"""Builds what the dashboard shows from the newest reading."""
from datetime import datetime

from . import drain, live_twin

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


def build_state(latest, twin_record, trap_record, now, settings):
    state = {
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
            "simulated": message["device_id"].startswith("fake-"),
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
        "sensor_ready": not blockers,
        "blocked_by": blockers,
    }
