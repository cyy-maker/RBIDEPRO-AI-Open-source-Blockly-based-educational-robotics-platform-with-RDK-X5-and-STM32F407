# RDK X5 Agent 手工运行

本目录只运行轻量 RDK Agent，用来验证 Windows FastAPI 与实体 RDK X5 之间的 Wi-Fi Robot IR 链路。当前仍然只执行 `VirtualChassis`，不会控制 CAN、STM32 或真实电机。

Windows 端先启动 FastAPI，必须监听局域网地址：

```powershell
cd D:\RBIDEPRO\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

复制 Agent 到 RDK：

```powershell
scp -r D:\RBIDEPRO\rdk_agent sunrise@192.168.0.103:/home/sunrise/hg-robot/
```

RDK 端安装依赖：

```bash
cd ~/hg-robot/rdk_agent
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements.txt
```

配置 Windows FastAPI 地址：

```bash
cp .env.example .env
nano .env
```

确认内容：

```env
ROBOT_ID=robot_01
SERVER_HOST=192.168.0.101
SERVER_PORT=8000
AGENT_RECONNECT_SECONDS=2
HEARTBEAT_SECONDS=5
```

启动：

```bash
python main.py
```

期望看到：

```text
RDK Agent starting
Robot ID: robot_01
Connecting to 192.168.0.101:8000
Connected
Registered robot_01
```

断开 Windows FastAPI 或 Wi-Fi 时，Agent 会立即让 `VirtualChassis` 停止，并约每 2 秒重连。当前不配置 systemd，真实链路验收后再做开机启动。
