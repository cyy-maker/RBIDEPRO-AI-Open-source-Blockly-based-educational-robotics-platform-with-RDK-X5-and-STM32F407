import os
import socket
import asyncio
import ipaddress
import httpx
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.acceptance import router as acceptance_router
from app.ai.analyzer import analyze_program
from app.api.projects import ProjectStore
from app.models.ir import RobotIR, StrictModel
from app.models.project import ProjectInput
from app.robot.manager import RobotManager
from app.network.udp_receiver import UdpTextReceiver, configured_udp_port  # RBIDEPRO_UDP_REAL_RECEIVE_V1
from app.validator import validate_program

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")


@asynccontextmanager
# 应用生命周期集中管理机器人和网络资源，退出时应释放后台任务。
# Application lifespan owns shared robot/network resources and their shutdown.
async def lifespan(app: FastAPI):
    app.state.robot_manager = RobotManager()
    database_path = os.getenv("DATABASE_PATH", str(BACKEND_DIR / "data" / "projects.sqlite3"))
    app.state.projects = ProjectStore(database_path)
    def on_udp_packet(packet: dict) -> None:
        app.state.robot_manager.get_robot(app.state.robot_manager.selected_robot_id).publish_event(
            "udp_packet_received", {**packet, "robot_id": app.state.robot_manager.selected_robot_id}
        )
    app.state.udp_receiver = UdpTextReceiver(on_udp_packet, port=configured_udp_port())
    await app.state.udp_receiver.start()
    try:
        yield
    finally:
        await app.state.udp_receiver.stop()
        await app.state.robot_manager.shutdown()


app = FastAPI(title="华光智能机器人 Blockly", version="1.0.0", lifespan=lifespan)
app.include_router(acceptance_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False, allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def limit_request_size(request: Request, call_next):
    if request.method in ("POST", "PUT"):
        # 对分块请求也生效，不仅依赖可伪造的 Content-Length。
        chunks = []
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > 1_100_000:
                return JSONResponse(status_code=413, content={"detail": "请求超过 1 MB，请减少程序大小。"})
            chunks.append(chunk)
        request._body = b"".join(chunks)
    try:
        return await call_next(request)
    except RecursionError:
        return JSONResponse(status_code=422, content={"detail": "JSON 嵌套过深。"})


def manager(request: Request) -> RobotManager:
    return request.app.state.robot_manager


def get_robot_or_404(robot_manager: RobotManager, robot_id: str):
    try:
        return robot_manager.get_robot(robot_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="机器人不存在。") from exc


def extract_program(raw: Any) -> Any:
    if isinstance(raw, dict) and isinstance(raw.get("program"), dict) and "robot_id" in raw:
        program = dict(raw["program"])
        program.setdefault("robot_id", raw["robot_id"])
        return program
    return raw


@app.get("/api/health")
async def health():
    return {"status": "ok", "version": "10.0.0", "sim_reset_revision": "V10.4", "udp_receive_revision": "V1", "ai_configured": bool(os.getenv("DEEPSEEK_API_KEY", "").strip())}


@app.get("/api/network/udp/status")
async def udp_status(request: Request):
    """Real PC-side UDP receive status; does not report RDK send events as delivery."""
    return request.app.state.udp_receiver.status()


@app.post("/api/program/validate")
async def validate(raw: Any = Body(...)):
    return validate_program(extract_program(raw))


@app.post("/api/program/run")
# 程序先校验再执行；保持 RobotIR 和前端生成器的接口一致。
# Validate the program before execution; preserve the RobotIR/generator contract.
async def run(request: Request, raw: Any = Body(...)):
    target = raw.get("target") if isinstance(raw, dict) else None
    requested_robot = raw.get("robot_id") if isinstance(raw, dict) else None
    raw = extract_program(raw)
    validation = validate_program(raw)
    if not validation.valid:
        raise HTTPException(status_code=422, detail=validation.model_dump())
    ir = RobotIR.model_validate(raw)
    if requested_robot != ir.robot_id:
        raise HTTPException(status_code=409, detail="请求设备与 IR 设备不一致。")
    try:
        run_id = await manager(request).start_program(ir.robot_id, ir, target)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"accepted": True, "robot_id": ir.robot_id, "target": manager(request).target,
            "run_id": run_id, "issues": [i.model_dump() for i in validation.issues]}


class TargetRequest(StrictModel):
    target: Literal["SIM", "RDK"]


class SelectPhysicalRobotRequest(StrictModel):
    robot_id: Literal["robot_01", "robot_02", "robot_03", "robot_04"]


@app.get("/api/execution/robot")
async def active_physical_robot(request: Request):
    return {"selected_robot_id": manager(request).selected_robot_id}


@app.post("/api/execution/robot")
async def select_physical_robot(request: Request, body: SelectPhysicalRobotRequest):
    if not request.client or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(status_code=403, detail="Robot selection only allowed on local PC")
    try:
        manager(request).select_robot_id(body.robot_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"selected_robot_id": manager(request).selected_robot_id}


@app.post("/api/execution/target")
async def select_target(request: Request, body: TargetRequest):
    try:
        manager(request).select_target(body.target)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"target": body.target}


class PauseRequest(StrictModel):
    paused: bool


@app.post("/api/simulation/pause")
async def pause_simulation(request: Request, body: PauseRequest):
    await manager(request).get_robot("robot_sim_01").pause(body.paused)
    return {"paused": body.paused}


class RobotRequest(StrictModel):
    robot_id: str


@app.post("/api/program/stop")
async def stop(request: Request, body: RobotRequest):
    try:
        await manager(request).stop_robot(body.robot_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="机器人不存在。") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    state = manager(request).get_robot(body.robot_id).telemetry()
    return {"stopped": state["program_state"] == "stopped", "robot_id": body.robot_id}


@app.get("/api/settings/ai")
async def ai_settings():
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    return {
        "configured": bool(key),
        "model": os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
    }


@app.post("/api/settings/ai")
async def set_ai_settings(raw: Any = Body(...)):
    if not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail="???????")

    api_key = raw.get("api_key")

    if not isinstance(api_key, str) or not api_key.strip():
        raise HTTPException(status_code=422, detail="?????? API Key?")

    api_key = api_key.strip()

    if len(api_key) > 1024:
        raise HTTPException(status_code=422, detail="API Key ?????")

    os.environ["DEEPSEEK_API_KEY"] = api_key

    model = raw.get("model")
    if isinstance(model, str) and model.strip():
        os.environ["DEEPSEEK_MODEL"] = model.strip()

    return {
        "configured": True,
        "model": os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
    }


@app.post("/api/settings/ai/disconnect")
async def disconnect_ai():
    os.environ.pop("DEEPSEEK_API_KEY", None)
    return {
        "configured": False,
        "model": os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
    }


@app.post("/api/ai/analyze-program")
async def analyze(raw: Any = Body(...)):
    return await analyze_program(extract_program(raw))




@app.post("/api/rdk/connect")
async def connect_rdk(raw: Any = Body(...)):
    raise HTTPException(status_code=409, detail="Use the verified 10_IMPORT_ROBOT_PROFILE and 03_TAKEOVER_TO_THIS_PC tools. The legacy 8765 connector is disabled in multi4.")
    if not isinstance(raw, dict):
        raise HTTPException(status_code=422, detail="请求格式错误。")

    rdk_ip = str(raw.get("rdk_ip", "")).strip()

    try:
        address = ipaddress.ip_address(rdk_ip)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="RDK IP 格式错误。") from exc

    if address.version != 4:
        raise HTTPException(status_code=422, detail="当前仅支持 IPv4。")

    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect((rdk_ip, 8765))
        pc_ip = sock.getsockname()[0]
        sock.close()
    except OSError as exc:
        raise HTTPException(status_code=502, detail="无法确定 PC 局域网地址。") from exc

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                f"http://{rdk_ip}:8765/connect",
                json={
                    "server_host": pc_ip,
                    "server_port": 8000,
                },
            )
            response.raise_for_status()
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail="无法连接 RDK，请检查 IP、网络和 RDK 是否已开机。",
        ) from exc

    return {
        "ok": True,
        "rdk_ip": rdk_ip,
        "pc_ip": pc_ip,
        "message": "RDK 已收到连接配置，Agent 正在重新连接。",
    }

@app.get("/api/robots")
async def robots(request: Request):
    return manager(request).list_robots()


@app.get("/api/robots/{robot_id}")
async def robot_status(robot_id: str, request: Request):
    return get_robot_or_404(manager(request), robot_id).telemetry()


@app.post("/api/robots/{robot_id}/reset")
async def reset_robot(robot_id: str, request: Request):
    robot = get_robot_or_404(manager(request), robot_id)
    await robot.reset()
    return robot.telemetry()


@app.get("/api/robots/{robot_id}/history")
async def history(robot_id: str, request: Request):
    return get_robot_or_404(manager(request), robot_id).summary()


@app.post("/api/ai/analyze-run")
async def analyze_run(request: Request, body: RobotRequest):
    # 为下一阶段保留摘要接口；不发送每帧轨迹，也不调用模型。
    return {"status": "placeholder", "summary": "本次运行摘要已准备，AI运行分析将在后续版本提供。",
            "run_summary": get_robot_or_404(manager(request), body.robot_id).summary()}


@app.get("/api/projects")
def list_projects(request: Request):
    return request.app.state.projects.list()


@app.post("/api/projects")
def save_project(request: Request, body: ProjectInput):
    try:
        return request.app.state.projects.save(body)
    except (ValueError, RecursionError) as exc:
        raise HTTPException(status_code=422, detail="项目数据格式不合法或超过 1 MB。") from exc


@app.get("/api/projects/{project_id}")
def get_project(project_id: str, request: Request):
    project = request.app.state.projects.get(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在。")
    return project


@app.websocket("/ws/robots/{robot_id}")
# 浏览器订阅机器人事件；此连接不是实机设备的注册入口。
# Browser event subscription is distinct from hardware-device registration.
async def robot_socket(websocket: WebSocket, robot_id: str):
    # 同源代理与本地 Vite 开发地址；阻止其他网站操作本地连接。
    origin = websocket.headers.get("origin")
    own_origin = f"{'https' if websocket.url.scheme == 'wss' else 'http'}://{websocket.headers.get('host')}"
    if origin and origin not in (own_origin, "http://localhost:5173", "http://127.0.0.1:5173",
                                  "http://localhost:8000", "http://127.0.0.1:8000"):
        await websocket.close(code=1008)
        return
    try:
        robot = websocket.app.state.robot_manager.get_robot(robot_id)
    except KeyError:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    queue = robot.subscribe()
    try:
        await websocket.send_json({"type": "telemetry", "robot_id": robot_id, "data": robot.telemetry()})
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=1)
            except asyncio.TimeoutError:
                event = {"type": "telemetry", "robot_id": robot_id, "data": robot.telemetry()}
            await websocket.send_json(event)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        robot.unsubscribe(queue)


@app.websocket("/ws/device/{robot_id}")
# 实机注册入口；robot_id、事件结构和 Agent 协议必须一致。
# Hardware registration endpoint: identity and event schema must match the Agent protocol.
async def device_socket(websocket: WebSocket, robot_id: str):
    await websocket.accept()
    registered = False
    try:
        first = await websocket.receive_json()
        if first.get("type") != "register":
            await websocket.send_json({"type": "error", "data": {"code": "register_required", "message": "设备必须先注册。"}})
            await websocket.close(code=1008)
            return
        data = first.get("data") if isinstance(first.get("data"), dict) else {}
        if data.get("robot_id") != robot_id:
            await websocket.send_json({"type": "error", "data": {"code": "robot_id_mismatch", "message": "robot_id不匹配。"}})
            await websocket.close(code=1008)
            return
        try:
            robot = await manager(websocket).register_device(robot_id, websocket, data)
        except (KeyError, ValueError):
            await websocket.send_json({"type": "error", "data": {"code": "unknown_robot", "message": "robot_id is not registered as an RDK device."}})
            await websocket.close(code=1008)
            return
        registered = True
        await websocket.send_json({"type": "registered", "data": {"robot_id": robot_id}})
        if robot.stop_pending:
            await robot.stop()
        while True:
            event = await asyncio.wait_for(websocket.receive_json(), timeout=6)
            event_type = event.get("type")
            if event_type == "heartbeat":
                payload = event.get("data") if isinstance(event.get("data"), dict) else {}
                if payload.get("robot_id") == robot_id:
                    robot.heartbeat()
                continue
            robot.receive_device_event(event)
    except (WebSocketDisconnect, RuntimeError, asyncio.TimeoutError):
        pass
    finally:
        if registered:
            try:
                await manager(websocket).disconnect_device(robot_id, websocket)
            except KeyError:
                pass




# HG_FRONTEND_STATIC_V1
# 正式版前端：由 FastAPI 直接提供 Vite build 结果。
# 此代码必须放在所有 API / WebSocket 路由定义之后。
from pathlib import Path as _HgPath
from fastapi.staticfiles import StaticFiles as _HgStaticFiles

import sys as _sys
_HG_FRONTEND_DIR = _HgPath(os.environ["RBIDE_WEB_DIST"]) if os.getenv("RBIDE_WEB_DIST") else (
    _HgPath(_sys._MEIPASS) / "web_dist" if getattr(_sys, "frozen", False)
    else _HgPath(__file__).resolve().parent / "static")

if _HG_FRONTEND_DIR.exists():
    app.mount(
        "/",
        _HgStaticFiles(
            directory=str(_HG_FRONTEND_DIR),
            html=True,
        ),
        name="hg_frontend",
    )
