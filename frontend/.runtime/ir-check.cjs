"use strict";
var __create = Object.create;
var __defProp = Object.defineProperty;
var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
var __getOwnPropNames = Object.getOwnPropertyNames;
var __getProtoOf = Object.getPrototypeOf;
var __hasOwnProp = Object.prototype.hasOwnProperty;
var __export = (target, all) => {
  for (var name in all)
    __defProp(target, name, { get: all[name], enumerable: true });
};
var __copyProps = (to, from, except, desc) => {
  if (from && typeof from === "object" || typeof from === "function") {
    for (let key of __getOwnPropNames(from))
      if (!__hasOwnProp.call(to, key) && key !== except)
        __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
  }
  return to;
};
var __toESM = (mod, isNodeMode, target) => (target = mod != null ? __create(__getProtoOf(mod)) : {}, __copyProps(
  // If the importer is in node compatibility mode or this is not an ESM
  // file that has been converted to a CommonJS file using a Babel-
  // compatible transform (i.e. "__esModule" has not been set), then set
  // "default" to the CommonJS "module.exports" for node compatibility.
  isNodeMode || !mod || !mod.__esModule ? __defProp(target, "default", { value: mod, enumerable: true }) : target,
  mod
));
var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);

// src/blockly/index.ts
var index_exports = {};
__export(index_exports, {
  Blockly: () => Blockly3,
  CompileError: () => CompileError,
  createWorkspace: () => createWorkspace,
  focusBlock: () => focusBlock,
  loadStarter: () => loadStarter,
  loadWorkspace: () => loadWorkspace,
  markIssues: () => markIssues,
  saveWorkspace: () => saveWorkspace,
  workspaceToIR: () => workspaceToIR
});
module.exports = __toCommonJS(index_exports);
var Blockly3 = __toESM(require("blockly/core"), 1);

// src/blockly/blocks/index.ts
var Blockly = __toESM(require("blockly/core"), 1);
var import_blocks = require("blockly/blocks");
var Chinese = __toESM(require("blockly/msg/zh-hans"), 1);
Blockly.setLocale(Chinese);
var movement = "#27788e";
var advanced = "#52669b";
var navigation = "#4a8061";
var arm = "#9a6c36";
var numberField = (name, value) => ({ type: "field_number", name, value });
var statement = (type, message0, args0, colour, tooltip) => ({
  type,
  message0,
  args0,
  previousStatement: null,
  nextStatement: null,
  colour,
  tooltip
});
var sensorLabels = {
  front_distance: "\u524D\u65B9\u8DDD\u79BB\uFF08\u7C73\uFF09",
  left_distance: "\u5DE6\u4FA7\u8DDD\u79BB\uFF08\u7C73\uFF09",
  right_distance: "\u53F3\u4FA7\u8DDD\u79BB\uFF08\u7C73\uFF09",
  rear_distance: "\u540E\u65B9\u8DDD\u79BB\uFF08\u7C73\uFF09",
  left_force: "\u5DE6\u4FA7\u53D7\u529B\uFF08\u725B\uFF09",
  right_force: "\u53F3\u4FA7\u53D7\u529B\uFF08\u725B\uFF09",
  rear_force: "\u540E\u4FA7\u53D7\u529B\uFF08\u725B\uFF09",
  x: "\u673A\u5668\u4EBA X \u5750\u6807\uFF08\u7C73\uFF09",
  y: "\u673A\u5668\u4EBA Y \u5750\u6807\uFF08\u7C73\uFF09",
  yaw: "\u673A\u5668\u4EBA\u671D\u5411\uFF08\u5EA6\uFF09"
};
if (!Blockly.Blocks["hg_start"]) {
  Blockly.defineBlocksWithJsonArray([
    { type: "hg_start", message0: "\u5F53\u7A0B\u5E8F\u5F00\u59CB", nextStatement: null, colour: "#ac7433", tooltip: "\u6BCF\u4E2A\u7A0B\u5E8F\u53EA\u4FDD\u7559\u4E00\u4E2A\u5F00\u59CB\u79EF\u6728\uFF0C\u628A\u8981\u6267\u884C\u7684\u79EF\u6728\u8FDE\u63A5\u5728\u5B83\u4E0B\u65B9\u3002", hat: "cap" },
    ...["forward", "backward", "left", "right"].map((direction, i) => statement(
      `hg_${direction}`,
      `${["\u524D\u8FDB", "\u540E\u9000", "\u5411\u5DE6\u6A2A\u79FB", "\u5411\u53F3\u6A2A\u79FB"][i]} %1 cm`,
      [numberField("DISTANCE", i < 2 ? 100 : 50)],
      movement,
      "\u76F8\u5BF9\u673A\u5668\u4EBA\u5F53\u524D\u671D\u5411\u79FB\u52A8\uFF0C\u8DDD\u79BB\u8303\u56F4 0\uFF5E1000 cm\u3002"
    )),
    statement("hg_turn_left", "\u5DE6\u8F6C %1 \xB0", [numberField("ANGLE", 90)], movement, "\u9006\u65F6\u9488\u65CB\u8F6C\u3002"),
    statement("hg_turn_right", "\u53F3\u8F6C %1 \xB0", [numberField("ANGLE", 90)], movement, "\u987A\u65F6\u9488\u65CB\u8F6C\u3002"),
    statement("hg_speed", "\u8BBE\u7F6E\u901F\u5EA6 %1 %", [numberField("SPEED", 30)], movement, "\u901F\u5EA6\u8303\u56F4 1\uFF5E100%\uFF0C\u9ED8\u8BA4 30%\u3002"),
    statement("hg_stop", "\u505C\u6B62", [], movement, "\u7ACB\u5373\u5C06\u673A\u5668\u4EBA\u901F\u5EA6\u6E05\u96F6\u3002"),
    statement("hg_wait", "\u7B49\u5F85 %1 \u79D2", [numberField("SECONDS", 1)], movement, "\u7B49\u5F85 0\uFF5E60 \u79D2\uFF1B\u6301\u7EED\u901F\u5EA6\u8BBE\u7F6E\u5728\u7B49\u5F85\u671F\u95F4\u4ECD\u7136\u6709\u6548\u3002"),
    statement("hg_move_direction", "\u6CBF\u65B9\u5411 %1 \xB0 \u79FB\u52A8 %2 cm", [numberField("ANGLE", 45), numberField("DISTANCE", 50)], advanced, "\u76F8\u5BF9\u5F53\u524D\u671D\u5411\uFF1A0\xB0 \u5411\u524D\uFF0C90\xB0 \u5411\u5DE6\u3002"),
    statement("hg_velocity_x", "\u8BBE\u7F6E X \u901F\u5EA6 %1 \u7C73/\u79D2", [numberField("VALUE", 0.2)], advanced, "\u673A\u5668\u4EBA\u5750\u6807\u7CFB\uFF1AX \u4E3A\u524D\u65B9\uFF0C\u8303\u56F4 -1\uFF5E1 \u7C73/\u79D2\u3002\u5FC5\u987B\u914D\u5408\u6709\u9650\u7B49\u5F85\u548C\u505C\u6B62\u3002"),
    statement("hg_velocity_y", "\u8BBE\u7F6E Y \u901F\u5EA6 %1 \u7C73/\u79D2", [numberField("VALUE", 0.2)], advanced, "\u673A\u5668\u4EBA\u5750\u6807\u7CFB\uFF1AY \u4E3A\u5DE6\u65B9\uFF0C\u8303\u56F4 -1\uFF5E1 \u7C73/\u79D2\u3002\u5FC5\u987B\u914D\u5408\u6709\u9650\u7B49\u5F85\u548C\u505C\u6B62\u3002"),
    statement("hg_velocity_rotation", "\u8BBE\u7F6E\u65CB\u8F6C\u901F\u5EA6 %1 \u5EA6/\u79D2", [numberField("VALUE", 30)], advanced, "\u6B63\u503C\u9006\u65F6\u9488\uFF0C\u8303\u56F4 -180\uFF5E180 \u5EA6/\u79D2\u3002\u5FC5\u987B\u914D\u5408\u6709\u9650\u7B49\u5F85\u548C\u505C\u6B62\u3002"),
    ...Object.entries(sensorLabels).map(([name, label]) => ({
      type: `hg_sensor_${name}`,
      message0: label,
      output: "Number",
      colour: "#8265a0",
      tooltip: `\u8BFB\u53D6\u6A21\u62DF\u5668\u7684${label}\u3002`
    })),
    statement("hg_move_to", "\u79FB\u52A8\u5230 X %1 Y %2 \u7C73", [numberField("X", 1), numberField("Y", 1)], navigation, "\u5730\u56FE\u5750\u6807\u8303\u56F4 -4\uFF5E4 \u7C73\uFF0C\u521D\u59CB\u70B9\u4E3A (0, 0)\u3002"),
    statement("hg_avoidance_on", "\u542F\u7528\u667A\u80FD\u907F\u969C", [], navigation, "\u5BFC\u822A\u65F6\u4F7F\u7528\u4E8C\u7EF4\u6805\u683C\u8DEF\u5F84\u89C4\u5212\u907F\u5F00\u969C\u788D\u7269\u3002"),
    statement("hg_avoidance_off", "\u5173\u95ED\u667A\u80FD\u907F\u969C", [], navigation, "\u5173\u95ED\u8DEF\u5F84\u89C4\u5212\uFF1B\u78B0\u649E\u505C\u6B62\u4FDD\u62A4\u4ECD\u7136\u6709\u6548\u3002"),
    statement("hg_replan", "\u91CD\u65B0\u89C4\u5212\u8DEF\u5F84", [], navigation, "\u5BF9\u5F53\u524D\u76EE\u6807\u91CD\u65B0\u8BA1\u7B97\u8DEF\u5F84\u3002"),
    statement("hg_home", "\u8FD4\u56DE\u8D77\u70B9", [], navigation, "\u79FB\u52A8\u56DE\u5730\u56FE\u5750\u6807 (0, 0)\u3002"),
    ...[1, 2, 3].map((joint) => statement(`hg_joint_${joint}`, `\u8BBE\u7F6E\u5173\u8282${joint}\u89D2\u5EA6 %1 \xB0`, [numberField("ANGLE", 90)], arm, "\u6A21\u62DF\u673A\u68B0\u81C2\u5173\u8282\uFF0C\u89D2\u5EA6\u8303\u56F4 0\uFF5E180\xB0\u3002")),
    statement("hg_arm_reset", "\u673A\u68B0\u81C2\u590D\u4F4D", [], arm, "\u5C06\u4E09\u4E2A\u6A21\u62DF\u5173\u8282\u6062\u590D\u5230 90\xB0\u3002")
  ]);
}

// src/blockly/toolbox/index.ts
var block = (type) => ({ kind: "block", type });
var numericShadow = (value) => ({ shadow: { type: "math_number", fields: { NUM: value } } });
var toolbox = {
  kind: "categoryToolbox",
  contents: [
    { kind: "category", name: "\u7A0B\u5E8F", colour: "#ac7433", contents: [block("hg_start")] },
    { kind: "category", name: "\u57FA\u7840\u8FD0\u52A8", colour: "#27788e", contents: [
      "hg_forward",
      "hg_backward",
      "hg_left",
      "hg_right",
      "hg_turn_left",
      "hg_turn_right",
      "hg_speed",
      "hg_stop",
      "hg_wait"
    ].map(block) },
    { kind: "category", name: "\u9AD8\u7EA7\u8FD0\u52A8", colour: "#52669b", contents: [
      "hg_move_direction",
      "hg_velocity_x",
      "hg_velocity_y",
      "hg_velocity_rotation"
    ].map(block) },
    { kind: "category", name: "\u4F20\u611F\u5668", colour: "#8265a0", contents: Object.keys(sensorLabels).map((name) => block(`hg_sensor_${name}`)) },
    { kind: "category", name: "\u5BFC\u822A", colour: "#4a8061", contents: [
      "hg_move_to",
      "hg_avoidance_on",
      "hg_avoidance_off",
      "hg_replan",
      "hg_home"
    ].map(block) },
    { kind: "category", name: "\u673A\u68B0\u81C2", colour: "#9a6c36", contents: [
      "hg_joint_1",
      "hg_joint_2",
      "hg_joint_3",
      "hg_arm_reset"
    ].map(block) },
    { kind: "category", name: "\u903B\u8F91\u4E0E\u5FAA\u73AF", colour: "#536fa3", contents: [
      block("controls_if"),
      { ...block("controls_if"), extraState: { hasElse: true } },
      { ...block("controls_repeat_ext"), inputs: { TIMES: numericShadow(3) } },
      { ...block("controls_whileUntil"), fields: { MODE: "UNTIL" }, inputs: { BOOL: { shadow: { type: "logic_boolean", fields: { BOOL: "FALSE" } } } } },
      { ...block("logic_compare"), inputs: { A: numericShadow(0), B: numericShadow(1) } },
      block("logic_operation"),
      block("logic_negate"),
      block("logic_boolean"),
      block("math_number")
    ] }
  ]
};

// src/blockly/generator/index.ts
var CompileError = class extends Error {
  constructor(message, block_id, code = "COMPILE_ERROR") {
    super(message);
    this.block_id = block_id;
    this.code = code;
    this.name = "CompileError";
  }
};
function numericField(block2, name) {
  const raw = block2.getFieldValue(name);
  if (raw === null || raw === void 0 || raw === "" || !["number", "string"].includes(typeof raw)) {
    throw new CompileError("\u79EF\u6728\u7F3A\u5C11\u5FC5\u8981\u6570\u503C\uFF0C\u8BF7\u586B\u5199\u53C2\u6570\u3002", block2.id, "MISSING_PARAMETER");
  }
  const value = Number(raw);
  if (!Number.isFinite(value)) throw new CompileError("\u53C2\u6570\u5FC5\u987B\u662F\u6709\u9650\u6570\u5B57\uFF0C\u4E0D\u80FD\u4F7F\u7528 NaN \u6216 Infinity\u3002", block2.id, "INVALID_NUMBER");
  return value;
}
function requiredInput(block2, input) {
  const value = block2.getInputTargetBlock(input);
  if (!value) throw new CompileError("\u903B\u8F91\u79EF\u6728\u6709\u7A7A\u7F3A\uFF0C\u8BF7\u8FDE\u63A5\u6761\u4EF6\u6216\u6570\u503C\u79EF\u6728\u3002", block2.id, "MISSING_PARAMETER");
  return value;
}
function expression(block2, depth = 0) {
  if (depth > 24) throw new CompileError("\u8868\u8FBE\u5F0F\u5D4C\u5957\u592A\u6DF1\uFF0C\u8BF7\u7B80\u5316\u7A0B\u5E8F\u3002", block2.id, "COMPLEXITY");
  const ref = { block_id: block2.id };
  const child = (input) => expression(requiredInput(block2, input), depth + 1);
  if (block2.type.startsWith("hg_sensor_")) {
    const name = block2.type.slice("hg_sensor_".length);
    if (Object.hasOwn(sensorLabels, name)) return { ...ref, kind: "sensor", name };
  }
  switch (block2.type) {
    case "math_number":
      return { ...ref, kind: "number", value: numericField(block2, "NUM") };
    case "logic_boolean": {
      const value = block2.getFieldValue("BOOL");
      if (value !== "TRUE" && value !== "FALSE") throw new CompileError("\u5E03\u5C14\u503C\u65E0\u6548\u3002", block2.id);
      return { ...ref, kind: "boolean", value: value === "TRUE" };
    }
    case "logic_compare": {
      const operator = String(block2.getFieldValue("OP"));
      if (!["EQ", "NEQ", "LT", "LTE", "GT", "GTE"].includes(operator)) throw new CompileError("\u4E0D\u652F\u6301\u7684\u6BD4\u8F83\u64CD\u4F5C\u3002", block2.id);
      return { ...ref, kind: "compare", operator, left: child("A"), right: child("B") };
    }
    case "logic_operation": {
      const operator = String(block2.getFieldValue("OP"));
      if (operator !== "AND" && operator !== "OR") throw new CompileError("\u4E0D\u652F\u6301\u7684\u903B\u8F91\u64CD\u4F5C\u3002", block2.id);
      return { ...ref, kind: "logic", operator, left: child("A"), right: child("B") };
    }
    case "logic_negate":
      return { ...ref, kind: "not", operand: child("BOOL") };
    default:
      throw new CompileError(`\u4E0D\u652F\u6301\u7684\u8868\u8FBE\u5F0F\u79EF\u6728\uFF1A${block2.type}`, block2.id, "UNSUPPORTED_EXPRESSION");
  }
}
function stack(first, depth = 0) {
  if (depth > 24) throw new CompileError("\u7A0B\u5E8F\u5D4C\u5957\u592A\u6DF1\uFF0C\u8BF7\u51CF\u5C11\u5FAA\u73AF\u6216\u6761\u4EF6\u5C42\u7EA7\u3002", first?.id ?? null, "COMPLEXITY");
  const result = [];
  let current = first;
  while (current) {
    if (current.isEnabled()) result.push(instruction(current, depth));
    current = current.getNextBlock();
  }
  return result;
}
function instruction(block2, depth) {
  const ref = { block_id: block2.id };
  const number = (name) => numericField(block2, name);
  const body = (name) => stack(block2.getInputTargetBlock(name), depth + 1);
  switch (block2.type) {
    case "hg_speed":
      return { ...ref, op: "set_speed", value: number("SPEED") / 100 };
    case "hg_forward":
      return { ...ref, op: "move", direction: "forward", distance_m: number("DISTANCE") / 100 };
    case "hg_backward":
      return { ...ref, op: "move", direction: "backward", distance_m: number("DISTANCE") / 100 };
    case "hg_left":
      return { ...ref, op: "move", direction: "left", distance_m: number("DISTANCE") / 100 };
    case "hg_right":
      return { ...ref, op: "move", direction: "right", distance_m: number("DISTANCE") / 100 };
    case "hg_turn_left":
      return { ...ref, op: "rotate", angle_deg: number("ANGLE") };
    case "hg_turn_right":
      return { ...ref, op: "rotate", angle_deg: -number("ANGLE") };
    case "hg_move_direction":
      return { ...ref, op: "move_direction", angle_deg: number("ANGLE"), distance_m: number("DISTANCE") / 100 };
    case "hg_velocity_x":
      return { ...ref, op: "set_velocity", axis: "x", value: number("VALUE") };
    case "hg_velocity_y":
      return { ...ref, op: "set_velocity", axis: "y", value: number("VALUE") };
    case "hg_velocity_rotation":
      return { ...ref, op: "set_velocity", axis: "rotation", value: number("VALUE") };
    case "hg_stop":
      return { ...ref, op: "stop" };
    case "hg_wait":
      return { ...ref, op: "wait", seconds: number("SECONDS") };
    case "hg_move_to":
      return { ...ref, op: "goto", x: number("X"), y: number("Y") };
    case "hg_avoidance_on":
      return { ...ref, op: "avoidance", enabled: true };
    case "hg_avoidance_off":
      return { ...ref, op: "avoidance", enabled: false };
    case "hg_replan":
      return { ...ref, op: "replan" };
    case "hg_home":
      return { ...ref, op: "home" };
    case "hg_joint_1":
      return { ...ref, op: "servo", joint: 1, angle_deg: number("ANGLE") };
    case "hg_joint_2":
      return { ...ref, op: "servo", joint: 2, angle_deg: number("ANGLE") };
    case "hg_joint_3":
      return { ...ref, op: "servo", joint: 3, angle_deg: number("ANGLE") };
    case "hg_arm_reset":
      return { ...ref, op: "servo_reset" };
    case "controls_repeat":
      return { ...ref, op: "repeat", count: number("TIMES"), body: body("DO") };
    case "controls_repeat_ext": {
      const count = requiredInput(block2, "TIMES");
      if (count.type !== "math_number") throw new CompileError("\u7B2C\u4E00\u7248\u7684\u91CD\u590D\u6B21\u6570\u9700\u8981\u4F7F\u7528\u56FA\u5B9A\u6570\u5B57\u3002", count.id, "INVALID_REPEAT");
      return { ...ref, op: "repeat", count: numericField(count, "NUM"), body: body("DO") };
    }
    case "controls_whileUntil": {
      let condition = expression(requiredInput(block2, "BOOL"));
      const mode = block2.getFieldValue("MODE");
      if (mode === "WHILE") condition = { ...ref, kind: "not", operand: condition };
      else if (mode !== "UNTIL") throw new CompileError("\u4E0D\u652F\u6301\u7684\u5FAA\u73AF\u6A21\u5F0F\u3002", block2.id);
      return { ...ref, op: "until", condition, body: body("DO") };
    }
    case "controls_if": {
      const branches = [];
      for (let i = 0; block2.getInput(`IF${i}`); i++) {
        branches.push({ condition: expression(requiredInput(block2, `IF${i}`)), then_body: body(`DO${i}`) });
      }
      let otherwise = body("ELSE");
      for (let i = branches.length - 1; i >= 0; i--) {
        otherwise = [{ ...ref, op: "if", ...branches[i], else_body: otherwise }];
      }
      if (!otherwise.length) throw new CompileError("\u6761\u4EF6\u79EF\u6728\u7F3A\u5C11\u6761\u4EF6\u3002", block2.id);
      return otherwise[0];
    }
    default:
      throw new CompileError(`\u4E0D\u652F\u6301\u7684\u6267\u884C\u79EF\u6728\uFF1A${block2.type}`, block2.id, "UNSUPPORTED_OP");
  }
}
function workspaceToIR(workspace, robotId) {
  const all = workspace.getAllBlocks(false);
  if (all.length > 500) throw new CompileError("\u79EF\u6728\u6570\u91CF\u8D85\u8FC7 500\uFF0C\u8BF7\u62C6\u5206\u7A0B\u5E8F\u3002", null, "COMPLEXITY");
  const starts = all.filter((block2) => block2.type === "hg_start" && block2.isEnabled());
  if (starts.length > 1) throw new CompileError("\u6BCF\u4E2A\u7A0B\u5E8F\u53EA\u80FD\u6709\u4E00\u4E2A\u201C\u5F53\u7A0B\u5E8F\u5F00\u59CB\u201D\u3002", starts[1].id, "MULTIPLE_STARTS");
  const start = starts[0];
  const top = workspace.getTopBlocks(true).filter((block2) => block2.isEnabled());
  if (!start) return { version: 1, robot_id: robotId, start_block_id: null, program: [] };
  const orphan = top.find((block2) => block2.id !== start.id);
  if (orphan) throw new CompileError("\u5B58\u5728\u672A\u8FDE\u63A5\u5230\u201C\u5F53\u7A0B\u5E8F\u5F00\u59CB\u201D\u7684\u79EF\u6728\uFF0C\u8BF7\u8FDE\u63A5\u6216\u5220\u9664\u5B83\u3002", orphan.id, "ORPHAN_BLOCK");
  return { version: 1, robot_id: robotId, start_block_id: start.id, program: stack(start.getNextBlock()) };
}

// src/blockly/serialization/index.ts
var Blockly2 = __toESM(require("blockly/core"), 1);
function saveWorkspace(workspace) {
  return Blockly2.serialization.workspaces.save(workspace);
}
function loadWorkspace(workspace, state) {
  if (!state || typeof state !== "object" || Array.isArray(state)) throw new Error("\u9879\u76EE\u4E2D\u7684\u79EF\u6728\u6570\u636E\u683C\u5F0F\u65E0\u6548\u3002");
  if (JSON.stringify(state).length > 2e6) throw new Error("\u9879\u76EE\u8FC7\u5927\uFF0C\u8BF7\u4F7F\u7528 2 MB \u4EE5\u5185\u7684\u79EF\u6728\u9879\u76EE\u3002");
  const previous = saveWorkspace(workspace);
  try {
    Blockly2.serialization.workspaces.load(state, workspace);
  } catch {
    Blockly2.serialization.workspaces.load(previous, workspace);
    throw new Error("\u65E0\u6CD5\u6253\u5F00\u79EF\u6728\u6570\u636E\uFF0C\u5DF2\u4FDD\u7559\u539F\u7A0B\u5E8F\u3002\u8BF7\u68C0\u67E5\u9879\u76EE\u683C\u5F0F\u3002");
  }
}
function loadStarter(workspace) {
  loadWorkspace(workspace, {
    blocks: {
      languageVersion: 0,
      blocks: [{
        type: "hg_start",
        id: "starter_start",
        x: 36,
        y: 32,
        next: { block: {
          type: "hg_speed",
          id: "starter_speed",
          fields: { SPEED: 30 },
          next: { block: {
            type: "hg_forward",
            id: "starter_forward",
            fields: { DISTANCE: 100 },
            next: { block: {
              type: "hg_turn_left",
              id: "starter_turn",
              fields: { ANGLE: 90 },
              next: { block: { type: "hg_stop", id: "starter_stop" } }
            } }
          } }
        } }
      }]
    }
  });
}

// src/blockly/index.ts
function createWorkspace(element) {
  return Blockly3.inject(element, {
    toolbox,
    renderer: "geras",
    trashcan: true,
    sounds: false,
    grid: { spacing: 24, length: 2, colour: "#d7e0e5", snap: false },
    move: { scrollbars: true, drag: true, wheel: true },
    zoom: { controls: true, wheel: false, startScale: 0.9, maxScale: 1.4, minScale: 0.45, scaleSpeed: 1.1 },
    maxBlocks: 500
  });
}
function markIssues(workspace, issues) {
  const messages = /* @__PURE__ */ new Map();
  for (const issue of issues) {
    if (issue.block_id) messages.set(issue.block_id, [...messages.get(issue.block_id) ?? [], issue.message]);
  }
  for (const block2 of workspace.getAllBlocks(false)) {
    const diagnostic = messages.get(block2.id);
    block2.setWarningText(diagnostic?.join("\n") ?? null, "robot-diagnostics");
    block2.getSvgRoot()?.classList.toggle("robot-block-issue", Boolean(diagnostic));
  }
}
function focusBlock(workspace, id) {
  const block2 = workspace.getBlockById(id);
  if (!block2) return;
  let ancestor = block2.getSurroundParent();
  while (ancestor) {
    ancestor.setCollapsed(false);
    ancestor = ancestor.getSurroundParent();
  }
  block2.select();
  workspace.centerOnBlock(id);
}
// Annotate the CommonJS export names for ESM import in node:
0 && (module.exports = {
  Blockly,
  CompileError,
  createWorkspace,
  focusBlock,
  loadStarter,
  loadWorkspace,
  markIssues,
  saveWorkspace,
  workspaceToIR
});
