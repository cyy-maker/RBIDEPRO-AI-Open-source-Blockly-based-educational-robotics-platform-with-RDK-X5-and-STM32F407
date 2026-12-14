import * as Blockly from 'blockly/core';
import 'blockly/blocks';
import * as Chinese from 'blockly/msg/zh-hans';

Blockly.setLocale(Chinese as unknown as Record<string, string>);

const movement = '#27788e';
const advanced = '#52669b';
const navigation = '#4a8061';
const arm = '#9a6c36';

const numberField = (name: string, value: number) => ({ type: 'field_number', name, value });
const statement = (type: string, message0: string, args0: object[], colour: string, tooltip: string) => ({
  type, message0, args0, previousStatement: null, nextStatement: null, colour, tooltip,
});

export const sensorLabels = {
  front_distance: '前方距离（米）',
  left_distance: '左侧距离（米）',
  right_distance: '右侧距离（米）',
  rear_distance: '后方距离（米）',
  left_force: '左侧受力（牛）',
  right_force: '右侧受力（牛）',
  rear_force: '后侧受力（牛）',
  lidar_distance: 'LiDAR 最近距离（米 · SIM/已安装驱动）',
  depth_distance: '简化深度最近距离（米 · SIM/已安装驱动）',
  contact_force: '接触力（牛 · SIM近似/已安装驱动）',
  x: '机器人 X 坐标（米）',
  y: '机器人 Y 坐标（米）',
  yaw: '机器人朝向（度）',
} as const;

if (!Blockly.Blocks['hg_start']) {
  Blockly.defineBlocksWithJsonArray([
    { type: 'hg_start', message0: '当程序开始', nextStatement: null, colour: '#ac7433', tooltip: '每个程序只保留一个开始积木，把要执行的积木连接在它下方。', hat: 'cap' },
    ...(['forward', 'backward', 'left', 'right'] as const).map((direction, i) => statement(
      `hg_${direction}`, `${['前进', '后退', '向左横移', '向右横移'][i]} %1 cm`,
      [numberField('DISTANCE', i < 2 ? 100 : 50)], movement, '相对机器人当前朝向移动，距离范围 0～1000 cm。',
    )),
    statement('hg_turn_left', '左转 %1 °', [numberField('ANGLE', 90)], movement, '逆时针旋转。'),
    statement('hg_turn_right', '右转 %1 °', [numberField('ANGLE', 90)], movement, '顺时针旋转。'),
    statement('hg_speed', '设置速度 %1 %', [numberField('SPEED', 30)], movement, '速度范围 1～100%，默认 30%。'),
    statement('hg_stop', '停止', [], movement, '立即将机器人速度清零。'),
    statement('hg_wait', '等待 %1 秒', [numberField('SECONDS', 1)], movement, '等待 0～60 秒；持续速度设置在等待期间仍然有效。'),
    { type: 'hg_print', message0: '打印 %1', args0: [{ type: 'input_value', name: 'VALUE' }], previousStatement: null, nextStatement: null, colour: '#3f7f7f', tooltip: '把表达式结果输出到程序输出区域。' },
    { type: 'hg_screen_write', message0: '屏幕显示 %1', args0: [{ type: 'input_value', name: 'VALUE' }], previousStatement: null, nextStatement: null, colour: '#3f7f7f', tooltip: '把表达式结果显示到机器人屏幕。' },
    { type: 'hg_screen_clear', message0: '清空屏幕', previousStatement: null, nextStatement: null, colour: '#3f7f7f', tooltip: '清空机器人屏幕显示内容。' },
    { type: 'hg_led_on', message0: '打开 %1', args0: [{ type: 'field_dropdown', name: 'LED', options: [['LED1', '1'], ['LED2', '2'], ['LED3', '3']] }], previousStatement: null, nextStatement: null, colour: '#d9822b', tooltip: '打开指定 LED，亮度 100%。' },
    { type: 'hg_led_off', message0: '关闭 %1', args0: [{ type: 'field_dropdown', name: 'LED', options: [['LED1', '1'], ['LED2', '2'], ['LED3', '3']] }], previousStatement: null, nextStatement: null, colour: '#d9822b', tooltip: '关闭指定 LED。' },
    { type: 'hg_led_brightness', message0: '设置 %1 亮度 %2（0-100）', args0: [{ type: 'field_dropdown', name: 'LED', options: [['LED1', '1'], ['LED2', '2'], ['LED3', '3']] }, { type: 'field_number', name: 'BRIGHTNESS', value: 50, min: 0, max: 100, precision: 1 }], previousStatement: null, nextStatement: null, colour: '#d9822b', tooltip: '通过硬件 PWM 设置 LED 亮度。' },
    { type: 'hg_led_breathe', message0: '让 %1 呼吸 周期 %2 秒', args0: [{ type: 'field_dropdown', name: 'LED', options: [['LED1', '1'], ['LED2', '2'], ['LED3', '3']] }, { type: 'field_number', name: 'PERIOD', value: 2, min: 0.2, max: 20, precision: 0.1 }], previousStatement: null, nextStatement: null, colour: '#d9822b', tooltip: '让指定 LED 进行 PWM 呼吸。' },
    { type: 'hg_led_breathe_stop', message0: '停止 %1 呼吸', args0: [{ type: 'field_dropdown', name: 'LED', options: [['LED1', '1'], ['LED2', '2'], ['LED3', '3']] }], previousStatement: null, nextStatement: null, colour: '#d9822b', tooltip: '停止指定 LED 的呼吸效果。' },
    {
      type: 'hg_udp_send',
      message0: '向 IP %1 端口 %2 发送 %3',
      args0: [
        { type: 'field_input', name: 'IP', text: '192.168.0.101' },
        { type: 'field_number', name: 'PORT', value: 9000, min: 1, max: 65535, precision: 1 },
        { type: 'input_value', name: 'MESSAGE' }
      ],
      previousStatement: null,
      nextStatement: null,
      colour: '#3976b8',
      tooltip: '通过 RDK 使用 UDP 向指定 IPv4 地址发送消息。'
    },
    {
      type: 'hg_udp_receive',
      message0: '接收来自 IP %1 端口 %2 的消息 保存到 %3 超时 %4 秒',
      args0: [
        { type: 'field_input', name: 'IP', text: '192.168.0.101' },
        { type: 'field_number', name: 'PORT', value: 9000, min: 1, max: 65535, precision: 1 },
        { type: 'field_variable', name: 'VAR', variable: '收到的消息' },
        { type: 'field_number', name: 'TIMEOUT', value: 10, min: 0.1, max: 30, precision: 0.1 }
      ],
      previousStatement: null,
      nextStatement: null,
      colour: '#3976b8',
      tooltip: '等待指定 IP 发来的 UDP 消息，并保存到变量。'
    },
    statement('hg_move_direction', '沿方向 %1 ° 移动 %2 cm', [numberField('ANGLE', 45), numberField('DISTANCE', 50)], advanced, '相对当前朝向：0° 向前，90° 向左。'),
    statement('hg_velocity_x', '设置 X 速度 %1 米/秒', [numberField('VALUE', 0.2)], advanced, '机器人坐标系：X 为前方，范围 -1～1 米/秒。必须配合有限等待和停止。'),
    statement('hg_velocity_y', '设置 Y 速度 %1 米/秒', [numberField('VALUE', 0.2)], advanced, '机器人坐标系：Y 为左方，范围 -1～1 米/秒。必须配合有限等待和停止。'),
    statement('hg_velocity_rotation', '设置旋转速度 %1 度/秒', [numberField('VALUE', 30)], advanced, '正值逆时针，范围 -180～180 度/秒。必须配合有限等待和停止。'),
    ...Object.entries(sensorLabels).map(([name, label]) => ({
      type: `hg_sensor_${name}`, message0: label, output: 'Number', colour: '#8265a0', tooltip: `读取模拟器的${label}。`,
    })),
    statement('hg_move_to', '移动到 X %1 Y %2 米', [numberField('X', 1), numberField('Y', 1)], navigation, '地图坐标范围 -4～4 米，初始点为 (0, 0)。'),
    statement('hg_avoidance_on', '启用智能避障', [], navigation, '导航时使用二维栅格路径规划避开障碍物。'),
    statement('hg_avoidance_off', '关闭智能避障', [], navigation, '关闭路径规划；碰撞停止保护仍然有效。'),
    statement('hg_replan', '重新规划路径', [], navigation, '对当前目标重新计算路径。'),
    statement('hg_home', '返回起点', [], navigation, '移动回地图坐标 (0, 0)。'),
    ...([1, 2, 3] as const).map(joint => statement(`hg_joint_${joint}`, `设置关节${joint}角度 %1 °`, [numberField('ANGLE', 90)], arm, '模拟机械臂关节，角度范围 0～180°。')),
    statement('hg_arm_reset', '机械臂复位', [], arm, '将三个模拟关节恢复到 90°。'),
  ]);
}
