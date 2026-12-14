"""Driver boundary only: no bus scanning, pin configuration or synthetic readings."""
import math
from datetime import datetime, timezone
from typing import Protocol

NAMES = ("front_distance", "left_distance", "right_distance", "rear_distance",
         "left_force", "right_force", "rear_force", "lidar_distance", "depth_distance", "contact_force")


class SensorDriver(Protocol):
    def sample(self) -> dict:
        """Return SensorFrame with hardware source and acquisition timestamps."""
        ...


class SensorRegistry:
    """An installed driver may publish samples; default is explicitly unattached."""
    def __init__(self):
        self.samples = {}

    def publish(self, name, value, updated_at=None):
        if name not in NAMES or isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("unsupported sensor or value")
        if not math.isfinite(value) or value < 0:
            raise ValueError("sensor value must be finite and nonnegative")
        self.samples[name] = {"value": value, "updated_at": updated_at or datetime.now(timezone.utc).isoformat()}

    def sample(self):
        stamp = datetime.now(timezone.utc)
        values = {}
        for name in NAMES:
            sample = self.samples.get(name)
            stale = False
            if sample:
                try:
                    age = (stamp - datetime.fromisoformat(sample["updated_at"])).total_seconds()
                    stale = not 0 <= age <= 2
                except (ValueError, TypeError):
                    stale = True
            values[name] = {"source": "hardware", "valid": bool(sample) and not stale, "stale": stale,
                            "value": sample["value"] if sample and not stale else None,
                            "updated_at": sample["updated_at"] if sample else None}
        return {"source": "hardware", "updated_at": stamp.isoformat(), "values": values}
