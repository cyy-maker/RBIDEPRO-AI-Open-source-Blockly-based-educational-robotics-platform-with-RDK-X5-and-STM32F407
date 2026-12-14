# 开发指南 / Development guide

## 1. 开发环境 / Environment

建议安装 Git、VS Code、Python 3、Node.js；实际依赖版本以当前 `requirements.txt`、`pyproject.toml`、`package.json`、`package-lock.json` 为准。STM32 使用工程自带的 CMake/CubeMX/Keil 配置及对应 ARM 工具链。RDK X5 的 OS、相机 SDK 与硬件权限需匹配具体设备。

Use the actual project manifests and lockfiles rather than guessing versions from old installers. The commands below describe the previously inspected Vite/FastAPI layout; confirm them against the current repository.

## 2. 上位机开发 / Host development

Windows PowerShell, from the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

另开一个终端：

```powershell
cd frontend
npm ci
npm run dev
```

如果没有 lockfile，先检查 `package.json`，按实际项目约定安装依赖。开发服务器历史配置使用 Vite 5173，HTTP 与 WebSocket 代理到本机 8000。先验证 SIM，开发时后端绑定 loopback 即可；联调实机才在受控 LAN 中使用可达的监听地址与最小防火墙范围。

正式静态前端可执行 `npm run build`。历史后端通过 `RBIDE_WEB_DIST` 或 `backend/app/static` 提供 Vite 构建结果。源代码仓库不保留旧的静态打包副本；可在启动后端前设置：

```powershell
# From repository root, after a successful frontend build:
$env:RBIDE_WEB_DIST = (Resolve-Path '.\frontend\dist').Path
```

再根据当前后端配置运行。`backend/launcher.py` 及 `.spec` 文件如存在，可用于研究 Windows 打包。发布二进制之前应独立核验核心 EXE 与运行环境。

## 3. RDK Agent / Edge development

在 RDK 上准备匹配依赖的 Python 环境。从 `rdk_agent/.env.example` 复制生成本地 `.env`，按目标设备配置 `ROBOT_ID`、当前控制端 `SERVER_HOST`、`SERVER_PORT`，先使用 `CHASSIS_MODE=virtual`。确认通信和安全条件后再配置实际 CAN 接口和底盘。

The example starts in virtual mode deliberately. Do not commit live `.env` files, Wi-Fi credentials, host keys or device IDs. Do not use real motion during network troubleshooting.

```bash
cd rdk_agent
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
# Configure your own development environment before starting.
python main.py
```

历史部署参考位于 `deployment/reference/`；它与实机 systemd 服务、vendor SDK 和版本相关，不能当成通用一键安装器。

## 4. STM32 固件 / Firmware

保留 `Core/`、`Drivers/`、启动文件、链接脚本、构建工程和厂商版权。若当前项目有 CMake Presets，可在安装匹配的 ARM GCC/Ninja/CMake 后执行：

```text
cmake --list-presets
cmake --preset Debug
cmake --build --preset Debug
```

`Debug` 是历史工程中的 preset 名称；以当前 `CMakePresets.json` 为准。若当前工程使用 Keil 或 CubeMX，应从自身项目文件打开。不要更换芯片、时钟、引脚或 Bootloader 逻辑来强行通过构建。烧录之前另行验证硬件版本与固件目标。

## 5. 新功能开发 / Adding a feature

1. 定义行为、参数、单位、协议和异常状态。 / Define behavior, parameters, units and error states.
2. 扩展 Blockly 块定义、工具箱和生成器。 / Extend definitions, toolbox and generator.
3. 同步 RobotIR、后端校验和仿真执行。 / Update RobotIR, validation and simulation.
4. 实现 RDK Agent 与固件能力（如需要）。 / Implement Agent and firmware support if required.
5. 编写有效单元与集成测试。 / Add useful unit and integration tests.
6. 仿真→断动力通信→受控低速运动。 / Simulation, communication-only testing, then controlled motion.

## 6. 维护注释 / Comment conventions

关键接口使用简洁中英文注释，说明设计原因、单位、协议、硬件边界、并发约束与失败处理。避免逐行复述代码；保留厂家版权、CubeMX 用户代码区、生成标记与实际协议约束。未确认语义的历史注释不要批量删除。

Explain why constraints exist, including units, hardware boundaries, concurrency and failure behavior. Preserve licensing and generated-code markers. Do not blindly remove comments from unfamiliar code.
