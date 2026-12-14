"""Transport-independent sensor validity. Never fill missing hardware samples."""
import math
from datetime import datetime, timezone, timedelta
import time

SENSOR_NAMES = (
    "front_distance", "left_distance", "right_distance", "rear_distance",
    "left_force", "right_force", "rear_force", "lidar_distance", "depth_distance",
    "contact_force",
)
STALE_SECONDS = 2.0


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def age_seconds(value):
    try:
        date = (datetime.fromtimestamp(value, timezone.utc) if isinstance(value, (int, float))
                else datetime.fromisoformat(str(value).replace("Z", "+00:00")))
        return (datetime.now(timezone.utc) - date).total_seconds()
    except (ValueError, TypeError, OverflowError, OSError):
        return float("inf")


def sensor_frame(values, source, updated_at=None):
    stamp = updated_at or timestamp()
    return {"source": source, "updated_at": stamp, "values": {
        name: {"value": values.get(name), "valid": finite(values.get(name)),
               "stale": False, "updated_at": stamp if finite(values.get(name)) else None, "source": source}
        for name in SENSOR_NAMES}}


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def hardware_frame(data, previous=None):
    stamp = data.get("timestamp", timestamp())
    supplied = data.get("sensor_frame") or {}
    samples = supplied.get("values") or {}
    simulated = data.get("source") == "simulation" or data.get("chassis_mode") == "virtual"
    result = sensor_frame({}, "hardware", stamp)
    mm_keys = {"front_distance": "front_depth_mm", "left_distance": "left_tof_mm",
               "right_distance": "right_tof_mm", "rear_distance": "rear_tof_mm"}
    for name in SENSOR_NAMES:
        sample = samples.get(name, {})
        updated = sample.get("updated_at", supplied.get("updated_at", stamp))
        value = sample.get("value")
        valid = sample.get("valid") is True and supplied.get("source") == "hardware"
        if not sample and not simulated:
            raw_key = mm_keys.get(name)
            if raw_key and raw_key in data:
                raw = data[raw_key]
                value = raw / 1000 if finite(raw) and raw > 0 else None
                valid = value is not None
                if name != "front_distance" and "tof_valid_mask" in data:
                    bit = {"left_distance": 1, "right_distance": 2, "rear_distance": 4}[name]
                    valid = valid and bool(int(data["tof_valid_mask"]) & bit)
            elif name.endswith("_distance") and name in data:
                value, valid = data[name], finite(data[name])
        if not sample and not finite(value):
            updated = None
        age = age_seconds(updated)
        stale = updated is not None and not (-1 <= age <= STALE_SECONDS)
        valid = bool(valid and finite(value) and value >= 0 and not simulated and not stale)
        result["values"][name] = {"value": value if valid else None, "valid": valid,
                                  "stale": stale, "updated_at": updated, "source": "hardware"}
    return _tof_receive(result, data, previous)


def refresh_frame(frame, online=True):
    values = {}
    for name, sample in frame["values"].items():
        if name in _TOF_BITS and "_tof_clock" in frame:
            values[name] = _tof_refresh(sample, frame, online)
            continue
        stale = sample["updated_at"] is not None and (
            sample.get("stale", False) or not online or age_seconds(sample["updated_at"]) > STALE_SECONDS)
        values[name] = {**sample, "stale": stale, "valid": sample["valid"] and not stale,
                        "value": sample["value"] if sample["valid"] and not stale else None}
    return {**{k: v for k, v in frame.items() if k != "_tof_clock"}, "values": values}

# RBIDE_TOF_MONOTONIC_V1: CAN age is measured on the Agent's monotonic clock.
# Never use the RDK wall clock to decide the validity of these three samples.
_TOF_BITS = {"left_distance": 1, "right_distance": 2, "rear_distance": 4}


def _tof_receive(result, data, previous):
    if not any(k in data for k in ("tof_can_rx", "tof_can_age_seconds", "tof_valid_mask")):
        return result  # Legacy devices retain the original validity rules.
    now = time.monotonic()
    rx = data.get("tof_can_rx")
    age = data.get("tof_can_age_seconds")
    mask = data.get("tof_valid_mask")
    supplied = data.get("sensor_frame") or {}
    samples = supplied.get("values") or {}
    physical = (data.get("source") == "hardware" and data.get("chassis_mode") != "virtual"
                and supplied.get("source") == "hardware")
    metadata_ok = (type(rx) is int and rx > 0 and finite(age) and 0 <= age <= STALE_SECONDS
                   and type(mask) is int and 0 <= mask <= 7 and physical)
    candidate = now - float(age) if metadata_ok else None
    prev = (previous or {}).get("_tof_clock") or {}
    old_rx, old_at = prev.get("rx"), prev.get("at")
    if type(old_rx) is int and type(rx) is int and rx <= old_rx:
        if rx < old_rx or not finite(old_at):
            candidate = None
        elif candidate is not None:
            candidate = min(old_at, candidate)  # Repeated reports cannot renew a sample.
    # Keep the high-water mark even when one report is invalid. A reconnect
    # creates a fresh adapter telemetry cache, as in the original implementation.
    last_rx = max(rx, old_rx) if type(rx) is int and type(old_rx) is int else (rx if type(rx) is int else old_rx)
    at = candidate
    result["_tof_clock"] = {"rx": last_rx, "at": at}
    for name, bit in _TOF_BITS.items():
        sample = samples.get(name) or {}
        value = sample.get("value")
        stale = (at is None or now - at > STALE_SECONDS or sample.get("stale") is True)
        valid = (not stale and sample.get("valid") is True and sample.get("stale") is False
                 and sample.get("source", "hardware") == "hardware" and bool(mask & bit)
                 and finite(value) and value > 0)
        result["values"][name] = {
            "value": value if valid else None, "valid": bool(valid), "stale": stale,
            "updated_at": _pc_sample_time(now - at) if at is not None else (timestamp() if rx else None),
            "source": "hardware"}
    return result


def _pc_sample_time(age):
    return (datetime.now(timezone.utc) - timedelta(seconds=max(0.0, age))).isoformat()


def _tof_refresh(sample, frame, online):
    at = frame["_tof_clock"].get("at")
    age = max(0., time.monotonic() - at) if finite(at) else float("inf")
    stale = not online or sample.get("stale", False) or age > STALE_SECONDS
    valid = sample.get("valid", False) and not stale
    # Convert to receiver wall time for the existing local-browser display only.
    # The expiry decision above is monotonic and cannot be reset by a clock jump.
    stamp = _pc_sample_time(age) if math.isfinite(age) else sample.get("updated_at")
    return {**sample, "updated_at": stamp, "stale": bool(stale), "valid": bool(valid),
            "value": sample.get("value") if valid else None}
