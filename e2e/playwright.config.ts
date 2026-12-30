import { defineConfig } from '@playwright/test';

const DB = process.env.E2E_DATABASE_URL ?? 'postgresql+psycopg://bookd:bookd@localhost:5433/bookd_e2e';
const PORT = 8001;

export default defineConfig({
  testDir: './tests',
  workers: 1,
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    viewport: { width: 390, height: 844 },
    locale: 'es-AR',
  },
  webServer: {
    command:
      `uv run python scripts/reset_e2e_db.py ${DB} && ` +
      `uv run uvicorn bookd.main:create_app --factory --port ${PORT}`,
    cwd: '..',
    url: `http://127.0.0.1:${PORT}/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: { APP_ENV: 'test', DATABASE_URL: DB, SESSION_SECRET: 'e2e-secret', BASE_URL: `http://127.0.0.1:${PORT}` },
  },
});
