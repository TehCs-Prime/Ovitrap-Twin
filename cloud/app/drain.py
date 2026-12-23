"""Our own trap: egg timing, alert, Allow, drain and LED.

NO_WATER -> IDLE -> ALERTED -> ALLOWED -> DRAINING -> EMPTY -> (Allow: clean stick is in) -> NO_WATER
Safety limit: IDLE or ALERTED -> ALLOWED without waiting for anyone.
DRAINING -> FAILED if the trap is not dry in time.

Everything is kept in one record in storage, so a server restart loses nothing.
"""
from datetime import datetime
from uuid import uuid4

from .twin import TrapEggs

LIMIT_DAYS = 5            # agreed: before any pupa in the formulas, at any water temperature
DRAIN_FAILED_AFTER = 120  # agreed: real seconds

SENSOR_NAMES = {"water_temp_c": "Water temperature", "air_temp_c": "Air temperature",
                "humidity_pct": "Humidity", "water_level_adc": "Water level"}


def new_record():
    return {
        "phase": "NO_WATER",
        "eggs": TrapEggs().save(),
        "filled_at": None,
        "measured_hours": 0.0,  # time since filling with a usable water temperature
        "missed_hours": 0.0,    # time since filling without one: eggs may be further along
        "photo": None,
        "alert": None,
        "attention": [],
        "drain_since": None,
        "drain_reason": None,
        "decisions": [],      # who pressed what, and when
    }


def _raise_alert(record, kind, text, now):
    record["alert"] = {"id": uuid4().hex, "kind": kind, "text": text,
                       "raised_at": now.isoformat(), "decision": None}


def _start_drain(record, reason):
    record.update(phase="ALLOWED", drain_since=None, drain_reason=reason, alert=None)
    return [("DRAIN", None)]


def days_since_fill(record, now, hours_per_second):
    if record["filled_at"] is None:
        return None
    seconds = (now - datetime.fromisoformat(record["filled_at"])).total_seconds()
    return seconds * hours_per_second / 24


def _needs_attention(record, cleaned):
    """Plain-English problems that a person must look at."""
    sensors, level, phase = cleaned["sensors"], cleaned["level_state"], record["phase"]
    problems = [f"{SENSOR_NAMES[name]} sensor fault" for name, sensor in sensors.items()
                if sensor["status"] == "sensor fault"]
    if record["eggs"]["count"] and sensors["water_temp_c"]["status"] == "sensor fault":
        problems.append("Cannot time the eggs without the water temperature. Check the trap")
    if level == "dry" and phase in ("NO_WATER", "IDLE", "ALERTED"):
        problems.append("The trap is dry")
    if level == "flooded":
        problems.append("The trap is flooded")
    if phase == "FAILED":
        problems.append(f"Not empty after {DRAIN_FAILED_AFTER} seconds. "
                        "Check the tube and empty the trap by hand")
    return problems


def _check_eggs(record, now):
    """Raise, renew or close the drain alert after new growth or a new count."""
    if record["phase"] not in ("IDLE", "ALERTED"):
        return
    status = TrapEggs.load(record["eggs"]).status()
    alert = record["alert"]
    if not status["advise_drain"]:
        record.update(phase="IDLE", alert=None)  # for example, a new photo shows no eggs
        return
    hatched = status["stage"] != "egg"
    # After "Wait", remind once: when the eggs should have hatched.
    if alert is None or (hatched and alert["kind"] == "near_hatching"):
        text = ("Eggs in the trap may have hatched. Drain it now?" if hatched
                else "Eggs in the trap are near hatching. Drain it?")
        _raise_alert(record, "hatched" if hatched else "near_hatching", text, now)
    record["phase"] = "ALERTED"


def on_reading(record, message, cleaned, now, hours, hours_per_second):
    """Update the record from one reading. Returns the commands to send, as (type, value).

    hours: twin hours this reading stands for. 0 after a gap.
    """
    commands = []
    level, tube = cleaned["level_state"], message["drain_state"]
    water = cleaned["sensors"]["water_temp_c"]

    if record["phase"] == "NO_WATER" and tube == "closed" and level in ("normal", "flooded"):
        # Water and a clean stick are in: the 5 days and the egg clock start now.
        record.update(phase="IDLE", filled_at=now.isoformat())
    elif record["phase"] in ("IDLE", "ALERTED"):
        if water["status"] == "ok" and hours:
            eggs = TrapEggs.load(record["eggs"])
            eggs.grow(water["value"], hours)
            record["eggs"] = eggs.save()
            record["measured_hours"] += hours
        if tube != "closed":
            record.update(phase="DRAINING", drain_since=now.isoformat(), alert=None,
                          drain_reason="the trap's own safety limit")
        elif days_since_fill(record, now, hours_per_second) >= LIMIT_DAYS:
            commands += _start_drain(record, f"{LIMIT_DAYS}-day safety limit")
        else:
            _check_eggs(record, now)

    if record["phase"] in ("ALLOWED", "DRAINING", "FAILED"):
        # Counted from the first reading after the decision, so time offline does not count.
        record["drain_since"] = record["drain_since"] or now.isoformat()
        waited = (now - datetime.fromisoformat(record["drain_since"])).total_seconds()
        if tube != "closed" and level == "dry":
            record["phase"] = "EMPTY"
            _raise_alert(record, "empty", "The trap is empty. Remove the stick, because eggs on "
                         "it can survive drying. Put in a clean stick, press Allow to close the "
                         "drain, then add water.", now)
        elif waited > DRAIN_FAILED_AFTER:
            record["phase"] = "FAILED"
        elif tube == "draining":
            record["phase"] = "DRAINING"

    if record["filled_at"]:
        age = 24 * days_since_fill(record, now, hours_per_second)
        record["missed_hours"] = max(age - record["measured_hours"], 0)
    record["attention"] = _needs_attention(record, cleaned)
    return commands


def on_photo(record, photo, now):
    """photo: {"id", "aedes_count", "steps"}. Only a trap in use has eggs to time."""
    record["photo"] = photo
    if record["phase"] in ("IDLE", "ALERTED"):
        record["eggs"]["count"] = photo["aedes_count"]
        _check_eggs(record, now)


def decide(record, alert_id, decision, who, now):
    """Staff pressed Allow or Wait. Returns commands, or None if that alert is no longer open."""
    alert = record["alert"]
    if alert is None or alert["id"] != alert_id:
        return None
    record["decisions"].append({"alert": alert["kind"], "decision": decision, "who": who,
                                "time": now.isoformat()})
    alert["decision"] = decision
    if decision == "wait":
        return []  # the alert stays open, and the safety limit does not move
    if alert["kind"] == "empty":
        fresh = new_record() | {"decisions": record["decisions"]}
        record.update(fresh)
        return [("CLOSE_DRAIN", None)]
    return _start_drain(record, f"allowed by {who}")


def led(record):
    """The LED shows the status of the trap, never the population."""
    if record["phase"] in ("ALLOWED", "DRAINING"):
        return "blue"
    return "green" if record["phase"] == "IDLE" and not record["attention"] else "red"


def show(record, now, hours_per_second):
    """What the dashboard shows about our trap."""
    status = TrapEggs.load(record["eggs"]).status()
    age = days_since_fill(record, now, hours_per_second)
    in_use = record["phase"] in ("IDLE", "ALERTED")
    days = status["days_to_hatch"] if in_use else None
    return {
        "phase": record["phase"],
        "attention": record["attention"],
        "eggs": status["eggs"],
        "stage": status["stage"] if in_use else None,
        "days_to_hatch": None if days is None else round(days, 1),
        "led": led(record),  # the colour it should be; the trap follows at its next readings
        "missed_hours": round(record["missed_hours"], 1) if in_use else None,
        "days_to_safety_drain": round(max(LIMIT_DAYS - age, 0), 1) if in_use else None,
        "alert": record["alert"],
        "photo": record["photo"],
        "drain_reason": record["drain_reason"],
        "decisions": record["decisions"],
    }
