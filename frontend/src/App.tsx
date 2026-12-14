import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import {
  Blockly,
  CompileError,
  createWorkspace,
  focusBlock,
  loadStarter,
  loadWorkspace,
  markIssues,
  saveWorkspace,
  workspaceToIR,
} from './blockly';
import AssistantPanel from './components/AssistantPanel';
import SystemToolsPanel from './components/SystemToolsPanel';
import NetworkUdpStatus from './components/NetworkUdpStatus'; // RBIDEPRO_UDP_REAL_RECEIVE_V1
import Simulation3D from './components/Simulation3D';
import TelemetryPanel from './components/TelemetryPanel';
import AcceptancePanel from './components/AcceptancePanel';
import { api } from './services/api';
import { saveProject, listProjects } from './services/projects';
import { RobotFeed } from './services/robotFeed';
import { validateLocal } from './services/validator';
import type { RobotIR, ValidationIssue } from './types/ir';
import type { Analysis, Project, RuntimeAnalysis, Telemetry, ExecutionTarget, RobotEvent } from './types/ui';
import DirectLedPanel from './components/DirectLedPanel'; // RBIDEPRO_LED_PANEL_INTEGRATED_V1
import { loadV10Example } from './blockly/examples';

function id() {
  return globalThis.crypto?.randomUUID?.() ?? `project_${Date.now()}`;
}

function toAnalysis(summary: string, issues: ValidationIssue[]): Analysis {
  const hasError = issues.some(issue => issue.severity === 'error' || issue.severity === 'critical');
  return {
    status: hasError ? 'error' : issues.length ? 'warning' : 'ok',
    summary,
    source: 'local',
    issues: issues.map(issue => ({
      severity: issue.severity,
      block_id: issue.block_id,
      type: issue.code,
      message: issue.message,
      reason: '本地确定性安全规则检查。',
      suggestion: '请定位对应积木，修改参数或补齐缺失积木后再运行。',
    })),
  };
}

// 上位机交互与运行状态入口；界面状态应与后端遥测一致。
// Host UI entry; displayed runtime state should follow backend telemetry.
export default function App() {
  const [target, setTarget] = useState<ExecutionTarget>(() => localStorage.getItem('rbide.target') === 'RDK' ? 'RDK' : 'SIM');
  const targetRef = useRef(target);
  targetRef.current = target;
  const [selectedRdkId, setSelectedRdkId] = useState(() => {
    const value = localStorage.getItem('rbide.selectedRdk');
    return /^robot_0[1-4]$/.test(value ?? '') ? value! : 'robot_01';
  });
  const selectedRdkRef = useRef(selectedRdkId);
  selectedRdkRef.current = selectedRdkId;
  const [robotSwitchBusy, setRobotSwitchBusy] = useState(false);
  const robotId = target === 'SIM' ? 'robot_sim_01' : selectedRdkId;
  const blocklyDiv = useRef<HTMLDivElement>(null);
  const workspaceRef = useRef<Blockly.WorkspaceSvg | null>(null);
  const runningBlockRef = useRef<string | null>(null);
  const currentRunIdRef = useRef<string | null>(null);
  const simFeed = useMemo(() => new RobotFeed(), []);
  const rdkFeed = useMemo(() => new RobotFeed(), []);
  const feed = target === 'SIM' ? simFeed : rdkFeed;
  const rdkState = useSyncExternalStore(rdkFeed.subscribe, rdkFeed.getSnapshot);
  const rdkOnline = rdkFeed.transportOnline && rdkState?.connection?.online === true;
  const [projectId, setProjectId] = useState<string>(() => id());
  const [projectName, setProjectName] = useState('麦克纳姆轮入门程序');
  const [robotIr, setRobotIr] = useState<RobotIR | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [message, setMessage] = useState('准备就绪');
  const [running, setRunning] = useState(false);
  const [programState, setProgramState] = useState('stopped');
  const [switching, setSwitching] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [view, setView] = useState<'split' | 'blocks' | 'scene'>('split');
  const [aiBusy, setAiBusy] = useState(false);
  const [runtimeAnalysis, setRuntimeAnalysis] = useState<RuntimeAnalysis | null>(null);
  const [runtimeBusy, setRuntimeBusy] = useState(false);
  const [programOutput, setProgramOutput] = useState<string[]>([]);
  const [screenOutput, setScreenOutput] = useState<string[]>([]);
  const [networkLog, setNetworkLog] = useState<string[]>([]);

  const setRuntimeBlock = useCallback((blockId: string | null) => {
    const workspace = workspaceRef.current;
    if (!workspace || runningBlockRef.current === blockId) return;
    if (runningBlockRef.current) {
      workspace.getBlockById(runningBlockRef.current)?.getSvgRoot()?.classList.remove('robot-block-running');
    }
    runningBlockRef.current = blockId;
    if (blockId) workspace.getBlockById(blockId)?.getSvgRoot()?.classList.add('robot-block-running');
  }, []);

  useEffect(() => {
    if (!blocklyDiv.current || workspaceRef.current) return;
    const workspace = createWorkspace(blocklyDiv.current);
    workspaceRef.current = workspace;
    loadStarter(workspace);
    const resize = new ResizeObserver(() => Blockly.svgResize(workspace));
    resize.observe(blocklyDiv.current);
    workspace.addChangeListener(event => {
      if (event.isUiEvent) return;
      markIssues(workspace, []);
      try {
        const ir = workspaceToIR(workspace, targetRef.current === 'SIM' ? 'robot_sim_01' : selectedRdkRef.current);
        setRobotIr(ir);
        setMessage('Robot IR 已更新');
      } catch {
        setRobotIr(null);
      }
    });
    setRobotIr(workspaceToIR(workspace, robotId));
    requestAnimationFrame(() => Blockly.svgResize(workspace));
    return () => {
      resize.disconnect();
      workspace.dispose();
      workspaceRef.current = null;
    };
  }, []);

  const handleEvent = useCallback((event: RobotEvent) => {
    // Actual datagram delivered to THIS computer. Never confuse it with udp_sent.
    // This branch runs in both SIM and RDK display modes; sender commands remain RDK-only.
    if (event.type === 'udp_packet_received' && event.robot_id === selectedRdkRef.current) {
      const source = String(event.data.source_ip ?? '');
      const port = String(event.data.source_port ?? '');
      const body = String(event.data.text ?? '');
      setScreenOutput(lines => [...lines, body].slice(-50));
      setNetworkLog(lines => [...lines, `PC实收 <- ${source}:${port}  ${body}`].slice(-100));
      return;
    }
    if (event.robot_id !== (targetRef.current === 'SIM' ? 'robot_sim_01' : selectedRdkRef.current)) return;
    if (event.type === 'telemetry') {
      const telemetry = event.data as unknown as Telemetry;
      setRuntimeBlock(telemetry.current_block_id);
      setRunning(['running', 'paused', 'stopping'].includes(telemetry.program_state));
      setProgramState(telemetry.program_state);
    }
    if (event.type === 'program_started') {
      setNetworkLog([]);
      setScreenOutput([]);
      const runId = String(event.data.run_id ?? '');
      if (runId) currentRunIdRef.current = runId;
      setMessage(`${targetRef.current} 程序运行中`);
    }
    if (event.type === 'program_finished') setMessage('程序运行结束');
    if (event.type === 'program_stopped') setMessage('已停止');
    if (event.type === 'collision') setMessage(String(event.data.message ?? '检测到碰撞，机器人已停止。'));
    if (event.type === 'error') setMessage(String(event.data.message ?? '后端模拟器运行出错。'));
    if (event.type === 'program_output') {
      const runId = String(event.data.run_id ?? '');
      if (!runId || !currentRunIdRef.current || runId === currentRunIdRef.current) {
        const text = typeof event.data.text === 'string' ? event.data.text : String(event.data.value ?? '');
        setProgramOutput(lines => [...lines, text].slice(-10000));
      }
    }
    if (event.type === 'screen_output') {
      const runId = String(event.data.run_id ?? '');
      if (!runId || !currentRunIdRef.current || runId === currentRunIdRef.current) {
        const text = typeof event.data.text === 'string'
          ? event.data.text
          : String(event.data.value ?? '');
        setScreenOutput(lines => [...lines, text].slice(-50));
      }
    }

    if (event.type === 'screen_clear') {
      const runId = String(event.data.run_id ?? '');
      if (!runId || !currentRunIdRef.current || runId === currentRunIdRef.current) {
        setScreenOutput([]);
      }
    }

    if (event.type === 'udp_sent') {
      const target = String(event.data.target_ip ?? '');
      const port = String(event.data.port ?? '');
      const body = String(event.data.text ?? '');

      setNetworkLog(lines => [
        ...lines,
        `发送 -> ${target}:${port}  ${body}`
      ].slice(-100));
    }

    if (event.type === 'udp_received') {
      const source = String(event.data.source_ip ?? '');
      const sourcePort = String(event.data.source_port ?? '');
      const body = String(event.data.text ?? '');

      setNetworkLog(lines => [
        ...lines,
        `接收 <- ${source}:${sourcePort}  ${body}`
      ].slice(-100));
    }

    if (event.type === 'udp_timeout') {
      const source = String(event.data.source_ip ?? '');
      const port = String(event.data.port ?? '');

      setNetworkLog(lines => [
        ...lines,
        `接收超时 <- ${source}:${port}`
      ].slice(-100));
    }

    if (event.type === 'runtime_event') {
      const runId = String(event.data.run_id ?? '');
      if (runId && (!currentRunIdRef.current || runId === currentRunIdRef.current)) {
        currentRunIdRef.current = runId;
        setMessage(String(event.data.message ?? '检测到运行事件。'));
      }
    }
    if (event.type === 'runtime_analysis_started') {
      const runId = String(event.data.run_id ?? '');
      if (runId && (!currentRunIdRef.current || runId === currentRunIdRef.current)) setRuntimeBusy(true);
    }
    if (event.type === 'runtime_analysis') {
      const result = event.data as unknown as RuntimeAnalysis;
      if (!currentRunIdRef.current || result.run_id === currentRunIdRef.current) {
        setRuntimeBusy(false);
        setRuntimeAnalysis(result);
        setMessage('运行分析已更新');
      }
    }
  }, [setRuntimeBlock]);

  useEffect(() => {
    const closeSim = simFeed.connect('robot_sim_01', () => {}, handleEvent);
    return () => { closeSim(); };
  }, [simFeed, handleEvent]);

  useEffect(() => {
    const closeRdk = rdkFeed.connect(selectedRdkId, () => {}, handleEvent);
    return () => { closeRdk(); };
  }, [rdkFeed, selectedRdkId, handleEvent]);

  useEffect(() => {
    // Synchronize the selected robot with the backend before permitting RDK runs.
    setRobotSwitchBusy(true);
    fetch('/api/execution/robot', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({robot_id:selectedRdkId})})
      .then(async r => { if (!r.ok) throw new Error('Robot selection not accepted: '+r.status); })
      .catch(e => setMessage(String(e)))
      .finally(() => setRobotSwitchBusy(false));
  }, [selectedRdkId]);

  useEffect(() => {
    const state = feed.getSnapshot();
    setRunning(!!state && ['running', 'paused', 'stopping'].includes(state.program_state));
    setProgramState(state?.program_state ?? 'stopped');
    if (workspaceRef.current) {
      try { setRobotIr(workspaceToIR(workspaceRef.current, robotId)); } catch { setRobotIr(null); }
    }
  }, [feed, robotId]);

  const compile = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) throw new Error('Blockly 工作区尚未准备好。');
    try {
      const ir = workspaceToIR(workspace, robotId);
      setRobotIr(ir);
      return ir;
    } catch (error) {
      const issue: ValidationIssue = {
        severity: 'error',
        block_id: error instanceof CompileError ? error.block_id : null,
        code: error instanceof CompileError ? error.code : 'compile_error',
        message: error instanceof Error ? error.message : '无法生成 Robot IR。',
      };
      markIssues(workspace, [issue]);
      setAnalysis(toAnalysis('程序还不能生成 Robot IR。', [issue]));
      throw error;
    }
  }, [robotId]);

  const checkProgram = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return null;
    const ir = compile();
    const result = validateLocal(ir);
    markIssues(workspace, result.issues);
    setAnalysis(toAnalysis(result.valid ? '程序结构正常，可以运行模拟器。' : '本地检查发现问题，请先修复。', result.issues));
    setMessage(result.valid ? '检查通过' : '检查未通过');
    return result.valid ? ir : null;
  }, [compile]);

  const runProgram = useCallback(async () => {
    try {
      const ir = checkProgram();
      if (!ir) return;
      const meta = import.meta as ImportMeta & { env?: { DEV?: boolean } };
      if (meta.env?.DEV) console.info('[Robot IR]', ir);
      setProgramOutput([]);
      currentRunIdRef.current = null;
      setMessage(`正在发送到 ${target}`);
      setRunning(true);
      const accepted = await api.run(ir, target);
      currentRunIdRef.current = accepted.run_id;
      setRuntimeAnalysis(null);
      setRuntimeBusy(false);
    } catch (error) {
      setRunning(['running', 'paused', 'stopping'].includes(feed.getSnapshot()?.program_state ?? ''));
      setMessage(error instanceof Error ? error.message : '机器人服务器未连接');
    }
  }, [checkProgram, target, feed]);

  const analyzeProgram = useCallback(async () => {
    const workspace = workspaceRef.current;
    if (!workspace || aiBusy) return;
    let ir: RobotIR;
    try {
      ir = compile();
    } catch (error) {
      setMessage(error instanceof Error ? error.message : '无法生成 Robot IR。');
      return;
    }
    const quick = validateLocal(ir);
    markIssues(workspace, quick.issues);
    setAiBusy(true);
    setMessage('正在分析程序...');
    try {
      const result = await api.analyze(ir);
      setAnalysis(result);
      markIssues(workspace, result.issues.map(issue => ({
        severity: issue.severity,
        block_id: issue.block_id,
        code: issue.type,
        message: issue.message,
      })));
      setMessage(result.source === 'deepseek' ? 'AI分析完成' : result.summary);
    } catch (error) {
      setAnalysis(toAnalysis('AI服务暂时不可用，已切换至本地规则检查。', quick.issues));
      setMessage(error instanceof Error ? error.message : 'AI服务暂时不可用');
    } finally {
      setAiBusy(false);
    }
  }, [aiBusy, compile]);

  const onSimResetComplete = useCallback(() => {
    // Discard the old run session/UI, not just the canvas visual state.
    currentRunIdRef.current = null;
    setRunning(false);
    setProgramState('stopped');
    setRuntimeBlock(null);
    setRuntimeBusy(false);
    setRuntimeAnalysis(null);
    setProgramOutput([]);
    setScreenOutput([]);
    setNetworkLog([]);
  }, [setRuntimeBlock]);

  const stopProgram = useCallback(async () => {
    try {
      await api.stop(robotId);
      setMessage('停止请求已发送；实机需要等待 Agent 停车确认。');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : '机器人服务器未连接');
    }
  }, [robotId]);

  const switchTarget = useCallback(async (next: ExecutionTarget) => {
    if (next === target || switching) return;
    const active = ['running', 'paused', 'stopping'].includes(feed.getSnapshot()?.program_state ?? '') || running;
    if (active && !window.confirm('程序正在运行。停止并等待后端/Agent 确认后切换运行目标？')) return;
    setSwitching(true);
    try {
      if (active) {
        await api.stop(robotId);
        const deadline = Date.now() + 8000;
        while (true) {
          const state = await (await fetch(`/api/robots/${robotId}`)).json() as Telemetry;
          if (state.program_state === 'stopped' && !state.stop_pending) break;
          if (Date.now() > deadline || state.program_state === 'offline') throw new Error('未收到停车确认，保持当前目标；请检查连接并现场核验。');
          await new Promise(resolve => setTimeout(resolve, 100));
        }
      }
      await api.selectTarget(next);
      currentRunIdRef.current = null;
      setTarget(next); localStorage.setItem('rbide.target', next);
      setProgramOutput([]); setMessage(`运行目标已切换为 ${next}，RDK 连接保持独立。`);
    } catch (e) { setMessage(e instanceof Error ? e.message : String(e)); }
    finally { setSwitching(false); }
  }, [target, switching, feed, running, robotId]);

  const switchRobot = useCallback(async (next: string) => {
    if (!/^robot_0[1-4]$/.test(next) || next === selectedRdkId || robotSwitchBusy || switching) return;
    const active = running || ["running", "paused", "stopping"].includes(
      rdkFeed.getSnapshot()?.program_state ?? "");
    if (active) { setMessage("Please stop the current robot and wait for stop confirmation before switching."); return; }
    setRobotSwitchBusy(true);
    try {
      const response = await fetch("/api/execution/robot", {method:"POST",
        headers:{"Content-Type":"application/json"}, body:JSON.stringify({robot_id:next})});
      if (!response.ok) throw new Error("Robot selection refused: HTTP " + response.status);
      currentRunIdRef.current = null;
      setProgramOutput([]); setScreenOutput([]); setNetworkLog([]); setRuntimeAnalysis(null);
      setSelectedRdkId(next); localStorage.setItem("rbide.selectedRdk", next);
      setMessage("Selected " + next + "; run only after the corresponding RDK Agent is online.");
    } catch(e) {setMessage(String(e));} finally {setRobotSwitchBusy(false);}
  }, [selectedRdkId, robotSwitchBusy, switching, running, rdkFeed]);

  const saveCurrent = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    let ir: RobotIR | null = null;
    try { ir = workspaceToIR(workspace, robotId); } catch { ir = null; }
    const now = new Date().toISOString();
    const project: Project = {
      project_id: projectId,
      project_name: projectName.trim() || '未命名项目',
      robot_id: robotId,
      workspace_json: saveWorkspace(workspace),
      robot_ir: ir,
      created_at: now,
      updated_at: now,
    };
    saveProject(project);
    setProjectName(project.project_name);
    setRobotIr(ir);
    setMessage('已保存到浏览器本机存储');
  }, [projectId, projectName, robotId]);

  const openProject = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    const projects = listProjects();
    if (!projects.length) {
      setMessage('暂无已保存项目');
      return;
    }
    const choice = window.prompt(`输入要打开的序号：\n${projects.map((project, index) => `${index + 1}. ${project.project_name}`).join('\n')}`, '1');
    const index = Number(choice) - 1;
    const project = projects[index];
    if (!project) return;
    loadWorkspace(workspace, project.workspace_json);
    setProjectId(project.project_id);
    setProjectName(project.project_name);
    setRobotIr(project.robot_ir);
    setAnalysis(null);
    setProgramOutput([]);
    setMessage(`已打开：${project.project_name}`);
    requestAnimationFrame(() => Blockly.svgResize(workspace));
  }, []);

  const newProject = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    workspace.clear();
    loadStarter(workspace);
    setProjectId(id());
    setProjectName('麦克纳姆轮入门程序');
    setAnalysis(null);
    setRobotIr(workspaceToIR(workspace, robotId));
    if (target === 'SIM') api.reset(robotId).catch(() => undefined);
    currentRunIdRef.current = null;
    setRuntimeAnalysis(null);
    setRuntimeBusy(false);
    setProgramOutput([]);
    setMessage('已新建入门程序');
  }, [robotId, target]);

  const clearWorkspace = useCallback(() => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    workspace.clear();
    setRobotIr(null);
    setAnalysis(null);
    setProgramOutput([]);
    setMessage('工作区已清空');
  }, []);

  const locate = useCallback((blockId: string) => {
    const workspace = workspaceRef.current;
    if (!workspace) return;
    if (!workspace.getBlockById(blockId)) {
      setMessage('对应积木可能已被修改或删除。');
      return;
    }
    focusBlock(workspace, blockId);
  }, []);

  const example = (kind: 'loop' | 'devices') => {
    if (!workspaceRef.current || running) return;
    loadV10Example(workspaceRef.current, kind);
    setRobotIr(workspaceToIR(workspaceRef.current, robotId));
    setMessage(kind === 'loop' ? '已加载 101 次循环验收程序' : '已加载 SIM 设备演示，请点击运行');
  };
  return <div className={`app-shell ${sidebarOpen ? '' : 'sidebar-collapsed'}`}>
    <header className="topbar">
      <strong className="brand">RBIDEPRO <span>V10.4</span></strong>
      <div className="mode-switch" role="group" aria-label="运行目标选择">
        <button aria-pressed={target === 'SIM'} disabled={switching} onClick={() => void switchTarget('SIM')}>仿真模式 SIM</button>
        <button aria-pressed={target === 'RDK'} disabled={switching} onClick={() => void switchTarget('RDK')}>实机模式 RDK X5</button>
      </div>
      <label data-testid="rbide-multi4-selector" style={{display:'inline-flex',alignItems:'center',gap:6}}>
        <span>RDK</span>
        <select aria-label="Select physical RDK robot" value={selectedRdkId} disabled={robotSwitchBusy || switching || running}
          onChange={e => {void switchRobot(e.target.value);}}>
          {[1,2,3,4].map(i => {const value=`robot_0${i}`;return <option key={value} value={value}>ROBOT-0{i}</option>;})}
        </select>
      </label>
      <span className="status-pill" data-testid="target-status">运行目标: {target}</span>
      <span className={`status-pill ${rdkOnline ? 'online' : ''}`} data-testid="rdk-status">RDK: {rdkFeed.transportOnline ? (rdkOnline ? '在线' : '离线') : '状态未知'}</span>
      <span className="status-pill">程序: {({ running: '运行中', paused: '已暂停', stopping: '待停车确认', stopped: '停止', online: '就绪', offline: '不可用', error: '异常' } as Record<string, string>)[programState] ?? programState}</span>
      <button onClick={() => setSidebarOpen(v => !v)} aria-expanded={sidebarOpen}>监视栏</button>
    </header>
    <nav className="left-nav" aria-label="工作区导航">
      <button aria-pressed={view === 'split'} onClick={() => setView('split')}>总览</button>
      <button aria-pressed={view === 'blocks'} onClick={() => setView('blocks')}>积木</button>
      <button aria-pressed={view === 'scene'} onClick={() => setView('scene')}>三维</button>
      <span className="nav-bottom">本地<br />工作站</span>
    </nav>
    <main className={`workbench view-${view}`}>
      <div className="project-toolbar">
        <label>项目 <input aria-label="项目名称" value={projectName} onChange={e => setProjectName(e.target.value)} /></label>
        <button onClick={newProject} disabled={running}>新建</button><button onClick={saveCurrent}>保存</button>
        <button onClick={openProject} disabled={running}>打开</button><button onClick={clearWorkspace} disabled={running}>清空</button>
        <button onClick={() => example('loop')} disabled={running}>101 次循环示例</button>
        <button onClick={() => example('devices')} disabled={running || target !== 'SIM'}>3D 设备示例</button>
      </div>
      <div className="workspace-grid">
        <section className="blockly-panel panel">
          <div className="section-heading"><h2>Blockly 工作区</h2><div className="run-actions">
            <button className="primary" onClick={runProgram} disabled={running || switching || robotSwitchBusy || (target === 'RDK' && !rdkOnline)}>运行 {target}</button>
            <button onClick={stopProgram}>停止</button><button onClick={analyzeProgram} disabled={aiBusy}>{aiBusy ? '分析中…' : 'AI 检查'}</button>
          </div></div>
          <div className="blockly-host" ref={blocklyDiv} />
        </section>
        {target === 'SIM' ? <Simulation3D feed={simFeed} onRun={runProgram} onMessage={setMessage} onResetComplete={onSimResetComplete} busy={running || switching} />
          : <section className="scene-panel panel hardware-placeholder"><h2>RDK X5 · 实机模式</h2><p>{rdkOnline ? 'Agent 已注册。程序仅在手动点击运行后发送。' : 'RDK 离线，实机运行不可用；可切换 SIM。'}</p><p>三维场景属于 SIM。实机读数以驱动遥测为准。</p></section>}
      </div>
      <details className="bottom-dock" open><summary>运行输出 / Robot IR / 网络日志</summary>
        <div className="dock-grid">
          <section className="program-output"><div className="program-output-title">程序输出 · 当前会话 {currentRunIdRef.current?.slice(0, 8) ?? '--'} · {programOutput.length} 行</div><pre data-testid="program-output">{programOutput.length ? programOutput.join('\n') : '暂无输出'}</pre></section>
          <details><summary>Robot IR</summary><pre>{robotIr ? JSON.stringify(robotIr, null, 2) : '尚未生成'}</pre></details>
          <details><summary>网络日志</summary><pre>{networkLog.join('\n') || '暂无网络通信'}</pre></details>
        </div>
      </details>
    </main>
    <aside className="monitor-sidebar" hidden={!sidebarOpen}>
      <div className="section-heading"><h2>控制与监视</h2><span>{target}</span></div>
      <button className="emergency" onClick={stopProgram} disabled={target === 'RDK' && !rdkOnline}>■ 急停当前目标 · {target}</button>
      {target === 'RDK' && !rdkOnline && <p className="warning">RDK 离线，未收到 Agent 注册。实机运行不可用。</p>}
      <details open><summary>IMX219 / 轮速 FK 一键验收</summary><AcceptancePanel robotId={selectedRdkId} /></details>
      <TelemetryPanel key={target} feed={feed} /><NetworkUdpStatus />
      <details><summary>三路 LED 测试台 · RDK</summary><DirectLedPanel robotId={selectedRdkId} enabled={target === 'RDK' && rdkOnline && !running && !switching && !robotSwitchBusy} /></details>
      <details open><summary>机器人屏幕输出</summary><pre>{screenOutput.join('\n') || '等待显示…'}</pre></details>
      <details><summary>网络 / AI / 系统工具</summary><SystemToolsPanel feed={rdkFeed} robotId={selectedRdkId} /></details>
      <details open={!!analysis || !!runtimeAnalysis}><summary>安全检查与运行诊断</summary><AssistantPanel result={analysis} runtime={runtimeAnalysis} runtimeBusy={runtimeBusy} busy={aiBusy} locate={locate} /></details>
    </aside>
    <footer className="statusbar" role="status">{message}</footer>
  </div>;
}
