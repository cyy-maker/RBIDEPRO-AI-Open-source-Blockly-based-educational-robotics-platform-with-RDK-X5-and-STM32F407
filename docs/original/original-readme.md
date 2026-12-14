# 华光智能机器人 Blockly

V0.6 支持 Windows PC 运行前端和 FastAPI，RDK X5 只运行轻量 `rdk_agent`。实体 RDK 当前只执行 `VirtualChassis`，不会控制真实电机。

## Windows PC 启动

```powershell
cd D:\RBIDEPRO\backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

另开一个 PowerShell：

```powershell
cd D:\RBIDEPRO\frontend
npm run dev
```

浏览器打开：

```text
http://127.0.0.1:5173
```

RDK Agent 连接地址示例：

```text
ws://192.168.0.101:8000/ws/device/robot_01
```

`192.168.0.101` 只写在 RDK 配置中，不写死在源码里。
