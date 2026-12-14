import { useEffect, useState } from 'react';

type Snapshot = {
  listening: boolean;
  port: number;
  received_count: number;
  dropped_count: number;
  ipv4_candidates: string[];
  error: string | null;
  last_received: { text: string; source_ip: string; source_port: number } | null;
};

export default function NetworkUdpStatus() {
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let stopped = false;
    const query = async () => {
      try {
        const r = await fetch('/api/network/udp/status', { cache: 'no-store' });
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const snapshot = await r.json() as Snapshot;
        if (!stopped) { setData(snapshot); setError(null); }
      } catch (e) { if (!stopped) setError(String(e)); }
    };
    void query();
    const timer = window.setInterval(() => { void query(); }, 2000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, []);
  return <section aria-label="真实 UDP 接收状态" style={{ padding: '8px 0' }}>
    <strong>UDP 实际收包状态（本电脑）</strong>
    <p>{error ? `状态查询失败：${error}` : !data ? '检测中…' :
      data.listening ? `接收端口 ${data.port} · 实收 ${data.received_count} 条 · 拒收 ${data.dropped_count} 条` :
        `监听失败：${data.error ?? '端口不可用'}`}</p>
    {data && <p>本机 IPv4 候选：{data.ipv4_candidates.join(' / ') || '请运行 ipconfig 查询当前热点或有线网 IP'}。
      RDK 的 UDP 发送积木目标 IP 要填<strong>接收电脑的当前 IP</strong>，端口填 {data.port}。</p>}
    {data?.last_received && <p>最近实收：{data.last_received.source_ip}:{data.last_received.source_port} → {data.last_received.text}</p>}
    <small>“UDP 已发送”仅说明 RDK 发起发送；这里的“实收”才表明数据到达本电脑。收到的数据只作为文本显示，不会被执行。</small>
  </section>;
}
