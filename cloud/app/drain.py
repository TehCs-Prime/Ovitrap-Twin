"""Our own trap: egg timing, alert, Allow, drain and LED.

NO_WATER -> IDLE -> ALERTED -> ALLOWED -> DRAINING -> EMPTY -> (Allow: clean stick is in) -> NO_WATER
Safety limit: IDLE or ALERTED -> ALLOWED without waiting for anyone, 1 day before the first pupa.
DRAINING -> FAILED if the trap is not dry in time.

Everything is kept in one record in storage, so a server restart loses nothing.
"""
from datetime import datetime
from uuid import uuid4

from .twin import FASTEST_WATER, TrapEggs

PUPA_MARGIN_DAYS = 1      # our choice: drain by itself this long before the first pupa
DRAIN_FAILED_AFTER = 120  # agreed: real seconds

# Design choice, in real seconds: the camera page looks for a request every 5 s, and an old request
# must not take a photo when somebody opens that page much later.
CAPTURE_WAITS = 60

SKIP_MAX_DAYS = 30  # Skip gives up here. Even at 24 C the limit comes after 9.4 days

KEEP_DAYS = 30    # the length of the replay on the dashboard
KEEP_EVENTS = 20  # design choice: enough for the alert list, and the record stays small

SENSOR_NAMES = {"water_temp_c": "Water temperature", "air_temp_c": "Air temperature",
                "humidity_pct": "Humidity", "water_level_adc": "Water level"}


def new_record():
    return {
        "phase": "NO_WATER",
        "eggs": TrapEggs().save(),
        "filled_at": None,
        # The safety limit has its own growth clock. It never waits for a photo or a sensor.
        "limit": TrapEggs().save(),
        "limit_until": None,    # the clock has counted up to here
        "limit_guessed": False,  # no usable water temperature now, so the fastest growth is used
        "measured_hours": 0.0,  # time since filling with a usable water temperature
        "missed_hours": 0.0,    # time since filling without one: eggs may be further along
        "skipped_hours": 0,     # demo only: time that staff skipped since filling
        "photo": None,
        "photo_request": None,  # staff asked the phone for a photo
        "alert": None,
        "attention": [],
        "drain_since": None,
        "drain_reason": None,
        "decisions": [],      # who pressed what, and when
        "events": [],         # the newest things that happened, for the alert list
        "days": [],           # one line per calendar day, for the replay
    }


def _note(record, kind, text, now):
    record["events"] = [*record["events"], {"time": now.isoformat(), "kind": kind,
                                            "text": text}][-KEEP_EVENTS:]


def _note_day(record, now):
    """Status and eggs at the last reading of each day. A day without readings has no line."""
    today = {"day": now.date().isoformat(), "status": map_status(record), "eggs": record["eggs"]["count"]}
    older = [day for day in record.get("days", []) if day["day"] != today["day"]]
    record["days"] = [*older, today][-KEEP_DAYS:]


def _raise_alert(record, kind, text, now):
    _note(record, kind, text, now)
    record["alert"] = {"id": uuid4().hex, "kind": kind, "text": text,
                       "raised_at": now.isoformat(), "decision": None}


def _start_drain(record, reason, now):
    _note(record, "drain", f"Drain command: {reason}", now)
    record.update(phase="ALLOWED", drain_since=None, drain_reason=reason, alert=None)
    return [("DRAIN", None)]


def days_since_fill(record, now, hours_per_second):
    if record["filled_at"] is None:
        return None
    seconds = (now - datetime.fromisoformat(record["filled_at"])).total_seconds()
    return (seconds * hours_per_second + record.get("skipped_hours", 0)) / 24


def _grow_limit(record, water, now, hours, hours_per_second):
    """Move the clock of the safety limit to now. Time without a good reading grows fastest."""
    clock = TrapEggs.load(record.get("limit") or TrapEggs().save())
    until = datetime.fromisoformat(record.get("limit_until") or record["filled_at"])
    elapsed = max((now - until).total_seconds() * hours_per_second, 0)
    measured = min(hours, elapsed) if water["status"] == "ok" else 0
    clock.grow(FASTEST_WATER, elapsed - measured)
    if water["status"] == "ok":
        clock.grow(water["value"], measured)
    record.update(limit=clock.save(), limit_until=now.isoformat(),
                  limit_guessed=water["status"] != "ok")


def days_to_limit(record, now, hours_per_second):
    """Days until the trap drains by itself, if the water stays as it is now."""
    clock = TrapEggs.load(record.get("limit") or TrapEggs().save())
    until = datetime.fromisoformat(record.get("limit_until") or record["filled_at"])
    passed = (now - until).total_seconds() * hours_per_second / 24
    return clock.days_to_pupa() - PUPA_MARGIN_DAYS - passed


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
        # Water and a clean stick are in: the egg clock and the safety limit start now.
        record.update(phase="IDLE", filled_at=now.isoformat(), limit_until=now.isoformat())
    elif record["phase"] in ("IDLE", "ALERTED"):
        _grow_limit(record, water, now, hours, hours_per_second)
        if water["status"] == "ok" and hours:
            eggs = TrapEggs.load(record["eggs"])
            eggs.grow(water["value"], hours)
            record["eggs"] = eggs.save()
            record["measured_hours"] += hours
        if tube != "closed":
            record.update(phase="DRAINING", drain_since=now.isoformat(), alert=None,
                          drain_reason="the trap's own safety limit")
            _note(record, "drain", "The trap drained by itself", now)
        elif days_to_limit(record, now, hours_per_second) <= 0:
            commands += _start_drain(record, "safety limit, before the first pupa", now)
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
    problems = _needs_attention(record, cleaned)
    for problem in problems:
        if problem not in record["attention"]:  # only when it is new
            _note(record, "attention", problem, now)
    record["attention"] = problems
    _note_day(record, now)
    return commands


def on_photo(record, photo, now):
    """photo: {"id", "aedes_count", "steps"}. Only a trap in use has eggs to time."""
    record["photo"] = photo
    record["photo_request"] = None
    if record["phase"] in ("IDLE", "ALERTED"):
        record["eggs"]["count"] = photo["aedes_count"]
        _check_eggs(record, now)


def ask_photo(record, now):
    """The camera page on the phone sees this request and takes a photo."""
    record["photo_request"] = {"id": uuid4().hex, "time": now.isoformat()}


def _open_request(record, now):
    request = record.get("photo_request")
    if request is None:
        return None
    age = (now - datetime.fromisoformat(request["time"])).total_seconds()
    return request["id"] if age <= CAPTURE_WAITS else None


def decide(record, alert_id, decision, who, now):
    """Staff pressed Allow or Wait. Returns commands, or None if that alert is no longer open."""
    alert = record["alert"]
    if alert is None or alert["id"] != alert_id:
        return None
    record["decisions"].append({"alert": alert["kind"], "decision": decision, "who": who,
                                "time": now.isoformat()})
    alert["decision"] = decision
    _note(record, "decision", f"{who} pressed {decision.capitalize()}", now)
    if decision == "wait":
        return []  # the alert stays open, and the safety limit does not move
    if alert["kind"] == "empty":
        fresh = new_record() | {"decisions": record["decisions"], "events": record["events"],
                                 "days": record.get("days", [])}
        record.update(fresh)
        return [("CLOSE_DRAIN", None)]
    return _start_drain(record, f"allowed by {who}", now)


def skip(record, water, who, now, hours_per_second):
    """Demo only: jump to the next event. First the alert, then the trap draining by itself.

    The eggs and the safety limit grow hour by hour with the normal formulas, at the water
    temperature of now. Returns the hours skipped and the commands, or None if nothing would happen.
    """
    alerted = record["phase"] == "ALERTED"
    trial = record | {"eggs": dict(record["eggs"]), "limit": dict(record["limit"])}
    for hours in range(1, 24 * SKIP_MAX_DAYS + 1):
        for name in ("eggs", "limit"):
            clock = TrapEggs.load(trial[name])
            clock.grow(water, 1)
            trial[name] = clock.save()
        drains = days_to_limit(trial, now, hours_per_second) <= 0
        if drains or (not alerted and TrapEggs.load(trial["eggs"]).status()["advise_drain"]):
            break
    else:
        return None
    record.update(eggs=trial["eggs"], limit=trial["limit"],
                  measured_hours=record["measured_hours"] + hours,
                  skipped_hours=record.get("skipped_hours", 0) + hours)
    record["decisions"].append({"alert": f"{hours / 24:.1f} days", "decision": "skip", "who": who,
                                "time": now.isoformat()})
    _note(record, "decision", f"{who} skipped {hours / 24:.1f} days for the demo", now)
    if drains:
        return hours, _start_drain(record, "safety limit, before the first pupa", now)
    _check_eggs(record, now)
    return hours, []


def led(record):
    """The LED shows the status of the trap, never the population."""
    if record["phase"] in ("ALLOWED", "DRAINING"):
        return "blue"
    return "green" if record["phase"] == "IDLE" and not record["attention"] else "red"


def map_status(record):
    """One word for the map. Same meaning as the LED."""
    return {"green": "fine", "blue": "draining", "red": "attention"}[led(record)]


def show(record, now, hours_per_second):
    """What the dashboard shows about our trap."""
    status = TrapEggs.load(record["eggs"]).status()
    in_use = record["phase"] in ("IDLE", "ALERTED")
    days = status["days_to_hatch"] if in_use else None
    since_service = days_since_fill(record, now, hours_per_second)
    return {
        "phase": record["phase"],
        # Last service: when a clean stick and water were last put in.
        "serviced_at": record["filled_at"],
        "days_since_service": None if since_service is None else round(since_service, 1),
        "attention": record["attention"],
        "eggs": status["eggs"],
        "stage": status["stage"] if in_use else None,
        "days_to_hatch": None if days is None else round(days, 1),
        "led": led(record),  # the colour it should be; the trap follows at its next readings
        "missed_hours": round(record["missed_hours"], 1) if in_use else None,
        "days_to_safety_drain": round(max(days_to_limit(record, now, hours_per_second), 0), 1)
        if in_use else None,
        "limit_guessed": record.get("limit_guessed", False) if in_use else None,
        "alert": record["alert"],
        "photo": record["photo"],
        "photo_request": _open_request(record, now),
        "drain_reason": record["drain_reason"],
        "decisions": record["decisions"],
        "events": record["events"],
        "days": record.get("days", []),
        "status": map_status(record),
    }
