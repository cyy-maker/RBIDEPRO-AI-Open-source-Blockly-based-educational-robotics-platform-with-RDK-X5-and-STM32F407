import type { Expression, Instruction, RobotIR, ValidationIssue, ValidationResult } from '../types/ir';

// 浏览器即时反馈；每次执行仍必须通过后端的完整权威校验。
export function validateLocal(ir: RobotIR): ValidationResult {
  const issues: ValidationIssue[] = [];
  const add = (block_id: string | null, code: string, message: string) => issues.push({ severity: 'error', block_id, code, message });
  type ValueType = 'number' | 'string' | 'boolean' | 'unknown';
  const variables = new Map<string, ValueType>();
  const validName = (name: string) => name.length > 0 && name.length <= 64 && !/[\x00-\x1f\x7f]/.test(name);
  const expressionType = (node: Expression, depth: number): ValueType => {
    if (depth > 24) {
      add(node.block_id, 'complexity', '表达式嵌套过深，请简化。');
      return 'unknown';
    }
    switch (node.kind) {
      case 'number': return 'number';
      case 'boolean': return 'boolean';
      case 'text': return 'string';
      case 'sensor': return 'number';
      case 'variable':
        if (!validName(node.name)) add(node.block_id, 'invalid_variable_name', '变量名不合法。');
        if (!variables.has(node.name)) {
          add(node.block_id, 'undefined_variable', `变量“${node.name}”还没有设置。`);
          return 'unknown';
        }
        return variables.get(node.name) ?? 'unknown';
      case 'arithmetic': {
        const left = expressionType(node.left, depth + 1);
        const right = expressionType(node.right, depth + 1);
        if (left !== 'unknown' && left !== 'number') add(node.left.block_id, 'invalid_type', '数学运算只能使用数字。');
        if (right !== 'unknown' && right !== 'number') add(node.right.block_id, 'invalid_type', '数学运算只能使用数字。');
        if (node.operator === 'DIVIDE' && node.right.kind === 'number' && node.right.value === 0) add(node.right.block_id, 'division_by_zero', '除数不能为 0。');
        return 'number';
      }
      case 'compare': {
        const left = expressionType(node.left, depth + 1);
        const right = expressionType(node.right, depth + 1);
        if (node.operator !== 'EQ' && node.operator !== 'NEQ') {
          if (left !== 'unknown' && left !== 'number') add(node.left.block_id, 'invalid_type', '大小比较只能使用数字。');
          if (right !== 'unknown' && right !== 'number') add(node.right.block_id, 'invalid_type', '大小比较只能使用数字。');
        } else if (left !== 'unknown' && right !== 'unknown' && left !== right) {
          add(node.block_id, 'invalid_type', '比较两侧类型需要一致。');
        }
        return 'boolean';
      }
      case 'logic': {
        const left = expressionType(node.left, depth + 1);
        const right = expressionType(node.right, depth + 1);
        if (left !== 'unknown' && left !== 'boolean') add(node.left.block_id, 'invalid_type', '逻辑运算只能使用条件。');
        if (right !== 'unknown' && right !== 'boolean') add(node.right.block_id, 'invalid_type', '逻辑运算只能使用条件。');
        return 'boolean';
      }
      case 'not': {
        const operand = expressionType(node.operand, depth + 1);
        if (operand !== 'unknown' && operand !== 'boolean') add(node.operand.block_id, 'invalid_type', '逻辑非需要条件。');
        return 'boolean';
      }
      case 'text_join':
        node.items.forEach(item => expressionType(item, depth + 1));
        return 'string';
    }
  };
  if (!ir.start_block_id) add(null, 'missing_start', '请添加“当程序开始”积木。');
  if (!ir.program.length) add(ir.start_block_id, 'empty_program', '程序为空，请连接运动积木。');
  let total = 0;
  const visit = (nodes: Instruction[], depth: number) => {
    if (depth > 12) { add(null, 'complexity', '程序嵌套过深，请简化。'); return; }
    for (const node of nodes) {
      if (++total > 500) { add(node.block_id, 'complexity', '积木数量过多，请拆分程序。'); return; }
      for (const value of Object.values(node)) {
        if (typeof value === 'number' && !Number.isFinite(value)) add(node.block_id, 'invalid_number', '数值必须为有限数字。');
      }
      const range = (value: number, min: number, max: number, title: string) => {
        if (!Number.isFinite(value) || value < min || value > max) add(node.block_id, 'invalid_parameter', `${title}应在 ${min}～${max} 之间。`);
      };
      switch (node.op) {
        case 'set_variable': {
          if (!validName(node.name)) add(node.block_id, 'invalid_variable_name', '变量名不合法。');
          variables.set(node.name, expressionType(node.value, depth + 1));
          break;
        }
        case 'change_variable': {
          if (!validName(node.name)) add(node.block_id, 'invalid_variable_name', '变量名不合法。');
          if (!variables.has(node.name)) add(node.block_id, 'undefined_variable', `变量“${node.name}”还没有设置。`);
          const delta = expressionType(node.delta, depth + 1);
          if (delta !== 'unknown' && delta !== 'number') add(node.delta.block_id, 'invalid_type', '变量增加值必须是数字。');
          variables.set(node.name, 'number');
          break;
        }
        case 'print':
        case 'screen_write':
          expressionType(node.value, depth + 1);
          break;

        case 'screen_clear':
          break;

        case 'led_set':
          if (![1, 2, 3].includes(node.led)) {
            add(node.block_id, 'invalid_led', 'LED编号必须是1、2或3。');
          }
          range(node.brightness, 0, 100, 'LED亮度');
          break;

        case 'led_breathe':
          if (![1, 2, 3].includes(node.led)) {
            add(node.block_id, 'invalid_led', 'LED编号必须是1、2或3。');
          }
          range(node.period_s, 0.2, 20, 'LED呼吸周期');
          break;

        case 'led_breathe_stop':
          if (![1, 2, 3].includes(node.led)) {
            add(node.block_id, 'invalid_led', 'LED编号必须是1、2或3。');
          }
          break;
        case 'udp_send': {
          const parts = node.target_ip.split('.');
          const validIp =
            parts.length === 4 &&
            parts.every(part =>
              /^[0-9]{1,3}$/.test(part) &&
              Number(part) >= 0 &&
              Number(part) <= 255
            );

          if (!validIp) {
            add(node.block_id, 'invalid_ip', '发送目标 IP 格式不正确。');
          }

          range(node.port, 1, 65535, 'UDP端口');
          expressionType(node.message, depth + 1);
          break;
        }

        case 'udp_receive': {
          const parts = node.source_ip.split('.');
          const validIp =
            parts.length === 4 &&
            parts.every(part =>
              /^[0-9]{1,3}$/.test(part) &&
              Number(part) >= 0 &&
              Number(part) <= 255
            );

          if (!validIp) {
            add(node.block_id, 'invalid_ip', '接收来源 IP 格式不正确。');
          }

          range(node.port, 1, 65535, 'UDP端口');
          range(node.timeout_s, 0.1, 30, '接收超时');

          if (!node.variable.trim()) {
            add(node.block_id, 'invalid_variable', '接收变量不能为空。');
          }

          variables.set(node.variable, 'unknown');
          break;
        }

        case 'set_speed': range(node.value, 0.01, 1, '速度比例'); break;
        case 'move': range(node.distance_m, 0, 10, '距离（米）'); break;
        case 'move_direction': range(node.distance_m, 0, 10, '距离（米）'); range(node.angle_deg, -360, 360, '方向角'); break;
        case 'rotate': range(node.angle_deg, -360, 360, '转向角'); break;
        case 'servo': range(node.angle_deg, 0, 180, '舵机角度'); break;
        case 'wait': range(node.seconds, 0, 60, '等待秒数'); break;
        case 'goto': range(node.x, -4, 4, 'X 坐标'); range(node.y, -4, 4, 'Y 坐标'); break;
        case 'set_velocity': range(node.value, node.axis === 'rotation' ? -180 : -1, node.axis === 'rotation' ? 180 : 1, '速度'); break;
        case 'repeat':
          if (typeof node.count === 'number') range(node.count, 0, 100, '重复次数');
          else if (expressionType(node.count, depth + 1) !== 'number') add(node.count.block_id, 'invalid_type', '重复次数必须是数字。');
          visit(node.body, depth + 1);
          break;
        case 'until':
          if (expressionType(node.condition, depth + 1) !== 'boolean') add(node.condition.block_id, 'invalid_type', '循环条件必须是逻辑值。');
          visit(node.body, depth + 1);
          break;
        case 'if':
          if (expressionType(node.condition, depth + 1) !== 'boolean') add(node.condition.block_id, 'invalid_type', '如果条件必须是逻辑值。');
          visit(node.then_body, depth + 1); visit(node.else_body, depth + 1);
          break;
        case 'stop': case 'avoidance': case 'replan': case 'home': case 'servo_reset': break;
        default: add((node as Instruction).block_id, 'unsupported_op', '程序包含不支持的指令。');
      }
    }
  };
  visit(ir.program, 0);
  return { valid: issues.length === 0, issues };
}
