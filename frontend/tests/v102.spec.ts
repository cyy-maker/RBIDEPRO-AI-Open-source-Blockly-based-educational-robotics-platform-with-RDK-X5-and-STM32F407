import { test, expect } from '@playwright/test';

test('V10.2 reset really clears pose, actuators, track and session', async ({ page, request }) => {
  await page.goto('/');
  await expect(page.getByTestId('target-status')).toHaveText('运行目标: SIM');
  await page.getByRole('button', { name: '3D 设备示例', exact: true }).click();
  await page.getByRole('button', { name: '运行 SIM', exact: true }).click();
  await expect.poll(async () => (await (await request.get('/api/robots/robot_sim_01')).json()).x).toBeGreaterThan(.1);
  await page.getByTestId('sim-reset').click();
  await expect(page.getByTestId('sim-reset')).toHaveText('复位');
  await expect.poll(async () => {
    const state = await (await request.get('/api/robots/robot_sim_01')).json();
    return [state.x, state.y, state.yaw, state.joints.join(','),
      Object.values(state.leds).join(','), state.trail.length, state.run_id, state.program_state];
  }).toEqual([0, 0, 0, '90,90,90', '0,0,0', 1, null, 'stopped']);
  await expect(page.locator('.scene-host canvas')).toBeVisible();
  await expect(page.getByRole('status')).toContainText('SIM 已复位');
});
