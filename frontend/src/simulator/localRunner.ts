// LOCAL FALLBACK SIMULATOR: kept for future offline classroom demos and tests.
// V0.3 defaults to the backend SimulatorRobotAdapter over HTTP + WebSocket.
import type { Expression, Instruction, RobotIR } from '../types/ir';
import type { Telemetry } from '../types/ui';

const TICK_MS = 50;
const ROBOT_RADIUS = 0.16;
const MAP_LIMIT = 4;

type Obstacle = { x: number; y: number; width: number; height: number };
type RuntimeValue = number | boolean | string;

const obstacles: Obstacle[] = [
  { x: 1.2, y: 0.8, width: 0.9, height: 0.7 },
  { x: -1.5, y: -1.3, width: 0.7, height: 1.0 },
  { x: 0.7, y: -2.0, width: 1.0, height: 0.5 },
];

const sleep = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
const clampYaw = (angle: number) => ((angle + 180) % 360 + 360) % 360 - 180;
const point = (x: number, y: number) => ({ x: Number(x.toFixed(4)), y: Number(y.toFixed(4)) });

export class LocalRobotSimulator {
  private listeners = new Set<() => void>();
  private cancelled = false;
  private speed = 0.3;
  private joints = [90, 90, 90];
  private trail = [point(0, 0)];
  private collision = '';
  private variables: Record<string, RuntimeValue> = {};
  private outputs: string[] = [];
  private steps = 0;
  private startedAt = 0;
  maxLoopIterations = 1000;
  getOutputs = () => [...this.outputs];
  private state: Telemetry = {
    robot_id: 'robot_sim_01',
    source: 'simulation',
    timestamp: Date.now(),
    x: 0,
    y: 0,
    yaw: 0,
    vx: 0,
    vy: 0,
    wz: 0,
    front_distance: 0,
    left_distance: 0,
    right_distance: 0,
    rear_distance: 0,
    left_force: 0,
    right_force: 0,
    rear_force: 0,
    battery: 100,
    program_state: 'online',
    current_block_id: null,
    target: null,
    path: [],
    trail: [],
    obstacles,
    joints: this.joints,
    avoidance: false,
  };

  constructor() {
    this.publish();
  }

  getSnapshot = () => this.state;

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => { this.listeners.delete(listener); };
  };

  collisionMessage() {
    return this.collision;
  }

  async run(ir: RobotIR) {
    this.steps = 0;
    this.startedAt = Date.now();
    this.cancelled = false;
    this.collision = '';
    this.speed = 0.3;
    this.trail = [point(this.state.x, this.state.y)];
    this.variables = {};
    this.outputs = [];
    this.setState({ program_state: 'running', current_block_id: ir.start_block_id, path: [], target: null });
    try {
      await this.execute(ir.program);
      if (!this.cancelled && this.state.program_state !== 'error') this.stop('online');
    } catch (error) {
      this.stop('error');
      this.collision = error instanceof Error ? error.message : '模拟器运行出错。';
    }
  }

  stop(programState = 'online') {
    this.cancelled = true;
    this.setState({ vx: 0, vy: 0, wz: 0, program_state: programState, current_block_id: null, target: null });
  }

  reset() {
    this.cancelled = true;
    this.speed = 0.3;
    this.joints = [90, 90, 90];
    this.trail = [point(0, 0)];
    this.collision = '';
    this.variables = {};
    this.outputs = [];
    this.setState({
      x: 0, y: 0, yaw: 0, vx: 0, vy: 0, wz: 0,
      left_force: 0, right_force: 0, rear_force: 0,
      program_state: 'online', current_block_id: null, target: null, path: [], joints: this.joints,
    });
  }

  private async execute(instructions: Instruction[]) {
    for (const instruction of instructions) {
      if (this.cancelled) return;
      if (++this.steps > 10000 || Date.now() - this.startedAt > 120000) throw new Error('模拟程序超过步数/时间保护上限。');
      this.setState({ current_block_id: instruction.block_id });
      await sleep(0);
      switch (instruction.op) {
        case 'set_variable':
          this.variables[instruction.name] = this.evaluate(instruction.value);
          break;
        case 'change_variable':
          this.variables[instruction.name] = this.numberValue(this.variables[instruction.name], instruction.block_id) +
            this.numberValue(this.evaluate(instruction.delta), instruction.delta.block_id);
          break;
        case 'print':
          this.outputs.push(this.displayText(this.evaluate(instruction.value)));
          break;
        case 'set_speed':
          this.speed = instruction.value;
          break;
        case 'move':
          await this.move({ forward: 0, backward: 180, left: 90, right: -90 }[instruction.direction], instruction.distance_m);
          break;
        case 'rotate':
          await this.rotate(instruction.angle_deg);
          break;
        case 'goto':
          await this.goto(instruction.x, instruction.y);
          break;
        case 'wait':
          await this.wait(instruction.seconds);
          break;
        case 'stop':
          this.setState({ vx: 0, vy: 0, wz: 0 });
          break;
        case 'servo':
          this.joints[instruction.joint - 1] = instruction.angle_deg;
          this.setState({ joints: [...this.joints] });
          break;
        case 'servo_reset':
          this.joints = [90, 90, 90];
          this.setState({ joints: [...this.joints] });
          break;
        case 'repeat':
          for (let i = 0; i < this.repeatCount(instruction.count); i++) await this.execute(instruction.body);
          break;
        case 'if':
          await this.execute(this.booleanValue(this.evaluate(instruction.condition), instruction.condition.block_id) ? instruction.then_body : instruction.else_body);
          break;
        case 'until': {
          let count = 0;
          while (!this.cancelled && !this.booleanValue(this.evaluate(instruction.condition), instruction.condition.block_id)) {
            if (++count > this.maxLoopIterations) throw new Error('模拟循环超过迭代保护上限。');
            await this.execute(instruction.body);
            await sleep(0);
          }
          break;
        }
        case 'move_direction':
          await this.move(instruction.angle_deg, instruction.distance_m);
          break;
        case 'set_velocity':
          this.setVelocity(instruction.axis, instruction.value);
          break;
        case 'avoidance':
          this.setState({ avoidance: instruction.enabled });
          break;
        case 'home':
          await this.goto(0, 0);
          break;
        case 'replan':
          break;
      }
    }
  }

  private async move(relativeAngle: number, distance: number) {
    const angle = (this.state.yaw + relativeAngle) * Math.PI / 180;
    await this.goto(this.state.x + Math.cos(angle) * distance, this.state.y + Math.sin(angle) * distance);
  }

  private async goto(x: number, y: number) {
    const start = point(this.state.x, this.state.y);
    const target = point(x, y);
    this.setState({ target, path: [start, target] });
    let remaining = Math.hypot(x - this.state.x, y - this.state.y);
    while (remaining > 0.005 && !this.cancelled) {
      const stepSeconds = TICK_MS / 1000;
      const step = Math.min(this.speed * stepSeconds, remaining);
      const angle = Math.atan2(y - this.state.y, x - this.state.x);
      const nextX = this.state.x + Math.cos(angle) * step;
      const nextY = this.state.y + Math.sin(angle) * step;
      this.moveTo(nextX, nextY, Math.cos(angle) * this.speed, Math.sin(angle) * this.speed);
      remaining = Math.hypot(x - this.state.x, y - this.state.y);
      await sleep(TICK_MS);
    }
    this.setState({ vx: 0, vy: 0, target: null });
  }

  private async rotate(angleDeg: number) {
    const sign = Math.sign(angleDeg) || 1;
    const speed = 90 * this.speed;
    let remaining = Math.abs(angleDeg);
    this.setState({ wz: sign * speed });
    while (remaining > 0.1 && !this.cancelled) {
      const step = Math.min(speed * TICK_MS / 1000, remaining);
      this.setState({ yaw: clampYaw(this.state.yaw + sign * step) });
      remaining -= step;
      await sleep(TICK_MS);
    }
    this.setState({ wz: 0 });
  }

  private async wait(seconds: number) {
    const end = Date.now() + seconds * 1000;
    while (Date.now() < end && !this.cancelled) await sleep(Math.min(TICK_MS, end - Date.now()));
  }

  private setVelocity(axis: 'x' | 'y' | 'rotation', value: number) {
    if (axis === 'x') this.setState({ vx: value });
    if (axis === 'y') this.setState({ vy: value });
    if (axis === 'rotation') this.setState({ wz: value });
  }

  private moveTo(x: number, y: number, vx: number, vy: number) {
    if (!this.free(x, y)) {
      this.setCollisionForce(x - this.state.x, y - this.state.y);
      throw new Error('检测到碰撞，机器人已立即停止。');
    }
    const next = point(x, y);
    const trail = Math.hypot(next.x - this.trail[this.trail.length - 1].x, next.y - this.trail[this.trail.length - 1].y) > 0.03
      ? [...this.trail, next].slice(-300) : this.trail;
    this.trail = trail;
    this.setState({ x: next.x, y: next.y, vx, vy, trail });
  }

  private free(x: number, y: number) {
    if (Math.max(Math.abs(x), Math.abs(y)) > MAP_LIMIT - ROBOT_RADIUS) return false;
    return obstacles.every(obstacle => {
      const nearestX = Math.min(Math.max(x, obstacle.x), obstacle.x + obstacle.width);
      const nearestY = Math.min(Math.max(y, obstacle.y), obstacle.y + obstacle.height);
      return Math.hypot(x - nearestX, y - nearestY) > ROBOT_RADIUS;
    });
  }

  private setCollisionForce(dx: number, dy: number) {
    const front = Math.cos(Math.atan2(dy, dx) - this.state.yaw * Math.PI / 180);
    this.setState({
      left_force: front >= 0 ? 8 : 0,
      right_force: front >= 0 ? 8 : 0,
      rear_force: front < 0 ? 12 : 0,
    });
  }

  private ray(angle: number) {
    for (let d = 0; d <= 8; d += 0.04) {
      if (!this.free(this.state.x + Math.cos(angle) * d, this.state.y + Math.sin(angle) * d)) {
        return Math.max(0, Number((d - ROBOT_RADIUS).toFixed(2)));
      }
    }
    return 8;
  }

  private sensors() {
    const yaw = this.state.yaw * Math.PI / 180;
    return {
      front_distance: this.ray(yaw),
      left_distance: this.ray(yaw + Math.PI / 2),
      right_distance: this.ray(yaw - Math.PI / 2),
      rear_distance: this.ray(yaw + Math.PI),
      left_force: this.state.left_force, right_force: this.state.right_force, rear_force: this.state.rear_force,
      lidar_distance: Math.min(...Array.from({ length: 36 }, (_, i) => this.ray(yaw + i * Math.PI / 18))),
      depth_distance: Math.min(...Array.from({ length: 16 }, (_, i) => this.ray(yaw + (-40 + i * 80 / 15) * Math.PI / 180))),
      contact_force: Math.max(this.state.left_force, this.state.right_force, this.state.rear_force),
    };
  }

  private evaluate(expr: Expression): RuntimeValue {
    switch (expr.kind) {
      case 'number':
      case 'boolean':
      case 'text':
        return expr.value;
      case 'variable': {
        const value = this.variables[expr.name];
        if (value === undefined) throw new Error(`Variable ${expr.name} is not set.`);
        return value;
      }
      case 'sensor':
        return ({ ...this.sensors(), x: this.state.x, y: this.state.y, yaw: this.state.yaw } as Record<string, number>)[expr.name];
      case 'text_join':
        return expr.items.map(item => this.displayText(this.evaluate(item))).join('');
      case 'arithmetic': {
        const left = this.numberValue(this.evaluate(expr.left), expr.left.block_id);
        const right = this.numberValue(this.evaluate(expr.right), expr.right.block_id);
        const result = expr.operator === 'ADD' ? left + right
          : expr.operator === 'MINUS' ? left - right
            : expr.operator === 'MULTIPLY' ? left * right
              : expr.operator === 'DIVIDE' ? left / right
                : left ** right;
        if (expr.operator === 'DIVIDE' && right === 0) throw new Error('Division by zero.');
        if (!Number.isFinite(result)) throw new Error('Arithmetic result must be finite.');
        return result;
      }
      case 'not':
        return !this.booleanValue(this.evaluate(expr.operand), expr.operand.block_id);
      case 'logic':
        return expr.operator === 'AND'
          ? this.booleanValue(this.evaluate(expr.left), expr.left.block_id) && this.booleanValue(this.evaluate(expr.right), expr.right.block_id)
          : this.booleanValue(this.evaluate(expr.left), expr.left.block_id) || this.booleanValue(this.evaluate(expr.right), expr.right.block_id);
      case 'compare': {
        const left = this.evaluate(expr.left);
        const right = this.evaluate(expr.right);
        if (expr.operator === 'EQ') return left === right;
        if (expr.operator === 'NEQ') return left !== right;
        const leftNumber = this.numberValue(left, expr.left.block_id);
        const rightNumber = this.numberValue(right, expr.right.block_id);
        return expr.operator === 'LT' ? leftNumber < rightNumber
          : expr.operator === 'LTE' ? leftNumber <= rightNumber
            : expr.operator === 'GT' ? leftNumber > rightNumber
              : leftNumber >= rightNumber;
      }
    }
  }

  private repeatCount(value: number | Expression) {
    const count = typeof value === 'number' ? value : this.numberValue(this.evaluate(value), value.block_id);
    if (!Number.isInteger(count) || count < 0 || count > 100) throw new Error('Repeat count must be an integer from 0 to 100.');
    return count;
  }

  private numberValue(value: RuntimeValue | undefined, blockId: string) {
    if (typeof value === 'number' && Number.isFinite(value)) return value;
    throw new Error(`Block ${blockId} needs a number.`);
  }

  private booleanValue(value: RuntimeValue, blockId: string) {
    if (typeof value === 'boolean') return value;
    throw new Error(`Block ${blockId} needs a boolean.`);
  }

  private displayText(value: RuntimeValue) {
    if (typeof value === 'boolean') return value ? 'true' : 'false';
    if (typeof value === 'number') return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(8)));
    return value;
  }

  private setState(next: Partial<Telemetry>) {
    this.state = {
      ...this.state,
      ...next,
      timestamp: new Date().toISOString(),
      obstacles,
      trail: this.trail,
      joints: [...this.joints],
      ...this.sensors(),
    };
    const stamp = new Date().toISOString();
    this.state.sensor_frame = { source: 'simulation', updated_at: stamp,
      values: Object.fromEntries(Object.entries(this.sensors()).map(([key, value]) => [key,
        { value, source: 'simulation', updated_at: stamp, valid: true, stale: false }])) };
    this.publish();
  }

  private publish() {
    this.listeners.forEach(listener => listener());
  }
}
