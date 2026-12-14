import type { RobotIR, Severity } from './ir';

export interface Point { x: number; y: number }
export type ExecutionTarget = 'SIM' | 'RDK';
export interface SensorSample {
  value: number | null; source: 'simulation' | 'hardware'; valid: boolean; stale: boolean; updated_at: string | null;
}
export interface SensorFrame {
  source: 'simulation' | 'hardware'; updated_at: string; values: Record<string, SensorSample>;
}
export interface WheelFeedback {
  source: 'can_passive_no_firmware';
  status: 'not_connected' | 'no_can' | 'no_frames' | 'stale' | 'command_only' |
          'encoder_unscaled' | 'encoder_rpm' | 'encoder_fk' | 'offline';
  valid: boolean;
  counts_20ms: (number | null)[];
  rpm: (number | null)[];
  fk: { vx_mps: number; vy_mps: number; wz_radps: number; speed_mps: number } | null;
  rx_count: number;
  updated_at: string | null;
  age_seconds: number | null;
  command_pwm: (number | null)[];
  command_rx_count: number;
  command_age_seconds: number | null;
  command_rpm_estimate: (number | null)[];
  command_fk_estimate: { vx_mps: number; vy_mps: number; wz_radps: number; speed_mps: number } | null;
  encoder_protocol_verified: boolean;
  error?: string | null;
}

export interface Telemetry extends Point {
  robot_id: string; run_id?: string | null; timestamp: string | number; yaw: number;
  /** Monotonically increases on each SIM reset, independent of run_id. */
  reset_epoch?: number;
  sim_instance?: string;
  vx: number; vy: number; wz: number;
  front_distance: number | null; left_distance: number | null; right_distance: number | null; rear_distance: number | null;
  left_force: number; right_force: number; rear_force: number;
  battery: number | null; program_state: string; current_block_id: string | null;
  target: Point | null; path: Point[]; trail: Point[];
  obstacles: (Point & { width: number; height: number })[];
  joints: number[]; avoidance: boolean;
  device_type?: string | null; agent_version?: string | null; last_seen?: string | null;
  source?: 'simulation' | 'hardware'; sensor_frame?: SensorFrame;
  connection?: { online: boolean; revision: number; updated_at: string };
  stop_pending?: boolean;
  wheel_feedback?: WheelFeedback | null;
  tof_can_rx?: number; tof_can_seq?: number | null; tof_can_age_seconds?: number | null;
  tof_can_diag?: { presence_mask: number; init_status: number[]; fail_stage: number[]; seq: number } | null;
  leds?: Record<string, number>; lidar_scan?: (Point & { distance: number })[]; depth_grid?: number[][];
}
export type RobotTelemetry = Telemetry;
export interface RobotEvent { type: string; robot_id: string; data: Record<string, unknown> }
export interface AnalysisIssue {
  severity: Severity; block_id: string | null; type: string;
  message: string; reason: string; suggestion: string;
}
export interface Analysis {
  status: 'ok' | 'warning' | 'error'; summary: string; issues: AnalysisIssue[]; source?: string; model?: string | null;
}
export interface RuntimeDiagnosis {
  severity: Severity; type: 'collision' | 'stuck' | 'path' | 'program' | 'sensor' | 'other';
  block_id: string | null; message: string; reason: string; suggestion: string;
}
export interface RuntimeAnalysis {
  status: 'normal' | 'warning' | 'error'; summary: string; diagnosis: RuntimeDiagnosis[];
  source: 'deepseek' | 'local'; model: string | null; run_id: string;
}
export interface Project {
  project_id: string; project_name: string; robot_id: string;
  workspace_json: object; robot_ir: RobotIR | null;
  created_at: string; updated_at: string;
}
