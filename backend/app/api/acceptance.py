"""Read-only, on-demand hardware acceptance for RBIDEPRO V10.4.

Never drives motors, toggles cameras/face services, sends UDP packets, modifies
RDK configuration, or claims CAN 0x200 is an encoder RPM. All remote requests
are to fixed ports and paths on a strictly limited IPv4 address.
"""
from __future__ import annotations

import asyncio
import ipaddress
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request

router = APIRouter()
_ALLOWED_NETS = tuple(ipaddress.ip_network(x) for x in (
    '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10'
))


def _target_ip(value: str) -> str:
    try:
        ip = ipaddress.IPv4Address(value.strip())
    except (ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail='请输入正确的 RDK IPv4 地址。') from exc
    if not any(ip in network for network in _ALLOWED_NETS):
        raise HTTPException(status_code=422, detail='仅允许访问私有局域网或 Tailscale IPv4 地址。')
    return str(ip)


def _check(key: str, label: str, state: str, detail: str) -> dict[str, str]:
    return {'key': key, 'label': label, 'state': state, 'detail': detail}


async def _json_get(client: httpx.AsyncClient, address: str, port: int, path: str) -> dict[str, Any]:
    res = await client.get(f'http://{address}:{port}{path}')
    res.raise_for_status()
    obj = res.json()
    if not isinstance(obj, dict):
        raise ValueError('服务响应不是 JSON 对象')
    return obj


async def collect_report(request: Request, ip: str, client: httpx.AsyncClient, robot_id: str) -> dict[str, Any]:
    checks: list[dict[str,str]] = []
    checks.append(_check('pc', 'PC 后端 / V10.4', 'pass', '本机验收接口可用，检查过程不会发送运动指令。'))

    manager = request.app.state.robot_manager
    robot = manager.get_robot(robot_id)
    telemetry = robot.telemetry()
    connection = telemetry.get('connection') or {}
    online = connection.get('online') is True
    checks.append(_check('agent','RDK Agent 注册', 'pass' if online else 'fail',
                         'Agent 已与 PC 后端建立设备连接。' if online else 'RDK 未注册；请检查原软件 RDK 连接状态。'))

    udp = request.app.state.udp_receiver.status()
    listen = udp.get('listening') is True
    packets = udp.get('received_count',0)
    checks.append(_check('udp','PC UDP 监听 9000', 'pass' if listen else 'fail',
                         f'监听={listen}；累计实收={packets} 包。监听成功不等于本次 UDP 发送验收通过。' if listen
                         else f'UDP 接收端未监听：{str(udp.get("error") or "请检查端口占用")[:130]}'))

    camera: dict[str,Any] = {}
    try:
        first = await _json_get(client,ip,8000,'/health')
        await asyncio.sleep(0.7)
        second = await _json_get(client,ip,8000,'/health')
        first_count, last_count = first.get('frames'), second.get('frames')
        updated = (isinstance(first_count,int) and isinstance(last_count,int) and
                   last_count > first_count)
        cam_ok = (second.get('ok') is True and second.get('camera') == 'imx219' and
                  updated and isinstance(second.get('age_seconds'), (int,float)) and
                  0 <= second['age_seconds'] < 3)
        camera = {k: second.get(k) for k in ('camera','sensor_resolution','display_resolution','frames','age_seconds','ok')}
        camera['frames_delta'] = last_count-first_count if isinstance(first_count,int) and isinstance(last_count,int) else None
        checks.append(_check('camera','IMX219 视频流', 'pass' if cam_ok else 'fail',
                             f'健康={second.get("ok")}；帧增长={camera["frames_delta"]}；帧年龄={second.get("age_seconds")} s。' +
                             ('自动检查仅证明视频帧持续更新，画质需人工观看。' if cam_ok else '请检查 hg-imx219.service 和 /health。')))
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        checks.append(_check('camera','IMX219 视频流','fail',
                             '无法读取 RDK 8000/health：'+str(exc)[:150]))

    face: dict[str,Any] = {}
    try:
        face = await _json_get(client,ip,8766,'/status')
        enabled = face.get('enabled') is True
        face_ok = (face.get('ok') is True and face.get('filter') is True and
                   (not enabled or (face.get('resize') is True and face.get('detector') is True)))
        checks.append(_check('face','人脸检测控制 / 过滤服务','pass' if face_ok else 'fail',
                             f'控制端可达；当前检测={"开启" if enabled else "关闭"}；过滤服务={face.get("filter")}。'
                             + ('检测框是否出现，需要打开视频人工验收。' if face_ok else '检查 hg-face-* 服务。')))
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        checks.append(_check('face','人脸检测控制 / 过滤服务','fail',
                             '无法读取 RDK 8766/status：'+str(exc)[:150]))

    wheel = telemetry.get('wheel_feedback')
    if not isinstance(wheel,dict):
        wheel = {}
    wheel_state = str(wheel.get('status') or 'not_connected')
    received = wheel.get('command_rx_count',0)
    cmd = wheel.get('command_pwm')
    if online and wheel.get('source') == 'can_passive_no_firmware' and wheel_state == 'command_only' and isinstance(cmd,list) and len(cmd)==4 and all(isinstance(x,(int,float)) for x in cmd):
        wheel_check = _check('wheel','四轮 CAN 0x200 控制反馈','pass',
                             f'已读取 {received} 帧；四轮 PWM 控制值可见，不是编码器实际 RPM。')
    elif online:
        wheel_check = _check('wheel','四轮 CAN 0x200 控制反馈','pending',
                             f'当前状态 {wheel_state}，控制帧累计 {received}；未接底盘或车辆静止时无需判故障。')
    else:
        wheel_check = _check('wheel','四轮 CAN 0x200 控制反馈','pending','RDK 离线，暂无法确认 CAN。')
    checks.append(wheel_check)

    measured = wheel.get('rpm') if wheel.get('valid') is True else None
    rpm_ready = isinstance(measured,list) and len(measured)==4 and all(isinstance(x,(int,float)) for x in measured)
    checks.append(_check('encoder','编码器真实 RPM','pass' if rpm_ready else 'pending',
                         '实测编码器转速可用。' if rpm_ready else '当前尚无经验证的编码器实测 RPM；CAN 0x200/PWM 不属于实际 RPM。'))
    fk = wheel.get('fk') if rpm_ready else None
    if not isinstance(fk,dict):
        fk = None
    estimate = wheel.get('command_fk_estimate')
    if not isinstance(estimate,dict):
        estimate = None
    checks.append(_check('fk','机体速度 FK','pass' if fk else 'pending',
                         '已获得真实编码器 FK。' if fk else (
                             '只提供基于控制指令的标定估算；并非真实机体速度。' if estimate else
                             '暂无实测速度；需要轮径、轮距和编码器反馈或明确的 PWM 标定数据。')))

    sensor = telemetry.get('sensor_frame') or {}
    values = sensor.get('values') if isinstance(sensor,dict) else {}
    if not isinstance(values,dict): values = {}
    valid = [name for name in ('left_distance','right_distance','rear_distance')
             if isinstance(values.get(name),dict) and values[name].get('valid') is True]
    checks.append(_check('tof','ToF 三路状态','pass' if len(valid)==3 else 'pending',
                         f'当前有效 {len(valid)}/3；未接 F407/传感器时属于待验收。'))

    statuses = {c['key']:c['state'] for c in checks}
    return {
      'revision':'RBIDEPRO_ACCEPTANCE_V1',
      'checked_at':datetime.now(timezone.utc).isoformat(),
      'rdk_ip':ip,
      'robot_id':robot_id,
      'checks':checks,
      'summary':{'pass':list(statuses.values()).count('pass'),
                 'fail':list(statuses.values()).count('fail'),
                 'pending':list(statuses.values()).count('pending')},
      'video_url':f'http://{ip}:8000/',
      'face': {k:face.get(k) for k in ('ok','enabled','resize','detector','filter')},
      'camera':camera,
      'wheel':{
          'status':wheel_state, 'source':wheel.get('source'),
          'command_pwm':wheel.get('command_pwm'),
          'command_rx_count':received,
          'rpm':measured if rpm_ready else None,
          'command_rpm_estimate':wheel.get('command_rpm_estimate'),
          'command_fk_estimate':estimate,
          'real_fk':fk,
      },
      'note':'本检查仅读取状态，不运动、不改变人脸开关、不发送 UDP；人脸框、画质、LED、实机轮速需要人工/接底盘验收。'
    }


@router.get('/api/diagnostics/acceptance')
async def acceptance(request: Request, rdk_ip: str = '192.168.127.10', robot_id: str = 'robot_01'):
    if robot_id not in ('robot_01','robot_02','robot_03','robot_04'):
        raise HTTPException(status_code=422, detail='Invalid robot_id')
    ip = _target_ip(rdk_ip)
    async with httpx.AsyncClient(timeout=httpx.Timeout(3.5, connect=2.0), trust_env=False) as client:
        return await collect_report(request, ip, client, robot_id)
