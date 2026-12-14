import { useEffect, useState } from 'react';

type Status = 'pass' | 'fail' | 'pending';
type AcceptanceCheck = { key: string; label: string; state: Status; detail: string };
type AcceptanceReport = {
  revision: string; checked_at: string; rdk_ip: string;
  checks: AcceptanceCheck[];
  summary: { pass: number; fail: number; pending: number };
  camera?: { frames?: number; frames_delta?: number; age_seconds?: number };
  face?: { enabled?: boolean; filter?: boolean };
  wheel?: {
    status?: string; source?: string;
    command_pwm?: (number | null)[];
    command_rpm_estimate?: (number | null)[];
    rpm?: number[] | null;
    command_fk_estimate?: Record<string, number> | null;
    real_fk?: Record<string, number> | null;
  };
  note: string;
};

const text: Record<Status,string> = { pass: '通过', fail: '异常', pending: '待验收' };
const textColor: Record<Status,string> = { pass: '#137b55', fail: '#b84242', pending: '#b17b21' };
const readable = (number: number | null | undefined, digits = 2) =>
  typeof number === 'number' && Number.isFinite(number) ? number.toFixed(digits) : '--';

export default function AcceptancePanel({ robotId }: { robotId: string }) {
  const [ip, setIp] = useState(() => localStorage.getItem('rbide.robot.ip.' + robotId) ?? '');
  useEffect(() => { setIp(localStorage.getItem('rbide.robot.ip.' + robotId) ?? ''); setReport(null); }, [robotId]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [report, setReport] = useState<AcceptanceReport | null>(null);
  const [showVideo, setShowVideo] = useState(false);
  const [cameraSeen, setCameraSeen] = useState(false);
  const [faceBoxesSeen, setFaceBoxesSeen] = useState(false);
  const [udpRealReceived, setUdpRealReceived] = useState(false);

  const check = async () => {
    setBusy(true); setError('');
    try {
      const res = await fetch(`/api/diagnostics/acceptance?rdk_ip=${encodeURIComponent(ip.trim())}&robot_id=${encodeURIComponent(robotId)}`,
                              { cache: 'no-store' });
      const obj = await res.json();
      if (!res.ok) throw new Error(typeof obj.detail === 'string' ? obj.detail : `HTTP ${res.status}`);
      if (obj.revision !== 'RBIDEPRO_ACCEPTANCE_V1' || !Array.isArray(obj.checks)) {
        throw new Error('当前启动的是旧版本后端，关闭旧 EXE 后从新安装包启动。');
      }
      setReport(obj as AcceptanceReport);
    } catch (e) {
      setReport(null);
      setError(e instanceof Error ? e.message : '验收接口请求失败，请检查软件后端。');
    } finally { setBusy(false); }
  };
  const saveReport = () => {
    if (!report) return;
    const data = { ...report, human_checked: {
      live_video_visually_confirmed:cameraSeen,
      face_boxes_and_toggle_confirmed:faceBoxesSeen,
      udp_actual_received_confirmed:udpRealReceived,
    },
      statement: '人工勾选由现场操作者确认；未勾选项不属于实际验收通过。' };
    const blob = new Blob([JSON.stringify(data,null,2)],{type:'application/json;charset=utf-8'});
    const url=URL.createObjectURL(blob);
    const a=document.createElement('a');
    a.href=url;
    a.download=`RBIDEPRO_现场验收_${new Date().toISOString().slice(0,10)}.json`;
    document.body.appendChild(a); a.click();a.remove();
    window.setTimeout(()=>URL.revokeObjectURL(url),200);
  };
  const ipGood = /^(?:\d{1,3}\.){3}\d{1,3}$/.test(ip.trim());
  const video = `http://${ip.trim()}:8000/`;
  const count=report?.summary;
  return <section data-testid="rbide-acceptance-panel" style={{padding:'0.6rem 0.2rem',lineHeight:1.5}}>
    <p className="muted">只读自检：不执行运动、不更改人脸开关、不发 UDP，也不刷写 F407。</p>
    <div style={{display:'flex',gap:'0.4rem',flexWrap:'wrap',alignItems:'center'}}>
      <label htmlFor="acceptance-rdk-ip">RDK IP</label>
      <input id="acceptance-rdk-ip" aria-label="验收 RDK IP" value={ip} onChange={e=>{
        setIp(e.target.value);localStorage.setItem('rbide.robot.ip.' + robotId, e.target.value);setReport(null);setError('');setCameraSeen(false);setFaceBoxesSeen(false);setUdpRealReceived(false);setShowVideo(false);
      }} style={{minWidth:'9rem',maxWidth:'11.5rem',flex:'1'}}/>
      <button disabled={busy || !ipGood} type="button" onClick={()=>void check()}>{busy?'正在检查…':'一键检查'}</button>
    </div>
    {error && <p style={{color:'#c94b4b'}} role="alert">{error}</p>}
    {count && <div style={{marginTop:'0.6rem'}}>
      <strong>自动检查：{count.pass} 通过 · {count.fail} 异常 · {count.pending} 待验收</strong>
      <p className="muted">检查时间 {new Date(report!.checked_at).toLocaleString('zh-CN')}。自动检测不代表所有硬件已实测。</p>
      <div style={{display:'grid',gap:'0.4rem'}}>
        {report!.checks.map(c=><div key={c.key} style={{padding:'0.45rem 0.55rem',border:'1px solid #8c9ca355',borderRadius:'0.4rem'}}>
          <strong>{c.label}</strong> <span style={{color:textColor[c.state],fontWeight:700}}>· {text[c.state]}</span>
          <div className="muted" style={{fontSize:'0.85rem'}}>{c.detail}</div>
        </div>)}
      </div>
      {report!.wheel && <details style={{marginTop:'0.55rem'}}>
        <summary>轮速 / FK 数据详情（严禁混淆实测与估算）</summary>
        <p>CAN 下发 PWM：{report!.wheel.command_pwm?.map(v=>readable(v,0)).join(' / ') || '--'}</p>
        <p>估算 RPM：{report!.wheel.command_rpm_estimate?.map(v=>readable(v)).join(' / ') || '--'}</p>
        <p>编码器实际 RPM：{report!.wheel.rpm?.map(v=>readable(v)).join(' / ') || '--'}</p>
        <p>估算 FK：{report!.wheel.command_fk_estimate ? JSON.stringify(report!.wheel.command_fk_estimate) : '--'}</p>
        <p>实测 FK：{report!.wheel.real_fk ? JSON.stringify(report!.wheel.real_fk) : '--'}</p>
      </details>}
    </div>}
    <div style={{marginTop:'0.75rem',display:'flex',gap:'0.5rem',flexWrap:'wrap'}}>
      <button type="button" disabled={!ipGood} onClick={()=>setShowVideo(v=>!v)}>
        {showVideo?'收起现场视频':'在软件内观看 IMX219'}
      </button>
      {report && <button type="button" className="secondary" onClick={saveReport}>保存验收报告 JSON</button>}
    </div>
    {showVideo && ipGood && <div style={{marginTop:'0.5rem'}}>
      <iframe title="IMX219 验收现场视频" src={video}
              style={{width:'100%',minHeight:'200px',background:'#101a20',border:'1px solid #71808a66'}}/>
      <p className="muted">视频来自 RDK 本机 8000 服务。若画面黑屏，请先查看上面的自动检查。</p>
    </div>}
    <div style={{marginTop:'0.6rem'}}>
      <strong>人工验收（必须实际观察后勾选）</strong>
      <label style={{display:'block',margin:'0.35rem 0'}}><input type="checkbox" checked={cameraSeen} onChange={e=>setCameraSeen(e.target.checked)}/> IMX219 视频画面连续、方向正确</label>
      <label style={{display:'block',margin:'0.35rem 0'}}><input type="checkbox" checked={faceBoxesSeen} onChange={e=>setFaceBoxesSeen(e.target.checked)}/> 已在「设备与 AI」开启人脸检测并看到人脸框，关闭后视频不断流</label>
      <label style={{display:'block',margin:'0.35rem 0'}}><input type="checkbox" checked={udpRealReceived} onChange={e=>setUdpRealReceived(e.target.checked)}/> UDP 积木发送后软件实收计数增加（非仅端口监听）</label>
      <p className="muted">没有 F407 / 电机 / ToF 时，轮速真实 RPM、实测 FK、ToF 和运动功能保持「待验收」；不会虚构通过。</p>
    </div>
  </section>;
}
