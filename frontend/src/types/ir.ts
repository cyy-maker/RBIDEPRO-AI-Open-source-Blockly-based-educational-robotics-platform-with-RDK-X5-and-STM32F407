export type Severity = 'info' | 'warning' | 'error' | 'critical';

export interface ValidationIssue {
  severity: Severity;
  block_id: string | null;
  code: string;
  message: string;
}

export interface ValidationResult {
  valid: boolean;
  issues: ValidationIssue[];
}

export type SensorName =
  | 'front_distance' | 'left_distance' | 'right_distance' | 'rear_distance'
  | 'left_force' | 'right_force' | 'rear_force' | 'x' | 'y' | 'yaw'
  | 'lidar_distance' | 'depth_distance' | 'contact_force';

type BlockRef = { block_id: string };

export type Expression = BlockRef & (
  | { kind: 'number'; value: number }
  | { kind: 'boolean'; value: boolean }
  | { kind: 'text'; value: string }
  | { kind: 'variable'; name: string }
  | { kind: 'sensor'; name: SensorName }
  | { kind: 'arithmetic'; operator: 'ADD' | 'MINUS' | 'MULTIPLY' | 'DIVIDE' | 'POWER'; left: Expression; right: Expression }
  | { kind: 'compare'; operator: 'EQ' | 'NEQ' | 'LT' | 'LTE' | 'GT' | 'GTE'; left: Expression; right: Expression }
  | { kind: 'logic'; operator: 'AND' | 'OR'; left: Expression; right: Expression }
  | { kind: 'not'; operand: Expression }
  | { kind: 'text_join'; items: Expression[] }
);

export type Instruction = BlockRef & (
  | { op: 'set_variable'; name: string; value: Expression }
  | { op: 'change_variable'; name: string; delta: Expression }
  | { op: 'print'; value: Expression }
  | { op: 'screen_write'; value: Expression }
  | { op: 'screen_clear' }
  | { op: 'led_set'; led: 1 | 2 | 3; brightness: number }
  | { op: 'led_breathe'; led: 1 | 2 | 3; period_s: number }
  | { op: 'led_breathe_stop'; led: 1 | 2 | 3 }
  | { op: 'udp_send'; target_ip: string; port: number; message: Expression }
  | { op: 'udp_receive'; source_ip: string; port: number; timeout_s: number; variable: string }
  | { op: 'set_speed'; value: number }
  | { op: 'move'; direction: 'forward' | 'backward' | 'left' | 'right'; distance_m: number }
  | { op: 'rotate'; angle_deg: number }
  | { op: 'move_direction'; angle_deg: number; distance_m: number }
  | { op: 'set_velocity'; axis: 'x' | 'y' | 'rotation'; value: number }
  | { op: 'stop' }
  | { op: 'wait'; seconds: number }
  | { op: 'goto'; x: number; y: number }
  | { op: 'avoidance'; enabled: boolean }
  | { op: 'replan' }
  | { op: 'home' }
  | { op: 'servo'; joint: 1 | 2 | 3; angle_deg: number }
  | { op: 'servo_reset' }
  | { op: 'repeat'; count: number | Expression; body: Instruction[] }
  | { op: 'until'; condition: Expression; body: Instruction[] }
  | { op: 'if'; condition: Expression; then_body: Instruction[]; else_body: Instruction[] }
);

export interface RobotIR {
  version: 1;
  robot_id: string;
  start_block_id: string | null;
  program: Instruction[];
}
