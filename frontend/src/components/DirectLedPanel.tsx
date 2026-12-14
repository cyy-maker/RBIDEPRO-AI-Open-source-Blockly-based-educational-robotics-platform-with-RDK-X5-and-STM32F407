import { useRef, useState } from 'react';

/** RBIDE_LED_UI_SERIAL_V6: wait for Agent completion, not just HTTP 200. */
type LedAction = 'on' | 'off' | 'breathe';
type LedEvent = { type?: string; data?: { run_id?: string; message?: string; code?: string }; robot_id?: string };

function connectAndListen(robotId: string, events: LedEvent[], signal: () => void): Promise<WebSocket> {
  return new Promise((resolve, reject) => {
    const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const socket = new WebSocket(`${scheme}//${location.host}/ws/robots/${robotId}`);
    const timer = window.setTimeout(() => { socket.close(); reject(new Error('连接 RDK 事件流超时')); }, 6000);
    socket.addEventListener('message', (event) => {
      try { events.push(JSON.parse(String(event.data)) as LedEvent); signal(); } catch { /* ignore telemetry format errors */ }
    });
    socket.addEventListener('open', () => { window.clearTimeout(timer); resolve(socket); }, { once: true });
    socket.addEventListener('error', () => { window.clearTimeout(timer); reject(new Error('无法连接 RDK 事件流')); }, { once: true });
  });
}

export default function DirectLedPanel({ enabled = false, robotId }: { enabled?: boolean; robotId: string }) {
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [status, setStatus] = useState('就绪。LED1/2/3 使用 RDK Agent 控制。');

  async function send(led: number, action: LedAction) {
    if (!enabled) return;
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setStatus(`LED${led} ${action === 'on' ? '亮' : action === 'off' ? '灭' : '呼吸'}：正在等待 RDK 确认…`);
    let socket: WebSocket | undefined;
    let wake = () => {};
    const events: LedEvent[] = [];
    try {
      socket = await connectAndListen(robotId, events, () => wake());
      const block = action === 'breathe'
        ? { op: 'led_breathe', led, period_s: 2.5, block_id: `direct_led_${led}_breathe` }
        : { op: 'led_set', led, brightness: action === 'on' ? 100 : 0, block_id: `direct_led_${led}_${action}` };
      const body = { version: 1, robot_id: robotId, start_block_id: block.block_id, program: [block] };
      const response = await fetch('/api/program/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target: 'RDK', robot_id: robotId, program: body }),
      });
      const data = await response.json();
      if (!response.ok || !data.accepted || typeof data.run_id !== 'string') {
        throw new Error(`程序被拒绝：HTTP ${response.status} ${JSON.stringify(data).slice(0, 320)}`);
      }
      const runId: string = data.run_id;
      await new Promise<void>((resolve, reject) => {
        const timeout = window.setTimeout(() => { wake = () => {}; reject(new Error('RDK 12 秒内没有返回程序完成事件')); }, 12000);
        let ended = false;
        wake = () => {
          if (ended) return;
          const event = events.find(item =>
            item.data?.run_id === runId && ['program_finished', 'program_stopped', 'error'].includes(item.type ?? '')
          );
          if (!event) return;
          ended = true;
          window.clearTimeout(timeout);
          if (event.type === 'program_finished') resolve();
          else reject(new Error(`RDK ${event.type}: ${event.data?.message ?? event.data?.code ?? '程序未完成'}`));
        };
        wake(); // Process any event arriving before the POST reply.
      });
      setStatus(`LED${led} ${action === 'on' ? '亮' : action === 'off' ? '灭' : '呼吸'}：RDK 已确认指令执行完成。`);
    } catch (err) {
      setStatus(`LED${led} 操作失败：${err instanceof Error ? err.message : String(err)}`);
    } finally {
      wake = () => {};
      socket?.close();
      busyRef.current = false;
      setBusy(false);
    }
  }

  const buttonStyle = { padding: '7px 13px', marginRight: 7, marginBottom: 6, cursor: 'pointer' as const };
  return (
    <section aria-label="RDK 三路 LED 控制" style={{ border: '1px solid #999', padding: 12, borderRadius: 8, marginBottom: 12 }}>
      <h3 style={{ marginTop: 0 }}>RDK 三路 LED 控制（修复版）</h3>
      <p style={{ margin: '6px 0 12px' }}>每次操作等待 RDK 真正执行完毕，避免连续点击丢指令。呼吸会持续运行，按“灭”会停止呼吸并彻底关闭 PWM。</p>
      {([1, 2, 3] as const).map((led) => (
        <div key={led} style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: 7 }}>
          <strong style={{ width: 48 }}>LED{led}</strong>
          <button type="button" style={buttonStyle} disabled={busy || !enabled} onClick={() => void send(led, 'on')}>亮</button>
          <button type="button" style={buttonStyle} disabled={busy || !enabled} onClick={() => void send(led, 'off')}>灭</button>
          <button type="button" style={buttonStyle} disabled={busy || !enabled} onClick={() => void send(led, 'breathe')}>呼吸</button>
        </div>
      ))}
      <div role="status" aria-live="polite">{enabled ? status : '请选择实机模式且确认 RDK 在线后使用；SIM 请使用 Blockly LED 积木。'}</div>
    </section>
  );
}
