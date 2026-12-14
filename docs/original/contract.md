# V1 内部接口约定

Robot IR: `{version:1, robot_id:"robot_01", start_block_id:string|null, program:Instruction[]}`。
每条指令必有 `block_id` 和 `op`。操作：
- set_speed {value: number} (0.01..1)
- move {direction:forward|backward|left|right, distance_m:number} (0..10)
- turn {angle_deg:number} (-360..360)
- move_direction {angle_deg:number, distance_m:number} (robot relative)
- set_velocity {axis:x|y|rotation, value:number} (m/s ±1, deg/s ±180)
- stop {}; wait {seconds:number} (0..60)
- move_to {x:number,y:number} (-4..4); avoidance {enabled:boolean}; replan {}; home {}
- joint {joint:1|2|3, angle_deg:number} (0..180); arm_reset {}
- repeat {count:integer,body:Instruction[]} (0..100)
- until {condition:Expression,body:Instruction[]}
- if {condition:Expression,then_body:Instruction[],else_body:Instruction[]}

Expression 是白名单对象，每个都有 block_id：number {kind:"number",value:number}; boolean {kind:"boolean",value:boolean}; sensor {kind:"sensor",name:front_distance|left_distance|right_distance|rear_distance|left_force|right_force|rear_force|x|y|yaw}; compare {kind:"compare",operator:EQ|NEQ|LT|LTE|GT|GTE,left:Expression,right:Expression}; logic {kind:"logic",operator:AND|OR,left:Expression,right:Expression}; not {kind:"not",operand:Expression}。

validate 接收 IR 本身，返回 {valid,issues:[{severity,block_id,code,message}]}。run 接收 IR 本身，拒绝严重校验问题；stop 接收 {robot_id}。
AI analyze-program 接收 IR 本身，返回 {status,summary,issues:[{severity,block_id,type,message,reason,suggestion}]}，可附 source:local|deepseek。
机器人状态接口 GET /api/robots 返回数组；GET /api/robots/{id} 返回 telemetry。
WS 消息 {type,robot_id,data}，telemetry 的 data 为 telemetry 对象：robot_id,timestamp,x,y,yaw,vx,vy,wz,front_distance,left_distance,right_distance,rear_distance,left_force,right_force,rear_force,battery,program_state,current_block_id,target:{x,y}|null,path:[{x,y}],trail:[{x,y}],obstacles:[{x,y,width,height}],joints:[number,number,number],avoidance:boolean。state=offline|connecting|online|running|paused|error。10 Hz。
history GET /api/robots/{id}/history 返回运行摘要；POST /api/robots/{id}/reset 重置。

SimulatorRobotAdapter(robot_id="robot_01")：telemetry()->dict；async start(ir:RobotIR)->None；async stop()->None；async reset()->None；summary()->dict；subscribe()->asyncio.Queue；unsubscribe(queue)；async close()。start 在后台 asyncio.Task 执行；HTTP API 不阻塞。events 使用上述 WS envelope。Manager 维护一个 simulator，应用 lifespan 负责 close。类型导入 app.models.ir.RobotIR；指令/表达式执行可使用 ir.model_dump()。

前端 Blockly 模块出口 frontend/src/blockly/index.ts：createWorkspace(element:HTMLElement):Blockly.WorkspaceSvg；workspaceToIR(workspace,robotId):RobotIR；saveWorkspace(workspace):object；loadWorkspace(workspace,state:object):void；loadStarter(workspace):void；markIssues(workspace,issues:{block_id:string|null,message:string}[]):void；focusBlock(workspace,id:string):void。导出 Blockly（或类型）。类型文件 src/types/ir.ts 归 Blockly 模块负责。
