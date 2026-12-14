# 通信协议 / Communication contracts

本页依据已核对的 `firmware/F407_Chassis/Core/Src/app_can.c` 与 `rdk_agent/robot/tof_compat.py` 编写。对任何不同固件版本，应重新对照源代码、编译配置和实际抓包。

## 1. 上位机与 RDK / Host and Agent

后端设备入口为 `/ws/device/{robot_id}`。RDK Agent 使用运行配置构建 WebSocket URL，先注册设备，再按程序、心跳和遥测协议交换数据。浏览器使用另一条机器人订阅连接及 HTTP API。修改消息结构时同步维护前端类型、后端模型、Agent 协议和测试。

The device WebSocket handles registration and device messages. Browser event subscriptions and HTTP calls are separate. Update all endpoints when changing the schema.

## 2. CAN 数据帧 / CAN frames

历史应用使用经典 CAN 标准帧，通信速率 500 kbit/s。以下是应用层协议，不是电气接线规范。

| ID | Direction | Function / 功能 |
|---|---|---|
| `0x100` / `0x101` | Request / reply | Ping and chassis reply / 链路测试 |
| `0x110` / `0x111` | Request / reply | I2C discovery/status / 外设查询 |
| `0x120` / `0x121` | Request / reply | Motor driver status / 驱动状态 |
| `0x130` | STM32 → RDK | ToF ranges / 测距数据 |
| `0x131` | STM32 → RDK | ToF diagnostics / 诊断 |
| `0x200` | RDK → STM32 | Four signed 16-bit big-endian PWM commands / PWM请求 |
| `0x201` | RDK → STM32 | Four signed 16-bit big-endian speed requests / 速度请求 |
| `0x202` | RDK → STM32 | Stop request / 停止请求 |

运动命令的数值缩放、轮序和限制以实际 `app_motor_uart.c` 与 RDK 底盘代码为准，不要直接根据本表向实机发送命令。测试时断开动力。

### `0x130`: ToF range telemetry (8 bytes)

Historical transmission period: 100 ms. Wire layout: `>HHHBB`.

| Bytes | Type | Meaning |
|---|---|---|
| 0–1 | uint16, big endian | Left distance, mm / 左 |
| 2–3 | uint16, big endian | Right distance, mm / 右 |
| 4–5 | uint16, big endian | Rear distance, mm / 后 |
| 6 | bit mask | bit0=left, bit1=right, bit2=rear; 1 means valid |
| 7 | uint8 | Sequence / 序号 |

RDK 解码器先检查帧长和掩码，再根据有效性与量程判断，将有效毫米值转换为米。掩码为 `0x05` 表示左、后有效，不代表右侧通信必然故障。只有结合诊断、连续数据、数据新鲜度及真实目标，才能判断传感器状态。

### `0x131`: ToF diagnostics (8 bytes)

Historical transmission period: 500 ms.

| Byte | Meaning / 含义 |
|---|---|
| 0 | I2C presence mask / I2C 存在掩码 |
| 1–2 | Left init status and failure stage / 左初始化和失败阶段 |
| 3–4 | Right init status and failure stage / 右 |
| 5–6 | Rear init status and failure stage / 后 |
| 7 | Diagnostic sequence / 诊断序号 |

历史解码逻辑中初始化状态 0 表示成功。I2C 存在掩码的位定义以 `app_i2c_probe` 和 `app_tof` 代码为准，不要将其与 `0x130` 的测距有效位混用。

## 3. 协议扩展 / Extension checklist

- Define IDs, payload length, endian order, units, bounds and error semantics.
- Add producer and decoder together; validate DLC and unexpected IDs.
- Add tests for missing frames, invalid ranges, sequence rollover and stale state.
- Test in simulation and receive-only / motor-power-off conditions before motion.

定义新协议时同时考虑 ID、长度、字节序、量纲、上下限与错误状态；增加编码、解码和回归测试。不要以单次成功通信代替持续验证。
