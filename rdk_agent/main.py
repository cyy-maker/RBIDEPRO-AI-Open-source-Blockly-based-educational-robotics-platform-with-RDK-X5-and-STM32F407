import asyncio
import json
from typing import Any

import websockets

from config import Config, load_config
from protocol import ProtocolError, validate_program
from robot import CanChassis, Chassis, VirtualChassis


AGENT_VERSION = "1.0.2"


# 通过配置选择底盘实现，避免将仿真执行与真实设备控制混用。
# Select the chassis by configuration rather than mixing simulation and hardware.
def create_chassis(config: Config) -> Chassis:
    if config.chassis_mode == "can":
        return CanChassis(
            config.robot_id,
            can_interface=config.can_interface,
            max_pwm=config.real_max_pwm,
            control_period=config.real_control_period,
            linear_speed_mps=config.real_linear_speed_mps,
            lateral_speed_mps=config.real_lateral_speed_mps,
            angular_speed_dps=config.real_angular_speed_dps,
        )
    if config.chassis_mode == "virtual":
        return VirtualChassis(config.robot_id)
    raise ValueError(f"unsupported CHASSIS_MODE: {config.chassis_mode}")


# WebSocket 生命周期负责注册、心跳、遥测及断线重连。
# The WebSocket lifecycle handles registration, heartbeat, telemetry and reconnect.
async def main() -> None:
    config = load_config()
    chassis = create_chassis(config)
    print("RDK Agent starting")
    print(f"Robot ID: {config.robot_id}")
    print(f"Chassis mode: {config.chassis_mode}")
    print(f"Connecting to {config.server_host}:{config.server_port}")
    try:
        while True:
            try:
                async with websockets.connect(config.device_url, max_size=1_000_000) as ws:
                    print("Connected")
                    output_sequence = 0

                    async def emit(event_type: str, data: dict[str, Any]) -> None:
                        nonlocal output_sequence
                        if event_type == "program_output":
                            output_sequence += 1
                            data = {**data, "seq": output_sequence}
                        await ws.send(json.dumps({"type": event_type, "data": data}, ensure_ascii=False, allow_nan=False))

                    await emit("register", {"robot_id": config.robot_id, "device_type": "rdk_x5", "agent_version": AGENT_VERSION})
                    reply = json.loads(await ws.recv())
                    if reply.get("type") != "registered":
                        raise RuntimeError(f"register failed: {reply}")
                    print(f"Registered {config.robot_id}")

                    tasks = [
                        asyncio.create_task(heartbeat_loop(ws, config.robot_id, config.heartbeat_seconds)),
                        asyncio.create_task(telemetry_loop(ws, chassis)),
                        asyncio.create_task(command_loop(ws, chassis, config.robot_id, emit)),
                    ]
                    done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
                    for task in pending:
                        task.cancel()
                    for task in done:
                        task.result()
            except Exception as exc:
                print(f"Disconnected: {exc}")
            await chassis.stop(chassis.run_id, None, reason="disconnect")
            print(f"Reconnecting in {config.reconnect_seconds} seconds")
            await asyncio.sleep(config.reconnect_seconds)
    finally:
        await chassis.stop(chassis.run_id, None, reason="shutdown")


async def heartbeat_loop(ws, robot_id: str, seconds: float) -> None:
    while True:
        await asyncio.sleep(seconds)
        await ws.send(json.dumps({"type": "heartbeat", "data": {"robot_id": robot_id}}, ensure_ascii=False))


async def telemetry_loop(ws, chassis: Chassis) -> None:
    while True:
        await ws.send(json.dumps({"type": "telemetry", "data": chassis.telemetry()}, ensure_ascii=False, allow_nan=False))
        await asyncio.sleep(0.1)


async def command_loop(ws, chassis: Chassis, robot_id: str, emit) -> None:
    async for raw in ws:
        try:
            message = json.loads(raw)
            event_type = message.get("type")
            data = message.get("data") if isinstance(message.get("data"), dict) else {}
            if data.get("robot_id") != robot_id:
                raise ProtocolError("robot_id does not match")
            if event_type == "run_program":
                program = validate_program(data.get("program"), robot_id)
                if chassis.program_state == "running":
                    await emit("error", {"robot_id": robot_id, "run_id": data.get("run_id"), "code": "robot_busy"})
                    continue
                await chassis.start_program(program, data.get("run_id"), emit)
            elif event_type == "stop":
                await chassis.stop(data.get("run_id"), emit, reason="user")
            else:
                await emit("warning", {"robot_id": robot_id, "run_id": data.get("run_id"), "message": "unknown command ignored"})
        except ProtocolError as exc:
            await emit("error", {"robot_id": robot_id, "code": "invalid_program", "message": str(exc)})
        except json.JSONDecodeError:
            await emit("error", {"robot_id": robot_id, "code": "invalid_json", "message": "invalid JSON received"})


if __name__ == "__main__":
    asyncio.run(main())
