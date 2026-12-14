from dataclasses import dataclass
from pathlib import Path
import os


# 本地运行配置不应覆盖进程中已经显式设置的环境变量。
# An environment file must not override explicitly supplied process variables.
def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Config:
    robot_id: str
    server_host: str
    server_port: int
    reconnect_seconds: float
    heartbeat_seconds: float
    chassis_mode: str
    can_interface: str
    real_max_pwm: float
    real_control_period: float
    real_linear_speed_mps: float
    real_lateral_speed_mps: float
    real_angular_speed_dps: float

    @property
    def device_url(self) -> str:
        return f"ws://{self.server_host}:{self.server_port}/ws/device/{self.robot_id}"


# 默认使用虚拟底盘；连接实机时由部署配置显式选择 CAN。
# Default to a virtual chassis; explicitly select CAN for hardware deployment.
def load_config() -> Config:
    _load_env_file(Path(__file__).with_name(".env"))
    return Config(
        robot_id=os.getenv("ROBOT_ID", "robot_01"),
        server_host=os.getenv("SERVER_HOST", "127.0.0.1"),
        server_port=int(os.getenv("SERVER_PORT", "8000")),
        reconnect_seconds=float(os.getenv("AGENT_RECONNECT_SECONDS", "2")),
        heartbeat_seconds=float(os.getenv("HEARTBEAT_SECONDS", "5")),
        chassis_mode=os.getenv("CHASSIS_MODE", "virtual").strip().lower(),
        can_interface=os.getenv("CAN_INTERFACE", "can0").strip(),
        real_max_pwm=float(os.getenv("REAL_MAX_PWM", "0.20")),
        real_control_period=float(os.getenv("REAL_CONTROL_PERIOD", "0.10")),
        real_linear_speed_mps=float(os.getenv("REAL_LINEAR_SPEED_MPS", "0.15")),
        real_lateral_speed_mps=float(os.getenv("REAL_LATERAL_SPEED_MPS", "0.04")),
        real_angular_speed_dps=float(os.getenv("REAL_ANGULAR_SPEED_DPS", "60")),
    )
