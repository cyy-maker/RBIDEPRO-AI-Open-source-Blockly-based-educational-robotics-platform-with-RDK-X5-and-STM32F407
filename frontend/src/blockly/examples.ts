import { Blockly } from './index';

const block = (type: string, fields = '', next = '') => `<block type="${type}">${fields}${next ? `<next>${next}</next>` : ''}</block>`;
const field = (name: string, value: string | number) => `<field name="${name}">${value}</field>`;
const value = (name: string, child: string) => `<value name="${name}">${child}</value>`;
const num = (n: number) => block('math_number', field('NUM', n));
const variable = () => block('variables_get', '<field name="VAR" id="demo-a">a</field>');

export function loadV10Example(workspace: Blockly.WorkspaceSvg, kind: 'loop' | 'devices') {
  let body: string;
  if (kind === 'loop') {
    const print = block('text_print', value('TEXT', variable()));
    const increment = block('math_change', '<field name="VAR" id="demo-a">a</field>' + value('DELTA', num(1)), print);
    const condition = block('logic_compare', field('OP', 'GT') + value('A', variable()) + value('B', num(100)));
    const loop = block('controls_whileUntil', field('MODE', 'UNTIL') + value('BOOL', condition) + `<statement name="DO">${increment}</statement>`, block('hg_stop'));
    body = block('variables_set', '<field name="VAR" id="demo-a">a</field>' + value('VALUE', num(0)), loop);
  } else {
    const steps = [
      ['hg_speed', field('SPEED', 60)], ['hg_led_breathe', field('LED', 1) + field('PERIOD', 2)],
      ['hg_led_brightness', field('LED', 2) + field('BRIGHTNESS', 70)],
      ['hg_led_brightness', field('LED', 3) + field('BRIGHTNESS', 25)],
      ['hg_joint_1', field('ANGLE', 120)], ['hg_joint_2', field('ANGLE', 55)], ['hg_joint_3', field('ANGLE', 125)],
      ['hg_forward', field('DISTANCE', 35)], ['hg_left', field('DISTANCE', 20)],
      ['hg_turn_left', field('ANGLE', 45)], ['hg_backward', field('DISTANCE', 10)],
      ...['front_distance', 'left_distance', 'right_distance', 'lidar_distance', 'depth_distance', 'contact_force']
        .map(name => ['hg_print', value('VALUE', block(`hg_sensor_${name}`))]),
      ['hg_wait', field('SECONDS', 1)], ['hg_stop', ''],
    ];
    body = steps.reduceRight((next, [type, fields]) => block(type, fields, next), '');
  }
  const xml = `<xml xmlns="https://developers.google.com/blockly/xml"><variables><variable id="demo-a">a</variable></variables>${block('hg_start', '', body)}</xml>`;
  workspace.clear();
  Blockly.Xml.domToWorkspace(Blockly.utils.xml.textToDom(xml), workspace);
  workspace.scrollCenter();
}
