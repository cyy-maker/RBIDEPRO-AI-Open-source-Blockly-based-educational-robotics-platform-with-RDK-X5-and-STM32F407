import type * as Blockly from 'blockly/core';
import type { Expression, Instruction, RobotIR } from '../../types/ir';
import { CompileError, expression, numericField, requiredInput, variableName } from './nativeExpressions';

export { CompileError };

function stack(first: Blockly.Block | null, depth = 0): Instruction[] {
  if (depth > 24) throw new CompileError('程序嵌套太深，请减少循环或条件层级。', first?.id ?? null, 'COMPLEXITY');
  const result: Instruction[] = [];
  let current = first;
  while (current) {
    if (current.isEnabled()) result.push(instruction(current, depth));
    current = current.getNextBlock();
  }
  return result;
}

function instruction(block: Blockly.Block, depth: number): Instruction {
  const ref = { block_id: block.id };
  const number = (name: string) => numericField(block, name);
  const led = () => Number(block.getFieldValue('LED')) as 1 | 2 | 3;
  const body = (name: string) => stack(block.getInputTargetBlock(name), depth + 1);
  switch (block.type) {
    case 'text_print': return { ...ref, op: 'print', value: expression(requiredInput(block, 'TEXT')) };
    case 'hg_speed': return { ...ref, op: 'set_speed', value: number('SPEED') / 100 };
    case 'hg_forward': return { ...ref, op: 'move', direction: 'forward', distance_m: number('DISTANCE') / 100 };
    case 'hg_backward': return { ...ref, op: 'move', direction: 'backward', distance_m: number('DISTANCE') / 100 };
    case 'hg_left': return { ...ref, op: 'move', direction: 'left', distance_m: number('DISTANCE') / 100 };
    case 'hg_right': return { ...ref, op: 'move', direction: 'right', distance_m: number('DISTANCE') / 100 };
    case 'hg_turn_left': return { ...ref, op: 'rotate', angle_deg: number('ANGLE') };
    case 'hg_turn_right': return { ...ref, op: 'rotate', angle_deg: -number('ANGLE') };
    case 'hg_move_direction': return { ...ref, op: 'move_direction', angle_deg: number('ANGLE'), distance_m: number('DISTANCE') / 100 };
    case 'hg_velocity_x': return { ...ref, op: 'set_velocity', axis: 'x', value: number('VALUE') };
    case 'hg_velocity_y': return { ...ref, op: 'set_velocity', axis: 'y', value: number('VALUE') };
    case 'hg_velocity_rotation': return { ...ref, op: 'set_velocity', axis: 'rotation', value: number('VALUE') };
    case 'hg_stop': return { ...ref, op: 'stop' };
    case 'hg_wait': return { ...ref, op: 'wait', seconds: number('SECONDS') };
    case 'hg_move_to': return { ...ref, op: 'goto', x: number('X'), y: number('Y') };
    case 'hg_avoidance_on': return { ...ref, op: 'avoidance', enabled: true };
    case 'hg_avoidance_off': return { ...ref, op: 'avoidance', enabled: false };
    case 'hg_replan': return { ...ref, op: 'replan' };
    case 'hg_home': return { ...ref, op: 'home' };
    case 'hg_joint_1': return { ...ref, op: 'servo', joint: 1, angle_deg: number('ANGLE') };
    case 'hg_joint_2': return { ...ref, op: 'servo', joint: 2, angle_deg: number('ANGLE') };
    case 'hg_joint_3': return { ...ref, op: 'servo', joint: 3, angle_deg: number('ANGLE') };
    case 'hg_arm_reset': return { ...ref, op: 'servo_reset' };
    case 'hg_print': return { ...ref, op: 'print', value: expression(requiredInput(block, 'VALUE')) };
    case 'hg_screen_write': return { ...ref, op: 'screen_write', value: expression(requiredInput(block, 'VALUE')) };
    case 'hg_screen_clear': return { ...ref, op: 'screen_clear' };
    case 'hg_led_on': return { ...ref, op: 'led_set', led: led(), brightness: 100 };
    case 'hg_led_off': return { ...ref, op: 'led_set', led: led(), brightness: 0 };
    case 'hg_led_brightness': return { ...ref, op: 'led_set', led: led(), brightness: number('BRIGHTNESS') };
    case 'hg_led_breathe': return { ...ref, op: 'led_breathe', led: led(), period_s: number('PERIOD') };
    case 'hg_led_breathe_stop': return { ...ref, op: 'led_breathe_stop', led: led() };
    case 'hg_udp_send':
      return {
        ...ref,
        op: 'udp_send',
        target_ip: String(block.getFieldValue('IP') ?? '').trim(),
        port: number('PORT'),
        message: expression(requiredInput(block, 'MESSAGE'))
      };

    case 'hg_udp_receive':
      return {
        ...ref,
        op: 'udp_receive',
        source_ip: String(block.getFieldValue('IP') ?? '').trim(),
        port: number('PORT'),
        timeout_s: number('TIMEOUT'),
        variable: variableName(block)
      };

    case 'variables_set': return { ...ref, op: 'set_variable', name: variableName(block), value: expression(requiredInput(block, 'VALUE')) };
    case 'math_change': return { ...ref, op: 'change_variable', name: variableName(block), delta: expression(requiredInput(block, 'DELTA')) };
    case 'controls_repeat': return { ...ref, op: 'repeat', count: number('TIMES'), body: body('DO') };
    case 'controls_repeat_ext': {
      const count = requiredInput(block, 'TIMES');
      const value: number | Expression = count.type === 'math_number' ? numericField(count, 'NUM') : expression(count);
      return { ...ref, op: 'repeat', count: value, body: body('DO') };
    }
    case 'controls_whileUntil': {
      let condition = expression(requiredInput(block, 'BOOL'));
      const mode: unknown = block.getFieldValue('MODE');
      if (mode === 'WHILE') condition = { ...ref, kind: 'not', operand: condition };
      else if (mode !== 'UNTIL') throw new CompileError('不支持的循环模式。', block.id);
      return { ...ref, op: 'until', condition, body: body('DO') };
    }
    case 'controls_if': {
      const branches: { condition: Expression; then_body: Instruction[] }[] = [];
      for (let i = 0; block.getInput(`IF${i}`); i++) {
        branches.push({ condition: expression(requiredInput(block, `IF${i}`)), then_body: body(`DO${i}`) });
      }
      let otherwise = body('ELSE');
      for (let i = branches.length - 1; i >= 0; i--) {
        otherwise = [{ ...ref, op: 'if', ...branches[i], else_body: otherwise }];
      }
      if (!otherwise.length) throw new CompileError('条件积木缺少条件。', block.id);
      return otherwise[0];
    }
    default: throw new CompileError(`不支持的执行积木：${block.type}`, block.id, 'UNSUPPORTED_OP');
  }
}

/** Traverse only known block shapes. Never compile or execute student source code. */
// 积木工作区转换为 RobotIR；新增积木时同步维护校验器和执行器。
// Convert the workspace to RobotIR; update validation and execution when adding blocks.
export function workspaceToIR(workspace: Blockly.Workspace, robotId: string): RobotIR {
  const all = workspace.getAllBlocks(false);
  if (all.length > 500) throw new CompileError('积木数量超过 500，请拆分程序。', null, 'COMPLEXITY');
  const starts = all.filter(block => block.type === 'hg_start' && block.isEnabled());
  if (starts.length > 1) throw new CompileError('每个程序只能有一个“当程序开始”。', starts[1].id, 'MULTIPLE_STARTS');
  const start = starts[0];
  const top = workspace.getTopBlocks(true).filter(block => block.isEnabled());
  if (!start) return { version: 1, robot_id: robotId, start_block_id: null, program: [] };
  const orphan = top.find(block => block.id !== start.id);
  if (orphan) throw new CompileError('存在未连接到“当程序开始”的积木，请连接或删除它。', orphan.id, 'ORPHAN_BLOCK');
  return { version: 1, robot_id: robotId, start_block_id: start.id, program: stack(start.getNextBlock()) };
}
