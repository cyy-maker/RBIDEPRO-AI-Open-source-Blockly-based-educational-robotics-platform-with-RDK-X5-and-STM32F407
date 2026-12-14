import type { RobotEvent, Telemetry } from '../types/ui';

export class RobotFeed {
  private value: Telemetry | null = null;
  private listeners = new Set<() => void>();
  private socket: WebSocket | null = null;
  private retry: ReturnType<typeof setTimeout> | undefined;
  private closed = false;
  private seenOutput = new Set<string>();
  private freshness: ReturnType<typeof setInterval> | undefined;
  transportOnline = false;
  getSnapshot = () => this.value;
  /** The SIM reset HTTP response is authoritative. This immediately removes
   * the old pose from React and establishes a fence for late WebSocket frames. */
  adoptResetSnapshot = (incoming: Telemetry) => {
    if (incoming.robot_id !== 'robot_sim_01' || incoming.source !== 'simulation' ||
        !Number.isInteger(incoming.reset_epoch) || incoming.program_state !== 'stopped') {
      throw new Error('SIM 复位响应不是 V10.3 仿真状态：请关闭旧版 EXE，确认新后端已启动。');
    }
    if (!incoming.sim_instance) throw new Error('V10.3 仿真后端缺少实例标识，请关闭旧版 EXE。');
    const currentEpoch = this.value?.reset_epoch ?? 0;
    const sameInstance = this.value?.sim_instance === incoming.sim_instance;
    if (sameInstance && incoming.reset_epoch! < currentEpoch) throw new Error('SIM 复位版本倒退，拒绝旧响应。');
    this.value = normalizeTelemetry(null, incoming);
    this.listeners.forEach(listener => listener());
  };
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };
  connect(id: string, onConnection: (status: string) => void, onEvent: (event: RobotEvent) => void) {
    this.value = null; this.seenOutput.clear(); this.transportOnline = false;
    this.listeners.forEach(listener => listener());
    this.closed = false;
    let disposed = false;
    const notify = () => this.listeners.forEach(listener => listener());
    this.freshness = setInterval(() => {
      if (!this.value) return;
      this.value = normalizeTelemetry(this.value, this.value);
      notify();
    }, 500);
    const open = () => {
      if (disposed || this.closed) return;
      onConnection('connecting');
      const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss:' : 'ws:'}//${location.host}/ws/robots/${id}`);
      this.socket = ws;
      ws.onopen = () => { this.transportOnline = true; onConnection('online'); notify(); };
      ws.onmessage = event => {
        if (disposed) return;
        let message: RobotEvent;
        try { message = JSON.parse(event.data); } catch { return; }
        if (message.type === 'telemetry') {
          const next = normalizeTelemetry(this.value, message.data as unknown as Telemetry);
          if (next === this.value) return; // A stale pre-reset frame has no side effects.
          this.value = next;
          notify();
        }
        if (message.type === 'program_output') {
          const { run_id, seq } = message.data;
          if (!run_id || typeof seq !== 'number') return;
          const key = `${run_id}:${seq}`;
          if (this.seenOutput.has(key)) return;
          this.seenOutput.add(key);
          if (this.seenOutput.size > 20000) this.seenOutput.delete(this.seenOutput.values().next().value!);
        }
        onEvent(message);
      };
      ws.onclose = () => {
        if (disposed) return;
        this.transportOnline = false;
        onConnection('offline');
        if (this.value) { this.value = { ...this.value }; notify(); }
        if (!disposed && !this.closed) this.retry = setTimeout(open, 2000);
      };
      ws.onerror = () => ws.close();
    };
    open();
    return () => {
      this.closed = true;
      disposed = true;
      this.transportOnline = false;
      clearTimeout(this.retry);
      clearInterval(this.freshness);
      this.socket?.close();
    };
  }
}

const time = (stamp: string | number) => typeof stamp === 'number' ? stamp * 1000 : Date.parse(stamp);

/** All telemetry enters here; connection facts never derive from program state. */
export function normalizeTelemetry(previous: Telemetry | null, incoming: Telemetry): Telemetry {
  // A reset is a new simulation epoch. Delayed pre-reset frames must never
  // overwrite the authoritative post-reset state, even on WebSocket reconnect.
  if (previous && previous.robot_id === 'robot_sim_01' && incoming.robot_id === 'robot_sim_01') {
    if (previous.sim_instance && incoming.sim_instance && previous.sim_instance !== incoming.sim_instance) {
      // Backend restarted: epoch resets to 0. Accept newer server incarnation,
      // never late frames from the previous backend process.
      if (time(incoming.timestamp) < time(previous.timestamp)) return previous;
    } else {
      const previousEpoch = previous.reset_epoch ?? 0;
      const incomingEpoch = incoming.reset_epoch ?? 0;
      if (incomingEpoch < previousEpoch) return previous;
      if (incomingEpoch === previousEpoch && time(incoming.timestamp) < time(previous.timestamp)) return previous;
    }
  } else if (previous && time(incoming.timestamp) < time(previous.timestamp)) return previous;
  const frame = incoming.sensor_frame;
  if (!frame) return incoming;
  const values = Object.fromEntries(Object.entries(frame.values).map(([key, sample]) => {
    const age = sample.updated_at ? Date.now() - time(sample.updated_at) : Infinity;
    const stale = sample.updated_at !== null && (sample.stale || age > 2000 || age < -1000);
    const valid = sample.valid && !stale && typeof sample.value === 'number' && Number.isFinite(sample.value);
    return [key, { ...sample, valid, stale, value: valid ? sample.value : null }];
  }));
  return { ...incoming, ...Object.fromEntries(Object.entries(values).map(([k, v]) => [k, v.value])),
    sensor_frame: { ...frame, values } };
}
