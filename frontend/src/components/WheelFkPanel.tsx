import type { WheelFeedback } from '../types/ui';

const names = ['M1 左前', 'M2 右前', 'M3 左后', 'M4 右后'];
const show = (n: number | null | undefined, digits = 2) =>
  typeof n === 'number' && Number.isFinite(n) ? n.toFixed(digits) : '--';
const texts: Record<string,string> = {
  not_connected:'尚未连接真实机器人', offline:'RDK 离线', no_can:'CAN 设备未连接',
  no_frames:'正在等待底盘控制帧', stale:'最近控制数据已超时',
  command_only:'已读取 CAN 0x200 控制帧；编码器实测尚未送达 RDK',
  encoder_unscaled:'已读取经确认的编码器帧；缺少计数标定',
  encoder_rpm:'实测轮速已可用；缺少几何参数',
  encoder_fk:'实测轮速与 FK 已可用',
};
type Motion = { vx?: number, vy?: number, wz?: number };
export default function WheelFkPanel({data, offline, motion, programState}: {
  data?: WheelFeedback | null, offline:boolean, motion?:Motion, programState?:string
}) {
  const status = offline ? 'offline' : (data?.status ?? 'not_connected');
  const cmd = !offline ? data?.command_pwm : null;
  const predicted = !offline ? data?.command_rpm_estimate : null;
  const feedback = !offline && data?.valid ? data.rpm : null;
  const measured = !offline && data?.valid ? data?.fk : null;
  const predictedFk = !offline ? data?.command_fk_estimate : null;
  const moving = !offline && programState === 'running';
  return <details open data-testid="wheel-fk-panel">
    <summary>四轮轮速 / FK 速度（无需刷 F407）</summary>
    <p className="muted">{texts[status] || status}。接收到的 0x200 是下发的 PWM 指令，不是编码器实测转速。</p>
    <p><strong>四轮实际下发控制值</strong> · CAN 0x200 / PWM -1000～1000</p>
    <div className="sensor-grid">
      {names.map((name,i)=><div key={name}><span>{name}</span><b>{show(cmd?.[i],0)}</b></div>)}
    </div>
    <p><strong>四轮预测转速</strong> · RPM（需要现场标定 PWM→RPM，仅供估算）</p>
    <div className="sensor-grid">
      {names.map((name,i)=><div key={name}><span>{name}</span><b>{show(predicted?.[i])}</b></div>)}
    </div>
    <p><strong>四轮编码器实测转速</strong> · RPM（当前固件未证明有轮速上报，未收到则 --）</p>
    <div className="sensor-grid">
      {names.map((name,i)=><div key={name}><span>{name}</span><b>{show(feedback?.[i])}</b></div>)}
    </div>
    <p><strong>FK 正运动学</strong> · 基于预测转速；非真实里程计</p>
    <div className="sensor-grid">
      <div><span>前后 Vx · m/s</span><b>{show(predictedFk?.vx_mps,3)}</b></div>
      <div><span>横移 Vy · m/s</span><b>{show(predictedFk?.vy_mps,3)}</b></div>
      <div><span>旋转 ωz · rad/s</span><b>{show(predictedFk?.wz_radps,3)}</b></div>
      <div><span>合速度 · m/s</span><b>{show(predictedFk?.speed_mps,3)}</b></div>
    </div>
    {measured && <p className="muted">实际编码器 FK：Vx={show(measured.vx_mps,3)} m/s · Vy={show(measured.vy_mps,3)} m/s · ωz={show(measured.wz_radps,3)} rad/s · 合速度={show(measured.speed_mps,3)} m/s</p>}
    <p><strong>现有控制器速度估计</strong> · 运动指令推算，非编码器 FK</p>
    <div className="sensor-grid">
      <div><span>世界坐标 Vx · m/s</span><b>{moving?show(motion?.vx,3):'--'}</b></div>
      <div><span>世界坐标 Vy · m/s</span><b>{moving?show(motion?.vy,3):'--'}</b></div>
      <div><span>指令角速度 · °/s</span><b>{moving?show(motion?.wz,2):'--'}</b></div>
      <div><span>平面合速度 · m/s</span><b>{moving?show(Math.hypot(motion?.vx ?? 0,motion?.vy ?? 0),3):'--'}</b></div>
    </div>
    <p className="muted">CAN 0x200 观察帧：{data?.command_rx_count ?? 0}；控制帧年龄：{show(data?.command_age_seconds)} s；编码器帧：{data?.rx_count ?? 0}。数据超过 0.8 s 会显示 --。</p>
    <p className="muted">标定：WHEEL_EST_RPM_AT_1000_PWM、WHEEL_RADIUS_M、WHEEL_HALF_LENGTH_M、WHEEL_HALF_WIDTH_M。未标定时仅显示真实下发的 PWM；无需改 F407。</p>
  </details>;
}
