"""Sensor cleaning rules.

For each sensor: reject impossible samples, then take the median of the rest.
"""
from statistics import median

MIN_VALID_SAMPLES = 2  # one sample alone cannot be checked against another

# name: (lowest possible, highest possible, difference allowed between trap and server)
# Water: liquid above 0 C; 60 C is a design choice, far above any trap or our 38 C demo.
# Air: the DHT11 measures 0 to 50 C. Humidity: a percentage. Level: the ESP32 reads 12 bits.
# Allowed difference: one step of rounding, 0.1 C for temperature and 1 for whole numbers.
LIMITS = {
    "water_temp_c": (0, 60, 0.1),
    "air_temp_c": (0, 50, 0.1),
    "humidity_pct": (0, 100, 1),
    "water_level_adc": (0, 4095, 1),
}


def reject_reason(name, value):
    """Why this sample cannot be trusted, or None if it is fine."""
    if value is None:
        return "no reading"
    if name == "water_temp_c" and value == -127:
        return "probe disconnected"  # the DS18B20 library returns -127 for this
    if name == "water_temp_c" and value == 85:
        return "probe start-up value"  # the DS18B20 holds 85 until its first measurement
    low, high, _ = LIMITS[name]
    if not low <= value <= high:
        return f"outside {low} to {high}"
    return None


def clean_samples(name, samples):
    accepted, rejected = [], []
    for value in samples:
        reason = reject_reason(name, value)
        if reason:
            rejected.append({"value": value, "reason": reason})
        else:
            accepted.append(value)
    enough = len(accepted) >= MIN_VALID_SAMPLES
    return {
        "value": round(median(accepted), 2) if enough else None,
        "status": "ok" if enough else "sensor fault",
        "raw": samples,
        "accepted": accepted,
        "rejected": rejected,
    }


def values_differ(name, trap_value, server_value):
    if trap_value is None or server_value is None:
        return trap_value is not server_value
    return abs(trap_value - server_value) > LIMITS[name][2]


def level_state(adc, dry_below, flooded_above):
    if adc is None:
        return "unknown"
    if adc < dry_below:
        return "dry"
    if adc > flooded_above:
        return "flooded"
    return "normal"


def clean_reading(raw, trap_clean, dry_below, flooded_above):
    """Clean every sensor and compare with the values the trap worked out itself."""
    sensors = {}
    for name in LIMITS:
        result = clean_samples(name, raw[name])
        result["trap_value"] = trap_clean[name]
        result["differs_from_trap"] = values_differ(name, trap_clean[name], result["value"])
        sensors[name] = result

    level = level_state(sensors["water_level_adc"]["value"], dry_below, flooded_above)
    # In a dry trap the probe is measuring air, so its value is not a water temperature.
    if level == "dry" and sensors["water_temp_c"]["status"] == "ok":
        sensors["water_temp_c"]["status"] = "not in water"
    return {"sensors": sensors, "level_state": level}
