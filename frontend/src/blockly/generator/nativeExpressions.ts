import type * as Blockly from 'blockly/core';
import type { Expression, SensorName } from '../../types/ir';
import { sensorLabels } from '../blocks';

export class CompileError extends Error {
  constructor(message: string, public readonly block_id: string | null, public readonly code = 'COMPILE_ERROR') {
    super(message);
    this.name = 'CompileError';
  }
}

export function numericField(block: Blockly.Block, name: string): number {
  const raw: unknown = block.getFieldValue(name);
  if (raw === null || raw === undefined || raw === '' || !['number', 'string'].includes(typeof raw)) {
    throw new CompileError('积木缺少必要数值，请填写参数。', block.id, 'MISSING_PARAMETER');
  }
  const value = Number(raw);
  if (!Number.isFinite(value)) throw new CompileError('参数必须是有限数字，不能使用 NaN 或 Infinity。', block.id, 'INVALID_NUMBER');
  return value;
}

export function requiredInput(block: Blockly.Block, input: string): Blockly.Block {
  const value = block.getInputTargetBlock(input);
  if (!value) throw new CompileError('逻辑积木有空缺，请连接条件或数值积木。', block.id, 'MISSING_PARAMETER');
  return value;
}

export function variableName(block: Blockly.Block): string {
  const field = block.getField('VAR') as unknown as { getVariable?: () => { name?: unknown } } | null;
  const fromModel = field?.getVariable?.().name;
  const raw = typeof fromModel === 'string' ? fromModel : block.getFieldValue('VAR');
  const name = String(raw ?? '').trim();
  if (!name || name.length > 64 || /[\x00-\x1f\x7f]/.test(name)) {
    throw new CompileError('变量名不合法，请使用 1～64 个可显示字符。', block.id, 'INVALID_VARIABLE_NAME');
  }
  return name;
}

export function expression(block: Blockly.Block, depth = 0): Expression {
  if (depth > 24) throw new CompileError('表达式嵌套太深，请简化程序。', block.id, 'COMPLEXITY');
  const ref = { block_id: block.id };
  const child = (input: string) => expression(requiredInput(block, input), depth + 1);
  if (block.type.startsWith('hg_sensor_')) {
    const name = block.type.slice('hg_sensor_'.length);
    if (Object.hasOwn(sensorLabels, name)) return { ...ref, kind: 'sensor', name: name as SensorName };
  }
  switch (block.type) {
    case 'math_number': return { ...ref, kind: 'number', value: numericField(block, 'NUM') };
    case 'logic_boolean': {
      const value: unknown = block.getFieldValue('BOOL');
      if (value !== 'TRUE' && value !== 'FALSE') throw new CompileError('布尔值无效。', block.id);
      return { ...ref, kind: 'boolean', value: value === 'TRUE' };
    }
    case 'text': return { ...ref, kind: 'text', value: String(block.getFieldValue('TEXT') ?? '') };
    case 'variables_get': return { ...ref, kind: 'variable', name: variableName(block) };
    case 'math_arithmetic': {
      const operator = String(block.getFieldValue('OP'));
      if (!['ADD', 'MINUS', 'MULTIPLY', 'DIVIDE', 'POWER'].includes(operator)) {
        throw new CompileError('不支持的数学运算。', block.id);
      }
      return { ...ref, kind: 'arithmetic', operator: operator as 'ADD' | 'MINUS' | 'MULTIPLY' | 'DIVIDE' | 'POWER', left: child('A'), right: child('B') };
    }
    case 'text_join': {
      const items: Expression[] = [];
      for (let index = 0; block.getInput(`ADD${index}`); index += 1) {
        const item = block.getInputTargetBlock(`ADD${index}`);
        items.push(item ? expression(item, depth + 1) : { ...ref, kind: 'text', value: '' });
      }
      return { ...ref, kind: 'text_join', items };
    }
    case 'logic_compare': {
      const operator = String(block.getFieldValue('OP'));
      if (!['EQ', 'NEQ', 'LT', 'LTE', 'GT', 'GTE'].includes(operator)) throw new CompileError('不支持的比较操作。', block.id);
      return { ...ref, kind: 'compare', operator: operator as 'EQ' | 'NEQ' | 'LT' | 'LTE' | 'GT' | 'GTE', left: child('A'), right: child('B') };
    }
    case 'logic_operation': {
      const operator = String(block.getFieldValue('OP'));
      if (operator !== 'AND' && operator !== 'OR') throw new CompileError('不支持的逻辑操作。', block.id);
      return { ...ref, kind: 'logic', operator, left: child('A'), right: child('B') };
    }
    case 'logic_negate': return { ...ref, kind: 'not', operand: child('BOOL') };
    default: throw new CompileError(`不支持的表达式积木：${block.type}`, block.id, 'UNSUPPORTED_EXPRESSION');
  }
}
