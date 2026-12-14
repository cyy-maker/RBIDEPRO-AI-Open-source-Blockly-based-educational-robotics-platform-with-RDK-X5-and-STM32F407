import { test, expect } from '@playwright/test';

test('V10.4 reset accepts authoritative frame and remounts canvas, twice', async ({ page, request }) => {
  const health = await (await request.get('/api/health')).json();
  expect(health.sim_reset_revision).toBe('V10.4');
  await page.goto('/');
  await expect(page.locator('.brand')).toContainText('V10.4');
  await expect(page.getByTestId('target-status')).toHaveText('运行目标: SIM');
  await expect(page.locator('.scene-host canvas')).toBeVisible();
  await page.getByTestId('sim-camera-reset').click();
  await expect(page.getByTestId('camera-reset-count')).toHaveText('1');
  await expect(page.getByRole('status')).toContainText('3D 视角已重置');
  for (let i = 1; i <= 2; i++) {
    await page.getByRole('button', { name: '3D 设备示例', exact: true }).click();
    await page.getByRole('button', { name: '运行 SIM', exact: true }).click();
    await expect.poll(async () => (await (await request.get('/api/robots/robot_sim_01')).json()).x).toBeGreaterThan(.1);
    const priorCanvas = await page.locator('.scene-host canvas').elementHandle();
    const resetCall = page.waitForRequest(r => r.url().includes('/api/robots/robot_sim_01/reset'));
    await page.getByTestId('sim-reset').click();
    expect((await resetCall).method()).toBe('POST');
    await expect(page.getByRole('status')).toContainText('SIM 完全复位（V10.4');
    await expect(page.locator('.scene-host')).toHaveAttribute('data-scene-revision', `${i}`);
    await expect.poll(async () => {
      const s = await (await request.get('/api/robots/robot_sim_01')).json();
      return [s.reset_epoch, s.x, s.y, s.yaw, s.run_id, s.program_state, s.joints.join(',')];
    }).toEqual([i, 0, 0, 0, null, 'stopped', '90,90,90']);
    expect(await priorCanvas!.evaluate(node => !node.isConnected)).toBeTruthy();
    await expect(page.locator('.scene-host canvas')).toBeVisible();
    await page.waitForTimeout(450);
    const stable = await (await request.get('/api/robots/robot_sim_01')).json();
    expect(stable.x).toBe(0);
    expect(stable.program_state).toBe('stopped');
  }
});
