import { defineConfig } from "@playwright/test"

const PREVIEW_PORT = 4173
const FRONTEND_URL = `http://localhost:${PREVIEW_PORT}`

// Backend: by default Playwright starts uvicorn natively (CI). Locally on Windows the backend runs in
// Docker, so start it first with `docker compose --profile e2e up -d api` and Playwright reuses it.
const MODELS = ["claude-sonnet-5-5", "claude-haiku-5-5"]
const PRICE = { input: "1", output: "5", cache_read: "0.1", cache_write: "1.25" }

const BACKEND_COMMAND =
  process.env.E2E_BACKEND_COMMAND ??
  "uv run uvicorn parlo.app:create_app --factory --host 127.0.0.1 --port 8000"

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: FRONTEND_URL,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { browserName: "chromium" } }],
  webServer: [
    {
      command: BACKEND_COMMAND,
      cwd: "../backend",
      url: "http://localhost:8000/api/health",
      reuseExistingServer: true,
      timeout: 60_000,
      env: {
        PARLO_LLM_PROVIDER: "fake",
        PARLO_SECRET_KEY: "e2e-secret-key-not-for-production-0123456789",
        PARLO_TRUST_PROXY: "true",
        PARLO_COOKIE_SECURE: "false",
        // Valores ficticios: o provider fake nao gasta nada, mas o calculo de custo exige precos.
        PARLO_MODEL_PRICES: JSON.stringify(Object.fromEntries(MODELS.map((m) => [m, PRICE]))),
        PARLO_CORS_ORIGINS: JSON.stringify([FRONTEND_URL]),
        PARLO_DATABASE_URL:
          process.env.PARLO_DATABASE_URL ?? "postgresql+asyncpg://parlo:parlo@localhost:5432/parlo",
      },
    },
    {
      command: `npm run build && npm run preview -- --port ${PREVIEW_PORT} --strictPort`,
      url: FRONTEND_URL,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
  ],
})
