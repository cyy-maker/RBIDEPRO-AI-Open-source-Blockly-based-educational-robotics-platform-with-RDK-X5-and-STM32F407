import { chromium } from '@playwright/test';
const browser = await chromium.launch({ channel: 'msedge', headless: true,
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] });
try {
  const page = await browser.newPage({ viewport: { width: 1366, height: 768 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto('http://127.0.0.1:18081/');
  await page.getByText('V10', { exact: true }).waitFor();
  await page.locator('.scene-host canvas').waitFor();
  await page.screenshot({ path: '../docs/v10_evidence/portable-v10.png' });
  if (errors.length) throw new Error(errors.join('\n'));
  console.log('PACKAGED_EXE_BROWSER_V10=PASS');
} finally { await browser.close(); }
