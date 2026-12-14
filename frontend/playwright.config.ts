import { defineConfig } from '@playwright/test';
import path from 'node:path';

export default defineConfig({
  testDir: './tests',
  timeout: 30000,
  workers: 1,
  reporter: [['list'], ['json', { outputFile: '../docs/v10_evidence/browser-results.json' }]],
  outputDir: '../docs/v10_evidence/browser-artifacts',
  use: { baseURL: 'http://127.0.0.1:18080', channel: 'msedge', headless: true,
    viewport: { width: 1366, height: 768 }, launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] } },
  webServer: {
    command: '..\\backend\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 18080',
    url: 'http://127.0.0.1:18080/api/health', reuseExistingServer: false, timeout: 20000,
    env: { RBIDE_WEB_DIST: path.resolve('dist'), DATABASE_PATH: path.resolve('../.runtime/v10-browser.sqlite3'), DEEPSEEK_API_KEY: '' },
  },
});
