import { useEffect, useState, useSyncExternalStore } from 'react';
import type { RobotFeed } from '../services/robotFeed';

type AiSettings = {
  configured: boolean;
  model?: string;
};

async function readJson(response: Response) {
  const body = await response.json().catch(() => ({}));

  if (!response.ok) {
    const message =
      typeof body?.detail === 'string'
        ? body.detail
        : `请求失败：HTTP ${response.status}`;

    throw new Error(message);
  }

  return body;
}

export default function SystemToolsPanel({ feed, robotId }: { feed: RobotFeed; robotId: string }) {
  const robotStatus = useSyncExternalStore(feed.subscribe, feed.getSnapshot);
  const rdkOnline = feed.transportOnline && robotStatus?.connection?.online === true;
  const [apiKey, setApiKey] = useState('');
  const [aiConfigured, setAiConfigured] = useState(false);
  const [model, setModel] = useState('');
  const [aiBusy, setAiBusy] = useState(false);
  const [aiMessage, setAiMessage] = useState('');

  const [rdkIp, setRdkIp] = useState(() => localStorage.getItem('rbide.robot.ip.' + robotId) ?? '');
  useEffect(() => {setRdkIp(localStorage.getItem('rbide.robot.ip.' + robotId) ?? ''); setCameraOpen(false);}, [robotId]);
  const [rdkBusy, setRdkBusy] = useState(false);
  const [rdkMessage, setRdkMessage] = useState('');

  const [cameraOpen, setCameraOpen] = useState(false);
  const [faceEnabled, setFaceEnabled] = useState(false);
  const [faceBusy, setFaceBusy] = useState(false);

  const refreshAiStatus = async () => {
    try {
      const response = await fetch('/api/settings/ai');
      const data = (await readJson(response)) as AiSettings;
      setAiConfigured(Boolean(data.configured));
      setModel(data.model ?? '');
    } catch {
      setAiConfigured(false);
    }
  };

  const refreshRobotStatus = async () => feed.transportOnline && feed.getSnapshot()?.connection?.online === true;
  useEffect(() => { void refreshAiStatus(); }, []);

  const connectAi = async () => {
    const key = apiKey.trim();

    if (!key) {
      setAiMessage('请输入 DeepSeek API Key。');
      return;
    }

    setAiBusy(true);
    setAiMessage('');

    try {
      const response = await fetch('/api/settings/ai', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          api_key: key,
        }),
      });

      const data = (await readJson(response)) as AiSettings;

      setAiConfigured(Boolean(data.configured));
      setModel(data.model ?? '');
      setApiKey('');
      setAiMessage('AI 服务已连接，本次软件运行期间有效。');
    } catch (error) {
      setAiConfigured(false);
      setAiMessage(
        error instanceof Error ? error.message : 'AI 服务连接失败。'
      );
    } finally {
      setAiBusy(false);
    }
  };

  const disconnectAi = async () => {
    setAiBusy(true);

    try {
      await readJson(
        await fetch('/api/settings/ai/disconnect', {
          method: 'POST',
        })
      );

      setAiConfigured(false);
      setApiKey('');
      setAiMessage('AI 服务已断开。');
    } catch (error) {
      setAiMessage(
        error instanceof Error ? error.message : 'AI 服务断开失败。'
      );
    } finally {
      setAiBusy(false);
    }
  };

  const connectRdk = async () => {
    setRdkMessage("Multi4: use 10_IMPORT_ROBOT_PROFILE and 03_TAKEOVER_TO_THIS_PC.cmd to connect; manual IP here is for camera only.");
    return;

    const ip = rdkIp.trim();

    if (!ip) {
      setRdkMessage('请输入 RDK 当前 IP 地址。');
      return;
    }

    const ipv4 =
      /^(25[0-5]|2[0-4]\d|1?\d?\d)(\.(25[0-5]|2[0-4]\d|1?\d?\d)){3}$/;

    if (!ipv4.test(ip)) {
      setRdkMessage('RDK IP 格式不正确，例如：192.168.0.103');
      return;
    }

    setRdkBusy(true);
    setRdkMessage('正在连接 RDK...');

    try {
      const response = await fetch('/api/rdk/connect', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          rdk_ip: ip,
        }),
      });

      const data = await readJson(response);

      setRdkMessage(
        `已找到 RDK，正在连接 PC ${data.pc_ip ?? ''}...`
      );

      let connected = false;

      for (let i = 0; i < 15; i += 1) {
        await new Promise((resolve) =>
          window.setTimeout(resolve, 1000)
        );

        if (await refreshRobotStatus()) {
          connected = true;
          break;
        }
      }

      if (connected) {
        setRdkMessage(`RDK 已连接：${ip}`);
      } else {
        setRdkMessage(
          '已发送连接配置，但 Agent 暂未上线，请等待几秒后重试。'
        );
      }
    } catch (error) {
      setRdkMessage(
        error instanceof Error
          ? (error as Error).message
          : '无法连接 RDK。'
      );
    } finally {
      setRdkBusy(false);
    }
  };


  const refreshFaceStatus = async () => {
    const ip = rdkIp.trim();

    if (!rdkOnline || !ip) {
      setFaceEnabled(false);
      return;
    }

    try {
      const response = await fetch(
        `http://${ip}:8766/status`,
        { cache: 'no-store' }
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();

      setFaceEnabled(Boolean(data.enabled));
    } catch (error) {
      console.error('Face status failed:', error);
    }
  };

  const changeFaceEnabled = async () => {
    const ip = rdkIp.trim();

    if (!rdkOnline || !ip || faceBusy) {
      setRdkMessage('请先填写 RDK 当前 IP，再操作人脸检测。');
      return;
    }

    const nextEnabled = !faceEnabled;

    setFaceBusy(true);

    try {
      const response = await fetch(
        `http://${ip}:8766/face`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            enabled: nextEnabled,
          }),
        }
      );

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }

      const data = await response.json();

      setFaceEnabled(Boolean(data.enabled));
    } catch (error) {
      console.error('Face control failed:', error);
      await refreshFaceStatus();
    } finally {
      setFaceBusy(false);
    }
  };

  useEffect(() => {
    if (!rdkOnline || !rdkIp.trim()) {
      setFaceEnabled(false);
      return;
    }

    void refreshFaceStatus();

    const timer = window.setInterval(() => {
      void refreshFaceStatus();
    }, 3000);

    return () => window.clearInterval(timer);
  }, [rdkOnline, rdkIp]);

  return (
    <section className="system-tools-panel">
      <div className="system-tools-title">
        <h2>设备与 AI</h2>

        <div className="system-status-row">
          <span
            className={`system-status ${
              aiConfigured ? 'online' : 'offline'
            }`}
          >
            AI {aiConfigured ? '已连接' : '未连接'}
          </span>

          <span
            className={`system-status ${
              rdkOnline ? 'online' : 'offline'
            }`}
          >
            RDK {rdkOnline ? '在线' : '离线'}
          </span>
        </div>
      </div>

      <div className="system-tool-card">
        <div className="system-tool-heading">
          <strong>DeepSeek AI</strong>

          <span>
            {aiConfigured
              ? `已连接${model ? ` · ${model}` : ''}`
              : '当前使用本地规则分析'}
          </span>
        </div>

        <div className="ai-key-row">
          <input
            type="password"
            value={apiKey}
            autoComplete="off"
            spellCheck={false}
            placeholder="请输入 DeepSeek API Key"
            onChange={(event) => setApiKey(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                void connectAi();
              }
            }}
          />

          <button
            type="button"
            disabled={aiBusy}
            onClick={() => void connectAi()}
          >
            {aiBusy ? '连接中...' : '连接 AI'}
          </button>

          <button
            type="button"
            className="secondary"
            disabled={aiBusy || !aiConfigured}
            onClick={() => void disconnectAi()}
          >
            断开
          </button>
        </div>

        <div className="system-tool-note">
          API Key 仅保存在本次软件运行期间，不写入浏览器，也不会自动保存到项目文件。
        </div>

        {aiMessage && (
          <div className="system-tool-message">{aiMessage}</div>
        )}
      </div>

      <div className="system-tool-card">
        <div className="system-tool-heading">
          <strong>RDK X5</strong>

          <span>
            {rdkOnline ? '设备已在线' : '等待连接'}
          </span>
        </div>

        <div className="ai-key-row">
          <input
            type="text"
            value={rdkIp}
            autoComplete="off"
            spellCheck={false}
            placeholder="请输入 RDK IP，例如 192.168.0.103"
            onChange={(event) => {setRdkIp(event.target.value); localStorage.setItem('rbide.robot.ip.'+robotId, event.target.value);}}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                void connectRdk();
              }
            }}
          />

          <button
            type="button"
            disabled={rdkBusy}
            onClick={() => void connectRdk()}
          >
            {rdkBusy ? '连接中...' : '连接 RDK'}
          </button>
        </div>

        <div className="system-tool-note">
          填写 RDK 当前可达 IP（例如直连 192.168.127.10）；有线直连或 Tailscale 也可以，不要求同一 Wi-Fi。
        </div>

        {rdkMessage && (
          <div className="system-tool-message">{rdkMessage}</div>
        )}
      </div>

      <div className="system-tool-card">
        <div className="system-tool-heading">
          <strong>IMX219 单目 MIPI 相机</strong>

          <span>{rdkOnline ? 'RDK 已连接' : 'RDK 当前离线'}</span>
        </div>

        <div className="camera-actions">
          <button
            type="button"
            disabled={!rdkOnline}
            onClick={() => setCameraOpen((value) => !value)}
          >
            {cameraOpen ? '关闭相机窗口' : '打开相机'}
          </button>

          <button
            type="button"
            className={faceEnabled ? 'active-toggle' : 'secondary'}
            disabled={!rdkOnline || faceBusy}
            onClick={() => void changeFaceEnabled()}
          >
            人脸识别 {faceEnabled ? '开启' : '关闭'}
          </button>
        </div>

        {cameraOpen && (
          <div className="camera-window">
            <div className="camera-window-bar">
              <span>IMX219 实时画面</span>

              <button
                type="button"
                className="camera-close"
                onClick={() => setCameraOpen(false)}
              >
                ×
              </button>
            </div>

            <div className="camera-preview-live">
              {rdkOnline && rdkIp.trim() ? (
                <iframe
                  className="camera-live-frame"
                  src={`http://${rdkIp.trim()}:8000`}
                  title="IMX219 实时画面"
                  allow="autoplay; fullscreen"
                />
              ) : (
                <div className="camera-preview-placeholder">
                  <strong>{rdkOnline ? '尚未指定摄像头 IP' : '机器人当前未连接'}</strong>
                  <span>请在 RDK X5 区填写当前 IP，保持实时视频和人脸检测共用一套 IMX219 图像输入。</span>
                </div>
              )}
            </div>

            <div className="camera-footer">
              <span>
                人脸识别：
                {faceEnabled ? '已开启' : '未开启'}
              </span>

              <span>
                视频状态：
                {rdkOnline ? '等待视频流' : '设备离线'}
              </span>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}

