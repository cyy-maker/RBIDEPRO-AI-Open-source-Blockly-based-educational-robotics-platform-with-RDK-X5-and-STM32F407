import type { Analysis, RuntimeAnalysis } from '../types/ui';

const labels = { info: '提示', warning: '警告', error: '错误', critical: '严重' };
export default function AssistantPanel({ result, runtime, runtimeBusy, busy, locate }: { result: Analysis | null; runtime: RuntimeAnalysis | null; runtimeBusy: boolean; busy: boolean; locate: (id: string) => void }) {
  return <aside className="assistant-panel panel">
    <div className="section-heading"><h2><span className="mentor-icon">✦</span> AI 机器人导师</h2><span className="small-badge">安全先行</span></div>
    <div className="assistant-body" aria-live="polite">
      {!result ? <div className="assistant-empty"><div className="mentor-large">✦</div><h3>{busy ? '正在检查程序…' : '程序尚未检查'}</h3><p>搭好积木后，点击“AI检查程序”。<br />一起检查运动逻辑和安全问题。</p><div className="tip">小提示：从“当程序开始”积木出发，按顺序连接动作。</div></div> : <section className="assistant-section">
        <div className={`analysis-summary ${result.status}`}><strong>【安全检查】{result.issues.some(issue => issue.severity === 'error' || issue.severity === 'critical') ? '未通过' : '通过'}</strong><p>{result.summary}</p><span className="source-line">【AI建议】{result.source === 'deepseek' ? 'AI分析完成' : '当前为本地规则分析'}</span></div>
        {result.issues.map((issue, index) => <article className={`issue ${issue.severity}`} key={`${issue.block_id}-${index}`}>
          <span className="severity">{labels[issue.severity]}</span><h3>{issue.message}</h3>
          {issue.reason && <p><b>原因：</b>{issue.reason}</p>}{issue.suggestion && <p><b>建议：</b>{issue.suggestion}</p>}
          {issue.block_id && <button className="text-button" onClick={() => locate(issue.block_id!)}>定位积木 ↗</button>}
        </article>)}
      </section>}
      <section className="assistant-section runtime-section">
        <h3>【运行分析】</h3>
        {!runtime && <p className="muted">{runtimeBusy ? '检测到运行事件，正在分析...' : '尚无运行分析'}</p>}
        {runtime && <>
          <div className={`analysis-summary ${runtime.status === 'normal' ? 'ok' : runtime.status}`}><strong>{runtime.summary}</strong><span className="source-line">{runtime.source === 'deepseek' ? 'AI运行诊断完成' : '当前为本地运行诊断'}</span></div>
          {runtime.diagnosis.map((item, index) => <article className={`issue ${item.severity}`} key={`${runtime.run_id}-${index}`}>
            <span className="severity">{labels[item.severity]}</span><h3>{item.message}</h3>
            {item.reason && <p><b>原因：</b>{item.reason}</p>}{item.suggestion && <p><b>建议：</b>{item.suggestion}</p>}
            {item.block_id && <button className="text-button" onClick={() => locate(item.block_id!)}>定位积木 ↗</button>}
          </article>)}
        </>}
      </section>
    </div>
    <div className="assistant-note">AI 提供解释与建议，运行权限由安全校验决定。</div>
  </aside>;
}
