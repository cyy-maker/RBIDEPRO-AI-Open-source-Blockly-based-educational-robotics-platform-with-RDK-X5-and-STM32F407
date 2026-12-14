import { useEffect, useRef, useState, useSyncExternalStore } from 'react';
import type { TelemetryFeed } from './SimulatorPanel';
import type { SensorSample } from '../types/ui';
import WheelFkPanel from './WheelFkPanel';

function display(sample: SensorSample | undefined) {
  if (!sample?.valid) return sample?.stale && sample.updated_at ? '-- / 数据过期' : '-- / 未接入';
  return sample.value?.toFixed(2) ?? '-- / 未接入';
}

export default function TelemetryPanel({ feed }: { feed: TelemetryFeed }) {
  const data = useSyncExternalStore(feed.subscribe, feed.getSnapshot);
  const [history, setHistory] = useState<number[]>([]);
  const lastSample = useRef('');
  useEffect(() => {
    const sample = data?.sensor_frame?.values.front_distance;
    if (sample?.valid && sample.updated_at && sample.updated_at !== lastSample.current) {
      lastSample.current = sample.updated_at;
      setHistory(h => [...h, sample.value!].slice(-80));
    }
  }, [data]);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const ctx = canvas.current?.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, 160, 80);
    data?.depth_grid?.forEach((row, y) => row.forEach((v, x) => {
      ctx.fillStyle = `hsl(${Math.min(v / 4, 1) * 180 + 10} 45% 40%)`; ctx.fillRect(x * 10, y * 10, 10, 10);
    }));
  }, [data]);
  const sensors = data?.sensor_frame?.values;
  return <div className="telemetry-monitor">
    <div className="position-grid">
      {(['x', 'y', 'yaw'] as const).map(key => <div key={key}><small>{key.toUpperCase()}</small><b>{data?.[key]?.toFixed(2) ?? '--'} <em>{key === 'yaw' ? '°' : 'm'}</em></b></div>)}
    </div>
    <p className="muted">{data?.source === 'simulation' ? 'SIM · 同一后端模拟状态 · 20 Hz' : 'RDK · 位姿为指令估算，非传感器定位'}</p>
    <details open><summary>ToF / 距离监视</summary>
      <div className="sensor-grid">{Object.entries({ front_distance: '前方', left_distance: '左侧', right_distance: '右侧', rear_distance: '后方' }).map(([key, label]) =>
        <div key={key}><span>{label} · m</span><b>{display(sensors?.[key])}</b></div>)}</div>
      <svg className="sensor-chart" viewBox="0 0 240 65" role="img" aria-label="前方距离历史趋势">
        <path d="M0 16H240 M0 32H240 M0 48H240" stroke="#303d46" fill="none" />
        <polyline points={history.map((v, i) => `${i * 240 / 79},${60 - Math.min(8, v) * 7}`).join(' ')} fill="none" stroke="#67aebb" strokeWidth="1.5" />
      </svg>
    </details>
    {data?.source === 'hardware' && <WheelFkPanel data={data?.wheel_feedback} offline={data?.connection?.online !== true} motion={{vx: data?.vx, vy: data?.vy, wz: data?.wz}} programState={data?.program_state} />}
    <details><summary>LiDAR / 深度 / 接触力</summary>
      <p>LiDAR 最近距离：{display(sensors?.lidar_distance)} m</p>
      <p>近景深度：{display(sensors?.depth_distance)} m</p>
      <p>接触力：{display(sensors?.contact_force)} N</p>
      {data?.source === 'simulation' && <>
        <canvas width="160" height="80" ref={canvas} aria-label="简化模拟深度热力图" />
        <p className="muted">5 Hz 平面射线 / 简化深度投影，非 ROS 深度图。力由碰撞近似；无实机等效承诺。</p>
      </>}
    </details>
    <details><summary>设备诊断与数据来源</summary>
      {data?.source === 'hardware' && <>
        <p>CAN ToF 接收帧：{data.tof_can_rx ?? 'Agent 未安装采集器'}</p>
        <p>最近帧年龄：{typeof data.tof_can_age_seconds === 'number' ? `${data.tof_can_age_seconds.toFixed(1)} s` : '--'}</p>
        <p>ToF 诊断：{data.tof_can_diag ? `I²C 地址存在位图=0x${data.tof_can_diag.presence_mask.toString(16)}；初始化状态=${data.tof_can_diag.init_status.join('/')}；失败阶段=${data.tof_can_diag.fail_stage.join('/')}` : '尚未收到 STM32 诊断报文（0x131）'}</p>
        <p className="muted">当前 STM32 协议为左/右/后，前方未配置实体 ToF；以上是 CAN 报文诊断，不等同于传感器读数有效。</p>
      </>}
      <p>source: {data?.source ?? '--'}</p>
      <p>updated_at: {data?.sensor_frame?.updated_at ?? '--'}</p>
      <p>当前积木：{data?.current_block_id ?? '--'}</p>
      <p>关节：{data?.joints?.join('° / ') || '未接入'}</p>
      <pre>{JSON.stringify(data?.sensor_frame, null, 2)}</pre>
    </details>
  </div>;
}
