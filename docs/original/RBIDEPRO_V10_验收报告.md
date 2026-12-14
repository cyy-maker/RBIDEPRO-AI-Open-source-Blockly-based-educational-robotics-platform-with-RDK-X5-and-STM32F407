# RBIDEPRO V10 本地验收报告

日期：2026-10-21（Asia/Shanghai）。对象为本地源码工程，不是旧 V9 `_internal`。本报告仅陈述本地构建、模拟和 mock 验证，不构成实体机器人验收。

## 基线与保留项

- 已确认快照：`F:\VSCode_Projects\01_Robot_Blockly\E\RBIDEPRO_V10_SOURCE_BACKUP_20261021_001036`，包含 frontend/backend/rdk_agent 和 `git_before.txt`。
- 用户原有大量暂存、未暂存和未跟踪文件全部保留；没有 reset/clean，也没有删除未跟踪文件。
- 基线：前端构建通过；backend 35 passed；Agent 正确工作目录下 23 passed / 4 failed。
- 4 项旧 LED 测试仍假设 20 ms 周期/旧写入顺序，与已有稳定驱动的 2 ms 周期和零周期初始化流程不符。仅修正测试期望，**未修改 `led_controller.py`**。
- 未修改：LED BOARD 29/31/32、PWM 控制器/通道/极性、CAN 波特率与 ID/电机映射、`max_pwm=0.20`、firmware、systemd、Wi-Fi、Tailscale/ACL、OTA 脚本。
- 本轮没有接管或操作正在运行的机器人，也没有自动部署 Agent。

## 修改范围与理由

| 文件/模块 | 修改理由 |
|---|---|
| `backend/app/main.py`, `robot/manager.py`, `runtime/session.py` | 运行请求显式携带 SIM/RDK；目标与设备匹配；会话记录目标；运行中禁止跨目标；停止确认与 SIM 暂停 API；便携静态资源入口 |
| `backend/app/robot/rdk.py` | 移除离线自动模拟及共享缓存；真实 Agent 注册状态独立；硬件停车等待确认；旧会话事件过滤 |
| `backend/app/robot/sensors.py`, `events.py` | 传感器来源/时间/有效性归一；输出序号、去重与断线重放 |
| `backend/app/validator/program.py` | 循环体赋值失效分析，不能把入口变量值认定为循环不变量；动态循环保留运行保护 |
| `backend/app/simulator/adapter.py`, `models/ir.py` | 20 Hz 模拟、暂停/复位、LED/关节状态；ToF、LiDAR、深度、接触力统一接口 |
| `frontend/src/App.tsx`, `industrial.css`, `main.tsx` | 显式目标开关、独立网络/运行状态、局部滚动、折叠侧栏/日志、工业监控布局 |
| `frontend/src/services/api.ts`, `robotFeed.ts`, `components/SystemToolsPanel.tsx`, `DirectLedPanel.tsx` | 请求目标贯穿、单一连接状态来源、输出序号去重、实机 LED 操作模式门禁 |
| `frontend/src/components/Simulation3D.tsx`, `TelemetryPanel.tsx`, `simulator/scene.ts` | 可交互 Three.js 模型、监视曲线、深度热力图、视角重置和资源销毁 |
| `frontend/src/blockly/{index.ts,blocks/index.ts,generator/index.ts,examples.ts}`, `types/{ir,ui}.ts`, `simulator/localRunner.ts` | 新传感器积木/类型；原生 text_print 兼容；101 次和设备演示；旧本地模拟器的限额/来源信息 |
| `rdk_agent/robot/{sensors,program_runtime,can_chassis,virtual_chassis}.py`, `protocol.py`, `main.py` | 不探测硬件的驱动接口、不可用数值说明、迭代/时间/步数保护、输出序号；保留电机和 LED 参数 |
| `backend/tests/test_v10.py`, `test_rdk_device.py`, `rdk_agent/tests/{test_v10_sensors,test_led_controller}.py`, `frontend/tests/v10.spec.ts`, `playwright.config.ts` | 模拟/协议/浏览器回归与旧契约适配 |
| `frontend/package.json`, `package-lock.json` | 新增锁定 Three.js 0.180.0、对应类型和 Playwright；没有重新安装不变依赖 |
| `backend/launcher.py`, `RBIDEPRO_V10.spec`, `installer/export_v10.ps1` | 沿用 V9 App/_internal/web_dist 结构，从当前源码生成新 EXE；版本检查防止打开旧 UI |

## 测试结果

| 检查 | 实际结果 |
|---|---|
| `cd frontend; npm.cmd run build` | PASS；64 modules。仅有既有 Blockly 与 Three.js 体积提示；Three.js 按需分块加载 |
| `backend/.venv/Scripts/python.exe -m pytest backend/tests -q` | 41 passed；1 个 Starlette/httpx 弃用提示 |
| `cd rdk_agent; ../backend/.venv/Scripts/python.exe -m pytest tests -q` | 28 passed |
| Agent / launcher `py_compile` | PASS |
| `cd frontend; npm.cmd run test:e2e` | 3 passed；本机隔离端口 18080、无头 Edge、假 Agent |
| 新 EXE `--self-test`、隔离启动、资源哈希 | 见本报告末尾“发布实测记录”；已验证，见末尾记录 |

## A–G 验收对应

| 功能 | 本地证据与结果 | 实体状态 |
|---|---|---|
| 在线 RDK 与 SIM 共存 | 浏览器假 Agent 注册后 SIM 输出101行，捕获硬件命令为0；手动 RDK 才下发 run_program | mock，通过；实机未操作 |
| RDK 离线 | RDK运行返回409，按钮禁用；SIM独立可用 | 本地通过 |
| 切换运行目标 | 运行中 API 拒绝切换；UI确认停止，收到匹配会话 program_stopped 后切换；断线未确认不得声称停车成功 | mock，通过；实体急停待现场核验 |
| 循环误报 | Blockly → IR → API → 模拟器 → WebSocket → UI 实际输出1..101，共101行；常量false拒绝，反向更新警告，动态传感器条件受限额保护 | 本地通过 |
| 状态稳定 | RDK状态来自归一层 connection 字段；HTTP系统工具不再独立覆盖文案；程序状态另显 | 浏览器通过 |
| 数据来源 | SIM明确simulation，硬件缺失null；过期2秒；不继承离线模拟缓存 | 单测通过；未读取实体ToF |
| 3D | 模型有四轮、三关节、三LED、网格/坐标轴/障碍物/轨迹；示例执行位姿、关节、LED、6项传感器输出 | 本地模拟通过 |
| 打印协议 | run_id关联、seq去重、输出重放；浏览器mock重复print只显示1行；Agent有效/过期/未接入读数单测 | 协议mock通过；实体打印待验证 |
| 布局 | 1366×768、1920×1080文档无纵横溢出，Blockly有效高度>250px；视图切换/侧栏收起可用 | 截图已保存 |

截图：[1366×768 / 101行循环](v10_evidence/1366x768-loop.png)、[1920×1080 / 3D设备](v10_evidence/1920x1080-devices.png)、[假Agent在线时SIM](v10_evidence/mock-online-sim.png)。浏览器结果：`v10_evidence/browser-results.json`。

运行时默认1000次循环，可用后端/Agent环境变量 `ROBOT_MAX_LOOP_ITERATIONS` 设置（1～10000）；仍有10000步/120秒保护。此项是本地配置接口，没有改写真实Agent环境。

## 真实传感器证据和限制

详见 [传感器与接线说明](RBIDEPRO_V10_传感器与接线说明.md)。当前源代码 ToF 为 **VL53L1 API、F407 I²C2 PB10/PB11、左/右/后 XSHUT PE0/PE1/PE2**，与原始 VL53L0X/前左期资料存在差异。RDK没有持续采集解码链，本轮只提供驱动边界，默认“未接入”。没有通过LED/CAN成功推断ToF正常。

SIM采用后端同一几何状态计算传感器，Three.js仅可视化，这是为了保证Blockly读取值与显示一致。LiDAR为5Hz/36射线，深度为16×8平面近似；接触力是碰撞近似；三关节模型未对应实体机械臂标定。雷达、深度相机、力传感器均待实体安装/驱动验证。

## 便携与 V9.1

已检查用户指定 V9 `tools/export.ps1`：旧脚本只是复制已验证的旧EXE，不能生成V10。因此新增的导出脚本保留其 **App/RBIDEPRO.exe + App/_internal/web_dist** 布局，并使用本工程既有PyInstaller工具链从当前源码构建。

V9.1接管ZIP原样附带，并解压到 `Takeover_V91`。没有运行其脚本，也没有恢复V9的ssh-keyscan失败路径。用户需要接管时：先在现场隔离电机动力，启动V10并确认8000端口，阅读原工具说明，再由现场人员运行 `TAKEOVER_THIS_PC.cmd`；按工具原有指纹确认/STOPPED流程操作。

## 回滚

1. 关闭V10。保持旧V9包不变，重新打开原V9 `App/RBIDEPRO.exe`；不要同时占用8000端口。
2. 如后来由现场人员更改过控制电脑归属，使用原样保留的 `Takeover_V91/ROLLBACK_TO_PREVIOUS_PC.cmd`，旧电脑应在线。此步骤会影响Agent，必须现场授权。
3. 源码回滚以已确认的源码快照及 `git_before.txt` 为依据，只对照恢复本轮列出的文件；不要执行 git reset --hard/clean，避免损坏用户原有未提交工作。
4. 本轮没有硬件/固件/网络配置变更，因此无需为本轮回滚LED、CAN、STM32、OTA或Tailscale。

## 发布实测记录

- 便携目录：`F:\VSCode_Projects\01_Robot_Blockly\E\RBIDEPRO\release\RBIDEPRO_Anywhere_V10_Windows_x64_20261021_013440`
- 新 EXE：`F:\VSCode_Projects\01_Robot_Blockly\E\RBIDEPRO\release\RBIDEPRO_Anywhere_V10_Windows_x64_20261021_013440\App\RBIDEPRO.exe`
- 新 ZIP：`F:\VSCode_Projects\01_Robot_Blockly\E\RBIDEPRO\release\RBIDEPRO_Anywhere_V10_Windows_x64_20261021_013440.zip`
- EXE SHA256：`929600D394A0271BF83D5B271BF4A4B9EC377B579167AED03152A7929F7B6823`
- V9.1 原始 ZIP SHA256：`47B32C8A7F549C668F44074FCD6789AC10AE5556B7097099549A5EBFFC8F6F85`
- 新 EXE `--self-test`：退出码0。
- 新 EXE 隔离启动 `127.0.0.1:18081`：PASS，`/api/health` 返回 `10.0.0`。
- `_internal/web_dist` 所有文件与本轮 `frontend/dist` SHA256逐项一致，HTTP返回index字节完全一致。
- 新 EXE 实际运行SIM变量循环：WebSocket收到1..101，101行；实际RDK注册数0。
- 无头Edge打开新EXE页面，V10标识与WebGL场景可见，无页面异常；截图 `v10_evidence/portable-v10.png`。
- V9.1解压文件逐项与原ZIP内容完全一致；没有运行接管/回滚脚本。
- 6个受保护的LED/配置/OTA/systemd文件与预处理源码快照SHA256一致，见 `v10_evidence/protected-files.json`。未修改 `.env.example`；快照未提供可匹配副本，未计入哈希通过项。
- PyInstaller有可选 `tzdata` 隐藏导入提示；实际启动和自检已通过，本项目使用UTC时间戳，不依赖该可选包。
- 便携测试进程验证后已退出，仅关闭本轮启动的进程；旧V9和真实Agent没有被操作。

ZIP归档自身SHA256见同目录外置 `.sha256.txt` 文件（避免把归档自身哈希写进归档形成循环）。本地工程报告在归档后附上实际值。

归档完成后实测 ZIP SHA256：`DF6E94D316E6C23E6D2D5032E43B068F9D24B57BBEAC40D1111FDF9280E0E0E3`。
