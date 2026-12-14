import { test, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const evidence = path.resolve('../docs/v10_evidence');
test.beforeAll(() => fs.mkdirSync(evidence, { recursive: true }));

test('Blockly 101 lines; 3D device feedback; viewport layout and cleanup', async ({ page, request }) => {
  const errors: string[] = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('/');
  await expect(page.getByTestId('target-status')).toHaveText('运行目标: SIM');
  await expect(page.locator('.scene-host canvas')).toBeVisible();
  await page.getByRole('button', { name: '101 次循环示例', exact: true }).click();
  await page.getByRole('button', { name: '运行 SIM', exact: true }).click();
  await expect(page.getByTestId('program-output')).toHaveText(Array.from({ length: 101 }, (_, i) => i + 1).join('\n'));
  await expect(page.getByRole('button', { name: '运行 SIM', exact: true })).toBeEnabled();
  await page.screenshot({ path: path.join(evidence, '1366x768-loop.png') });
  for (const viewport of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }]) {
    await page.setViewportSize(viewport);
    expect(await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight)).toBeTruthy();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
    await expect(page.locator('.blockly-host')).toBeVisible();
    const box = await page.locator('.blockly-host').boundingBox();
    expect(box!.height).toBeGreaterThan(250);
  }
  await page.getByRole('button', { name: '3D 设备示例', exact: true }).click();
  await page.getByRole('button', { name: '运行 SIM', exact: true }).click();
  await expect.poll(async () => (await (await request.get('/api/robots/robot_sim_01')).json()).joints[1]).toBe(55);
  const live = await (await request.get('/api/robots/robot_sim_01')).json();
  expect(live.leds['2']).toBe(70);
  expect(live.lidar_scan).toHaveLength(36);
  await page.getByText('LiDAR / 深度 / 接触力', { exact: true }).click();
  await page.screenshot({ path: path.join(evidence, '1920x1080-devices.png') });
  await expect(page.getByRole('button', { name: '运行 SIM', exact: true })).toBeEnabled({ timeout: 15000 });
  const end = await (await request.get('/api/robots/robot_sim_01')).json();
  expect(end.x).toBeGreaterThan(.2);
  expect(end.y).toBeGreaterThan(.1);
  expect(end.yaw).toBeGreaterThan(40);
  expect((await page.getByTestId('program-output').innerText()).split('\n')).toHaveLength(6);
  await page.getByRole('button', { name: '监视栏', exact: true }).click();
  await page.getByRole('button', { name: '积木', exact: true }).click();
  await page.getByRole('button', { name: '三维', exact: true }).click();
  await expect(page.locator('.scene-host canvas')).toBeVisible();
  expect(errors).toEqual([]);
});

test('manual SIM while fake RDK online; output dedup; stop acknowledged before switching', async ({ page, request }) => {
  const commands: any[] = [];
  const device = new WebSocket('ws://127.0.0.1:18080/ws/device/robot_01');
  let runId: string | null = null;
  await new Promise<void>((resolve, reject) => {
    device.onerror = () => reject(new Error('mock connection failed'));
    device.onopen = () => device.send(JSON.stringify({ type: 'register', data: { robot_id: 'robot_01', device_type: 'rdk_x5', agent_version: 'MOCK-V10' } }));
    device.onmessage = ({ data }) => {
      const event = JSON.parse(String(data));
      if (event.type === 'registered') resolve();
      else {
        commands.push(event);
        if (event.type === 'run_program') {
          runId = event.data.run_id;
          device.send(JSON.stringify({ type: 'program_started', data: { robot_id: 'robot_01', run_id: runId } }));
          for (let i = 0; i < 2; i++) device.send(JSON.stringify({ type: 'program_output',
            data: { robot_id: 'robot_01', run_id: runId, seq: 1, text: 'mock ToF 0.42m' } }));
        }
        if (event.type === 'stop') setTimeout(() => device.send(JSON.stringify({
          type: 'program_stopped', data: { robot_id: 'robot_01', run_id: runId } })), 200);
      }
    };
  });
  const heartbeat = setInterval(() => device.send(JSON.stringify({ type: 'heartbeat', data: { robot_id: 'robot_01' } })), 1000);
  try {
    await page.goto('/');
    await expect(page.getByTestId('rdk-status')).toHaveText('RDK: 在线');
    await page.getByRole('button', { name: '101 次循环示例', exact: true }).click();
    await page.getByRole('button', { name: '运行 SIM', exact: true }).click();
    await expect(page.getByTestId('program-output')).toContainText('101');
    expect(commands).toEqual([]);
    await page.getByRole('button', { name: '实机模式 RDK X5', exact: true }).click();
    await expect(page.getByTestId('target-status')).toHaveText('运行目标: RDK');
    await expect(page.locator('.sensor-grid')).toContainText('未接入');
    await page.getByRole('button', { name: '运行 RDK', exact: true }).click();
    await expect(page.getByTestId('program-output')).toHaveText('mock ToF 0.42m');
    await expect.poll(() => commands.filter(e => e.type === 'run_program').length).toBe(1);
    expect(commands[0].data.target).toBe('RDK');
    const blocked = await request.post('/api/execution/target', { data: { target: 'SIM' } });
    expect(blocked.status()).toBe(409);
    page.once('dialog', dialog => dialog.accept());
    await page.getByRole('button', { name: '仿真模式 SIM', exact: true }).click();
    await expect(page.getByTestId('target-status')).toHaveText('运行目标: SIM');
    expect(commands.at(-1).type).toBe('stop');
    await expect(page.getByTestId('rdk-status')).toHaveText('RDK: 在线');
    await page.reload();
    await expect(page.getByTestId('target-status')).toHaveText('运行目标: SIM');
    await page.screenshot({ path: path.join(evidence, 'mock-online-sim.png') });
  } finally { clearInterval(heartbeat); device.close(); }
});

test('offline RDK refusal; SIM usable; no automatic fallback', async ({ page, request }) => {
  await page.goto('/');
  await page.getByRole('button', { name: '实机模式 RDK X5', exact: true }).click();
  await expect(page.getByRole('button', { name: '运行 RDK', exact: true })).toBeDisabled();
  const hardware = { version: 1, robot_id: 'robot_01', start_block_id: 's', program: [{ op: 'stop', block_id: 'stop' }] };
  const reply = await request.post('/api/program/run', { data: { target: 'RDK', robot_id: 'robot_01', program: hardware } });
  expect(reply.status()).toBe(409);
  await page.getByRole('button', { name: '仿真模式 SIM', exact: true }).click();
  await expect(page.getByRole('button', { name: '运行 SIM', exact: true })).toBeEnabled();
});
