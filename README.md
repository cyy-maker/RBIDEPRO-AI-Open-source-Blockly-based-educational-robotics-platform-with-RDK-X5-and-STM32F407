# RBIDEPRO — 华光智能教育机器人开发平台

**Blockly + FastAPI + RDK X5 + STM32F407**

Open-source educational robotics platform / 面向机器人教学与二次开发的系统参考。

## 项目简介 / Overview

RBIDEPRO 把图形化编程、仿真、实机通信、传感器与底盘控制组织为一个分层系统。学习者可以在 Blockly 中编写程序，在仿真环境中验证逻辑，随后通过 RDK X5 与 STM32F407 联调真实机器人。

RBIDEPRO combines visual programming, simulation, device communication, sensing and chassis control. Develop programs in Blockly, test them in simulation, then integrate them with the RDK X5 and STM32F407.

历史系统功能包括图形化运动程序、变量与输出、LED、UDP 通信、三路 ToF 和 IMX219 单目视频。具体功能以本仓库当前源码、配置与硬件为准。

The deployed system has included motion blocks, variables/output, LEDs, UDP, three ToF channels and IMX219 mono video. Actual availability depends on the current source, configuration and hardware.

## 系统结构 / Structure

```mermaid
flowchart TD
    UI[Blockly / React / TypeScript] <-->|HTTP and WebSocket| BE[Python / FastAPI]
    BE --> SIM[Simulation adapter]
    BE <-->|RobotIR / registration / telemetry| AG[RDK X5 Agent]
    AG <-->|SocketCAN| MCU[STM32F407]
    MCU --> MOTOR[Motor / chassis]
    MCU --> TOF[Three ToF channels]
    AG --> LED[LED / PWM]
    CAM[IMX219] --> VIEW[Capture / codec / viewer]
    VIEW -->|Video and health| UI
```

| Directory | Purpose / 用途 |
|---|---|
| `frontend/` | Blockly, React/TypeScript, UI and simulation / 上位机与图形化编程 |
| `backend/` | FastAPI, program validation, robot management and telemetry / 后端 |
| `rdk_agent/` | RDK Agent, protocol and hardware adapters / RDK实机程序 |
| `firmware/F407_Chassis/` | STM32 application, peripherals and drivers / 底盘固件 |
| `firmware/F407_CAN_Bootloader/` | Optional bootloader project, if present / 可选工程，使用前单独验证 |
| `deployment/reference/` | Historical runtime reference and recovery logic / 部署参考 |
| `docs/` | Architecture, source map and developer guides / 技术文档 |

## 开发入口 / Getting started

- [系统架构 / Architecture](docs/architecture.md)
- [开发环境与运行 / Development](docs/development.md)
- [通信协议 / Protocol](docs/protocol.md)
- [源代码导航 / Source inventory](docs/source-inventory.md)
- [验证与部署 / Verification](docs/verification.md)
- [贡献指南 / Contributing](CONTRIBUTING.md)
- [第三方组件说明 / Third-party notices](THIRD_PARTY_NOTICES.md)

先运行仿真模式，再进行断开电机动力的实机通信测试，最后才进行受控低速测试。此仓库提供源码，不是包含真实设备身份和现场网络配置的可直接克隆系统镜像。

Test simulation first, then communication with motor power physically disconnected, then controlled low-speed motion. This repository is a source release rather than a cloned device image.

## License / 许可证

参见仓库根目录 LICENSE（发布前确认授权）以及第三方代码各自的版权、许可声明。厂商 SDK、第三方素材和设备环境不自动受项目自身许可证覆盖。

See the root LICENSE, after rights review, and component-specific notices. Third-party software and assets retain their respective licenses.
