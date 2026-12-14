# 系统架构 / System architecture

## 1. 设计目标 / Design goals

将图形化编程、机器人程序表示、仿真执行、实际硬件控制分层，避免将用户界面与电机驱动直接耦合。前端和后端通过明确的接口交换程序与状态，RDK Agent 将上位机指令映射到实机能力。STM32 负责底盘外设与实时通信。

Separate the visual UI, program representation, simulation, edge-device integration and embedded control. Keep interface contracts explicit so each layer can be extended and tested independently.

## 2. 模块与数据流 / Modules and data flow

```mermaid
flowchart TD
    B[Blockly workspace] --> G[RobotIR generator]
    G --> V[FastAPI program validator]
    V --> M[Robot manager]
    M --> S[SIM adapter]
    M <-->|Device WebSocket| R[RDK Agent]
    R --> P[Program runtime]
    P <-->|Classic CAN / SocketCAN| F[STM32F407]
    F --> U[Motor UART / chassis]
    F --> T[ToF devices]
    R --> L[PWM LED controller]
    R --> N[UDP transport]
    S --> E[Telemetry and events]
    R --> E
    E --> UI[Blockly UI / Monitor]
    C[IMX219] --> H[Native camera / codec / viewer]
    H -->|HTTP video / health| UI
    I[Ethernet inventory] --> W[Host discovery and connection tools]
```

### Host UI / 上位机

`frontend/src/blockly/` 负责积木定义、工具箱、程序生成及工作区相关功能。`frontend/src/types/ir.ts` 与后端模型之间的字段需要保持一致。UI 使用后端状态，而不能仅依据前端按钮推断真实设备是否在线。

### Backend / 后端

`backend/app/main.py` 定义 HTTP 与 WebSocket 接口；`models/ir.py` 描述程序，`validator/` 进行校验，`robot/` 管理机器人与实机适配器，`simulator/` 提供独立的仿真路径。网络与状态模块需处理注册、断线、停止、数据过期等情况。

### RDK Agent / 边缘计算

`rdk_agent/config.py` 读取本地运行配置；`main.py` 负责连接、注册、心跳和重连；`robot/` 包含 CAN 底盘、LED、传感器、UDP 及程序执行相关逻辑。硬件连接不能使用硬编码的 DHCP 地址。服务处于 active 也不等同于后端收到注册。

### STM32 / 底盘

`firmware/F407_Chassis/Core/Src/` 包含应用入口、CAN、ToF、电机 UART 和外设初始化代码。`Core/Inc/`、`Drivers/`、链接脚本与构建配置共同决定固件行为。独立 Bootloader 若存在，应按单独项目评审，不应未经验证直接烧录。

## 3. 历史部署基线 / Historical deployment baseline

以下参数来自此前已审阅的项目源码及部署工具，不代表所有硬件版本均使用同一配置。

| Item | Example baseline |
|---|---|
| Host backend | TCP 8000, HTTP + WebSocket |
| Frontend dev server | TCP 5173 (Vite) |
| RDK camera | RDK TCP 8000, `/health` |
| PC direct Ethernet | `192.168.127.100/24` |
| RDK direct Ethernet | `192.168.127.10/24` |
| Read-only inventory | RDK TCP 18991, `/status` |
| Chassis CAN | `can0`, 500 kbit/s |
| ToF telemetry / diagnostics | Standard CAN IDs `0x130`, `0x131` |
| Edge board | RDK X5 |
| MCU | STM32F407 |
| Video | IMX219 mono, native capture/codec/viewer in the historical runtime |

PC 的 8000 与 RDK 的 8000 是不同主机上的不同服务。直连网线用于识别设备及 SSH，Wi-Fi 地址由实际网络动态分配。连接前应验证 PC→RDK、RDK→PC 两个方向，再写 Agent 的控制端地址。避免复用设备身份或公开现场凭据。

The identical port number on different hosts does not imply the same service. Resolve the current IP addresses, verify both directions, and keep device-specific configuration outside the public repository.

## 4. 实机安全边界 / Hardware boundary

仿真与实机的运行状态应隔离。实机断线和停止逻辑必须有明确行为；运动控制改动需独立验证。相机健康使用真实增长的帧计数核验；ToF 通信状态与瞬时测距有效性分开处理。

Keep simulation and hardware state separate. Verify disconnection and stop behavior. Camera health requires advancing frames, and missing range targets are distinct from failed sensor communication.
