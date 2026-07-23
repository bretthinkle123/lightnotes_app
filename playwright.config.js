// Playwright config for LightNotes' first browser-level regression lane
// (feature-3-analysis-flow, plan.md "Test strategy — the E2E lane"). Plain
// JS, no TS build — matches the project's build-free ethos. Runs against a
// REAL `uvicorn app.main:app` process (webServer below); every spec stubs
// only the two external boundaries (the Firebase vendor scripts + the
// `/analyze` fetch) and lets everything else — routing, static assets, the
// real app.js state machine, the real generative-background animation —
// run for real (plan.md's "stubs only the app's external boundaries, never
// its own state-machine code").
//
// A dedicated port (8791) — distinct from the dev-run/smoke-check port 8000
// (.pipeline/smoke.env) — so this lane never collides with a concurrently
// running `make run`/smoke-check server.
const { defineConfig, devices } = require('@playwright/test');

const E2E_PORT = 8791;
const E2E_BASE_URL = `http://127.0.0.1:${E2E_PORT}`;

module.exports = defineConfig({
  testDir: './e2e',
  // Generous per-test ceiling: specs deliberately wait through a stubbed
  // /analyze delay (~2500ms, see e2e/analyze-handoff.spec.js) plus real
  // browser render/animation time.
  timeout: 30000,
  fullyParallel: false,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: E2E_BASE_URL,
    trace: 'retain-on-failure',
  },
  // Boots the REAL backend (no fixtures/mocks at the server layer — every
  // spec's stubs live entirely in the browser via page.route()). ANTHROPIC_API_KEY
  // is deliberately left unset: /analyze is always intercepted in the browser
  // before it ever reaches this process, so the real key is never needed for
  // this lane (O2 constraint — no paid Claude key, no Firebase emulator).
  webServer: {
    command: `.venv/bin/python -m uvicorn app.main:app --port ${E2E_PORT}`,
    url: `${E2E_BASE_URL}/health`,
    reuseExistingServer: !process.env.CI,
    timeout: 30000,
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
});
