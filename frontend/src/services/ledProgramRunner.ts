/**
 * RBIDE_LED_BLOCKLY_BRIDGE_V7
 * Route LED-only Blockly programs through the same acknowledged RDK event path
 * used by the field-tested DirectLedPanel. Never changes normal non-LED runs.
 */
type AgentEvent = {
  type?: string;
  robot_id?: string;
  data?: { run_id?: string; message?: string; code?: string };
};

type LedInstruction = {
  op?: string;
  seconds?: number;
};

type LedIr = {
  robot_id?: string;
  program?: LedInstruction[];
};

type RunReply = {
  accepted?: boolean;
  run_id?: string;
};

const LED_OPS = new Set(['led_set', 'led_breathe', 'led_breathe_stop']);
const LED_SAFE_OPS = new Set([...LED_OPS, 'wait', 'stop']); // RBIDE_STOP_BLOCK_V8
let ledProgramInFlight = false;

export function isLedOnlyBlocklyProgram(ir: unknown): ir is LedIr {
  if (ir === null || typeof ir !== 'object') return false;
  const program = (ir as LedIr).program;
  return Array.isArray(program) && program.length > 0 &&
    program.some(node => LED_OPS.has(node.op ?? '')) &&
    program.every(node => node && LED_SAFE_OPS.has(node.op ?? ''));
}

function completionTimeout(ir: LedIr): number {
  const waits = (ir.program ?? []).reduce((sum, node) =>
    sum + (node.op === 'wait' && Number.isFinite(node.seconds) ? Math.max(0, Number(node.seconds)) : 0), 0);
  return Math.min(300000, Math.max(15000, waits * 1000 + 15000));
}

/** App.tsx continues calling api.run(ir); only LED-only programs enter this path. */
export async function runLedProgramReliable<T extends RunReply>(ir: unknown, submit: () => Promise<T>): Promise<T> {
  if (!isLedOnlyBlocklyProgram(ir)) return submit();
  if (ledProgramInFlight) throw new Error('前一组 LED 积木尚未执行完成，请稍后再运行。');
  ledProgramInFlight = true;
  let socket: WebSocket | undefined;
  let wake = () => {};
  const events: AgentEvent[] = [];
  try {
    const robot = await fetch(`/api/robots/${encodeURIComponent(ir.robot_id ?? 'robot_01')}`);
    if (!robot.ok) throw new Error(`无法读取 RDK 状态：HTTP ${robot.status}`);
    const state = await robot.json() as { device_type?: string; program_state?: string };
    if (state.device_type !== 'rdk_x5' || state.program_state === 'offline') {
      throw new Error('当前没有连接真实 RDK X5，LED 积木不会发送到本地仿真。');
    }

    socket = await new Promise<WebSocket>((resolve, reject) => {
      const scheme = location.protocol === 'https:' ? 'wss:' : 'ws:';
      const ws = new WebSocket(`${scheme}//${location.host}/ws/robots/${encodeURIComponent(ir.robot_id ?? 'robot_01')}`);
      const timer = window.setTimeout(() => { ws.close(); reject(new Error('LED 事件连接超时')); }, 7000);
      ws.addEventListener('message', message => {
        try { events.push(JSON.parse(String(message.data)) as AgentEvent); wake(); }
        catch { /* Ignore non-JSON or unrelated telemetry */ }
      });
      ws.addEventListener('open', () => { window.clearTimeout(timer); resolve(ws); }, { once: true });
      ws.addEventListener('error', () => { window.clearTimeout(timer); reject(new Error('LED 事件流连接失败')); }, { once: true });
    });

    const reply = await submit();
    if (!reply.accepted || typeof reply.run_id !== 'string') {
      throw new Error('后端没有接受 LED 积木程序。');
    }
    const runId = reply.run_id;
    await new Promise<void>((resolve, reject) => {
      let done = false;
      const timer = window.setTimeout(() => {
        done = true;
        wake = () => {};
        reject(new Error(`RDK 超过 ${Math.round(completionTimeout(ir) / 1000)} 秒未确认 LED 程序完成`));
      }, completionTimeout(ir));
      wake = () => {
        if (done) return;
        const event = events.find(item =>
          item.data?.run_id === runId && ['program_finished', 'program_stopped', 'error'].includes(item.type ?? ''));
        if (!event) return;
        done = true;
        window.clearTimeout(timer);
        if (event.type === 'program_finished') resolve();
        else reject(new Error(`RDK ${event.type}: ${event.data?.message ?? event.data?.code ?? '执行失败'}`));
      };
      wake(); // Handle a completion event arriving before the HTTP reply.
    });
    return reply;
  } finally {
    wake = () => {};
    socket?.close();
    ledProgramInFlight = false;
  }
}
