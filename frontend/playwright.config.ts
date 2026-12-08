import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: 0,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL ?? 'http://127.0.0.1:5173',
    trace: 'off',
  },
  projects: [
    {
      name: 'admin-onboarding',
      testMatch: '**/admin-onboarding.setup.ts',
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'chromium',
      testMatch: [
        '**/authentication.spec.ts',
        '**/admin.spec.ts',
        '**/medical-record.spec.ts',
        '**/xray-management.spec.ts',
        '**/report-generation.spec.ts',
        '**/consultation.spec.ts',
      ],
      dependencies: ['admin-onboarding'],
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'readiness',
      testMatch: '**/readiness.spec.ts',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5173 --strictPort',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
});
