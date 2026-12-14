# 验证与部署 / Verification and deployment

## Software / 软件

- Verify Python dependencies, syntax, API, actual tests and backend startup.
- Verify Node dependencies, frontend build, simulation and user interaction.
- Run project tests, including protocol, UDP, resets, sensor validity and regressions that are present in the selected source tree.
- Verify STM32 compilation with its actual target configuration.

源码整理器只执行静态 Python 解析和发布前检查，不代表测试、依赖安装、编译或实机均已通过。

## Hardware bring-up / 实机联调

1. Stop all programs and physically disconnect motor power. Keep logic/sensors powered when needed.
2. Verify the device identity and Ethernet/Wi-Fi connections. Verify both directions of communication before changing the controller address.
3. Check Agent registration from the backend, not just `systemctl is-active`.
4. Verify camera health using increasing frame counters and actual image output; avoid competing mono/stereo services.
5. Verify CAN state, actual telemetry and sensor diagnostics. Do not confuse an out-of-range target with a dead sensor.
6. Confirm LED behavior, ToF state, Blockly print/variables and other relevant functions.
7. Only after the previous stages, perform a short controlled low-speed motion test with safe space and emergency-stop access.

## Multi-device / 多设备

每张系统卡需要独立主机身份、SSH 密钥和网络配置。不要在公开仓库发布复制出来的私有系统镜像、网络凭据或现场设备清单。每次接管时动态确定 PC 的可达地址，记录实际验收结果。

## Known runtime considerations / 历史部署注意事项

- A read-only IP scan must not fail just because a camera is not ready.
- An HTTP 503 from the camera service can be a readiness or pipeline issue; inspect real health and service logs.
- An active Agent without backend registration requires checking the real network route, firewall, WebSocket handshake and logs.
- Startup CAN warning states, bus errors and ToF range-validity masks are distinct diagnostic signals.
- Runtime references in this repository require target-specific review before use.
