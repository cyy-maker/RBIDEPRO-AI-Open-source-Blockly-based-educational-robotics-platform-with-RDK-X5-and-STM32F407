import { useEffect, useRef, useState } from 'react';
import type { TelemetryFeed } from './SimulatorPanel';
import type { Telemetry } from '../types/ui';
import { api } from '../services/api';

export default function Simulation3D({ feed, onRun, onMessage, onResetComplete, busy }: {
  feed: TelemetryFeed; onRun: () => void; onMessage: (message: string) => void; onResetComplete: () => void; busy: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const resetView = useRef<null | (() => { position: number[]; target: number[] })>(null);
  const [viewResetCount, setViewResetCount] = useState(0);
  const resetScene = useRef<() => void>(() => {});
  const [resetting, setResetting] = useState(false);
  const [sceneRevision, setSceneRevision] = useState(0);
  const [error, setError] = useState('');
  useEffect(() => {
    let disposed = false, cleanup: (() => void) | undefined;
    import('../simulator/scene').then(({ createRobotScene }) => {
      if (disposed || !host.current) return;
      try {
        const scene = createRobotScene(host.current, feed);
        resetView.current = scene.reset;
        resetScene.current = scene.resetSimulation; cleanup = scene.dispose;
      } catch (e) { setError(`WebGL 不可用：${e instanceof Error ? e.message : String(e)}`); }
    }).catch(e => setError(String(e)));
    return () => { disposed = true; resetView.current = null; resetScene.current = () => {}; cleanup?.(); };
  }, [feed, sceneRevision]);
  const resetCamera = () => {
    try {
      if (!resetView.current) throw new Error('3D 场景尚未就绪；请查看三维画面中是否有 WebGL 错误。');
      const camera = resetView.current();
      const initial = [3, -4, 3.6];
      if (camera.position.some((v, i) => Math.abs(v - initial[i]) > 0.01)) {
        throw new Error('相机未恢复初始坐标，请保留当前日志。');
      }
      setViewResetCount(count => count + 1);
      setError('');
      onMessage(`3D 视角已重置：相机 (${camera.position.map(x => x.toFixed(2)).join(', ')})`);
    } catch (e) {
      const detail = e instanceof Error ? e.message : String(e);
      setError('重置视角失败：' + detail);
      onMessage('重置视角失败：' + detail);
    }
  };
  const act = async (action: 'pause' | 'reset') => {
    try {
      if (action === 'reset') {
        setResetting(true);
        try {
          const state = await api.reset('robot_sim_01') as Telemetry;
          if (state.robot_id !== 'robot_sim_01' || state.source !== 'simulation' ||
              state.program_state !== 'stopped' || state.x !== 0 || state.y !== 0 ||
              state.yaw !== 0 || state.run_id !== null ||
              !Number.isInteger(state.reset_epoch) || !state.sim_instance) {
            throw new Error('SIM 复位未得到完整归零确认；请确认 V10.4 EXE 和后端版本。');
          }
          // The HTTP reset response wins over any late pre-reset WS telemetry.
          if (!feed.adoptResetSnapshot) throw new Error('SIM 遥测缓存尚未支持 V10.3 复位。');
          feed.adoptResetSnapshot(state);
          // Clear old pose/animation immediately, then destroy + recreate WebGL.
          resetScene.current();
          setSceneRevision(n => n + 1);
          onResetComplete();
          onMessage(`SIM 完全复位（V10.4，第 ${state.reset_epoch} 次）：位置、车轮、关节、LED、轨迹、视角已归零。`);
        } finally { setResetting(false); }
      } else await api.pause(feed.getSnapshot()?.program_state !== 'paused');
    } catch (e) { onMessage(String(e)); }
  };
  return <section className="scene-panel panel">
    <div className="section-heading"><h2>三维仿真 <span className="sim-tag">SIM</span></h2>
      <div className="run-actions">
        <button onClick={onRun} disabled={busy}>开始</button><button onClick={() => void act('pause')}>暂停 / 继续</button>
        <button data-testid="sim-reset" onClick={() => void act('reset')} disabled={resetting}>{resetting ? '复位中…' : '复位'}</button><button data-testid="sim-camera-reset" onClick={resetCamera}>重置视角</button>
      </div>
    </div>
    <div className="scene-host" data-scene-revision={sceneRevision} ref={host}>{error && <p role="alert">{error}</p>}</div>
    <div className="scene-caption">米 / 度 · +X 前 · +Y 左 · 拖动旋转 / 滚轮缩放 · 镜头复位次数：<span data-testid="camera-reset-count">{viewResetCount}</span> · 三关节仅为仿真模型</div>
  </section>;
}
