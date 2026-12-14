from datetime import datetime, timezone, timedelta
import pytest
from robot.sensors import SensorRegistry
from robot.program_runtime import evaluate, ensure_number
from protocol import validate_expression


def test_unattached_stale_and_valid_driver_samples():
    registry = SensorRegistry()
    expression = {"kind": "sensor", "name": "left_distance", "block_id": "tof"}
    validate_expression(expression)
    absent = evaluate(expression, {}, {"sensor_frame": registry.sample()})
    assert "未接入" in absent
    with pytest.raises(ValueError):
        ensure_number(absent)
    registry.publish("left_distance", .42)
    assert evaluate(expression, {}, {"sensor_frame": registry.sample()}) == .42
    registry.publish("left_distance", 1, (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat())
    assert "数据过期" in evaluate(expression, {}, {"sensor_frame": registry.sample()})
    for value in (float("nan"), float("inf"), -1, True):
        with pytest.raises(ValueError):
            registry.publish("left_distance", value)
