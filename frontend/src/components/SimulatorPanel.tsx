import { memo, useEffect, useRef, useSyncExternalStore } from 'react';
import { drawMap } from '../simulator/drawMap';
import type { Telemetry } from '../types/ui';

export interface TelemetryFeed {
  getSnapshot: () => Telemetry | null;
  subscribe: (listener: () => void) => () => void;
  /** Commit POST /reset authoritative snapshot before asynchronous WebSocket delivery. */
  adoptResetSnapshot?: (state: Telemetry) => void;
}

const number = (value: number | null | undefined, digits = 2) => Number.isFinite(value) ? value!.toFixed(digits) : '—';
const stateLabels: Record<string, string> = { online: '已连接', running: '运行中', stopped: '停止', paused: '已暂停', error: '异常', offline: '离线', connecting: '连接中' };

export default memo(function SimulatorPanel({ feed }: { feed: TelemetryFeed }) {
  const data = useSyncExternalStore(feed.subscribe, feed.getSnapshot);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const element = canvas.current!;
    const paint = () => drawMap(element, feed.getSnapshot());
    const resize = new ResizeObserver(paint); resize.observe(element);
    const unsubscribe = feed.subscribe(paint); paint();
    return () => { resize.disconnect(); unsubscribe(); };
  }, [feed]);
  return <section className="simulator-panel panel">
    <div className="section-heading"><h2>二维机器人实验场</h2><span className="muted">仿真 · 10 Hz · 1 格 = 1 米</span></div>
    <div className="simulator-content">
      <div className="map-wrap"><canvas ref={canvas} aria-label="机器人二维地图，显示障碍物、轨迹和目标" />
        <div className="legend"><span className="trail-dot" />历史轨迹 <span className="path-dot" />规划路径 <span className="obstacle-dot" />障碍物</div>
      </div>
      <div className="telemetry">
        <div className="telemetry-title">实时状态 <span>{stateLabels[data?.program_state ?? 'offline'] ?? '待机'}</span></div>
        <div className="position-grid"><div><small>X 坐标</small><b>{number(data?.x)} <em>m</em></b></div><div><small>Y 坐标</small><b>{number(data?.y)} <em>m</em></b></div><div><small>朝向</small><b>{number(data?.yaw, 1)} <em>°</em></b></div></div>
        <p className="speed-line">X 速度 {number(data?.vx)} m/s　Y 速度 {number(data?.vy)} m/s　旋转 {number(data?.wz, 1)} °/s</p>
        <h3>距离传感器 <small>米</small></h3>
        <div className="sensor-grid">{([['前方', data?.front_distance], ['左侧', data?.left_distance], ['右侧', data?.right_distance], ['后方', data?.rear_distance]] as const).map(([label, value]) => <div key={label}><span>{label}</span><b>{number(value)}</b></div>)}</div>
        <h3>受力传感器 <small>模拟值 N</small></h3>
        <div className="sensor-grid force-grid">{([['左侧', data?.left_force], ['右侧', data?.right_force], ['后侧', data?.rear_force]] as const).map(([label, value]) => <div key={label} className={value ? 'force-active' : ''}><span>{label}</span><b>{number(value, 0)}</b></div>)}</div>
        <p className="telemetry-footer">电量 {number(data?.battery, 0)}% · 避障{data?.avoidance ? '已启用' : '未启用'} · 关节 {(data?.joints ?? [90, 90, 90]).join('° / ')}°</p>
        <p className="muted block-label">执行积木：{data?.current_block_id || '—'}</p>
      </div>
    </div>
  </section>;
});
