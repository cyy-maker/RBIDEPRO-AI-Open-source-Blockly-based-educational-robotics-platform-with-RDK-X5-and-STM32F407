import type * as Blockly from 'blockly/core';
import { sensorLabels } from '../blocks';

const block = (type: string) => ({ kind: 'block', type });
const numericShadow = (value: number) => ({ shadow: { type: 'math_number', fields: { NUM: value } } });
const textShadow = (value: string) => ({ shadow: { type: 'text', fields: { TEXT: value } } });

// 工具箱只声明可用积木；功能定义、生成器及执行逻辑应保持对应。
// The toolbox exposes blocks; definitions, generators and runtime must remain aligned.
export const toolbox: Blockly.utils.toolbox.ToolboxDefinition = {
  kind: 'categoryToolbox',
  contents: [
    { kind: 'category', name: '程序', colour: '#ac7433', contents: [block('hg_start')] },
    { kind: 'category', name: '基础运动', colour: '#27788e', contents: [
      'hg_forward', 'hg_backward', 'hg_left', 'hg_right', 'hg_turn_left', 'hg_turn_right', 'hg_speed', 'hg_stop', 'hg_wait',
    ].map(block) },
    { kind: 'category', name: '变量', colour: '#a55b80', custom: 'VARIABLE' },
    { kind: 'category', name: '文本与输出', colour: '#3f7f7f', contents: [
      block('hg_print'),
      block('hg_screen_write'),
      block('hg_screen_clear'),
      block('text'),
      { ...block('text_join'), extraState: { itemCount: 2 } },
    ] },
    { kind: 'category', name: 'LED控制', colour: '#d9822b', contents: [
      block('hg_led_on'),
      block('hg_led_off'),
      block('hg_led_brightness'),
      block('hg_led_breathe'),
      block('hg_led_breathe_stop'),
    ] },
    {
      kind: 'category',
      name: '网络通信',
      colour: '#3976b8',
      contents: [
        {
          ...block('hg_udp_send'),
          inputs: {
            MESSAGE: textShadow('你好，华小光')
          }
        },
        block('hg_udp_receive'),
      ]
    },
    { kind: 'category', name: '高级运动', colour: '#52669b', contents: [
      'hg_move_direction', 'hg_velocity_x', 'hg_velocity_y', 'hg_velocity_rotation',
    ].map(block) },
    { kind: 'category', name: '传感器', colour: '#8265a0', contents: Object.keys(sensorLabels).map(name => block(`hg_sensor_${name}`)) },
    { kind: 'category', name: '导航', colour: '#4a8061', contents: [
      'hg_move_to', 'hg_avoidance_on', 'hg_avoidance_off', 'hg_replan', 'hg_home',
    ].map(block) },
    { kind: 'category', name: '机械臂', colour: '#9a6c36', contents: [
      'hg_joint_1', 'hg_joint_2', 'hg_joint_3', 'hg_arm_reset',
    ].map(block) },
    { kind: 'category', name: '逻辑与循环', colour: '#536fa3', contents: [
      block('controls_if'),
      { ...block('controls_if'), extraState: { hasElse: true } },
      { ...block('controls_repeat_ext'), inputs: { TIMES: numericShadow(3) } },
      { ...block('controls_whileUntil'), fields: { MODE: 'UNTIL' }, inputs: { BOOL: { shadow: { type: 'logic_boolean', fields: { BOOL: 'FALSE' } } } } },
      { ...block('logic_compare'), inputs: { A: numericShadow(0), B: numericShadow(1) } },
      block('logic_operation'), block('logic_negate'), block('logic_boolean'), block('math_number'),
      { ...block('math_arithmetic'), inputs: { A: numericShadow(0), B: numericShadow(1) } },
    ] },
  ],
};
