import { runLedProgramReliable } from './ledProgramRunner'; // RBIDE_LED_BLOCKLY_BRIDGE_V7
import type { RobotIR, ValidationResult } from '../types/ir';
import type { Analysis, Project, Telemetry, ExecutionTarget } from '../types/ui';

export async function request<T>(path: string, body?: unknown, method?: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      method: method ?? (body === undefined ? 'GET' : 'POST'),
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(path.includes('/ai/') ? 45000 : 10000),
    });
  } catch {
    throw new Error('机器人服务器未连接');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const issues = data.issues ?? data.detail?.issues;
    throw new Error(Array.isArray(issues) ? issues.map((i: {message: string}) => i.message).join('；')
      : typeof data.detail === 'string' ? data.detail : `请求失败（${response.status}），请检查后端服务。`);
  }
  return data as T;
}

export const api = {
  validate: (ir: RobotIR) => request<ValidationResult>('/api/program/validate', ir),
  run: (ir: RobotIR, target: ExecutionTarget) => {
    const submit = () => request<{accepted: boolean; robot_id: string; run_id: string}>('/api/program/run', { target, robot_id: ir.robot_id, program: ir });
    return target === 'RDK' ? runLedProgramReliable(ir, submit) : submit();
  },
  selectTarget: (target: ExecutionTarget) => request('/api/execution/target', { target }),
  pause: (paused: boolean) => request('/api/simulation/pause', { paused }),
  stop: (robot_id: string) => request('/api/program/stop', { robot_id }),
  analyze: (ir: RobotIR) => request<Analysis>('/api/ai/analyze-program', { robot_id: ir.robot_id, program: ir }),
  robots: () => request<Telemetry[]>('/api/robots'),
  // Reset is a POST endpoint. The generic request() defaults to GET for undefined bodies.
  reset: (id: string) => request<Telemetry>(`/api/robots/${id}/reset`, undefined, 'POST'),
  history: (id: string) => request<Record<string, unknown>>(`/api/robots/${id}/history`),
  // 后端 SQLite 接口供后续切换存储使用，学生项目默认保存在本机浏览器。
  saveRemote: (project: Project) => request('/api/projects', project),
  listRemote: () => request<Project[]>('/api/projects'),
};
