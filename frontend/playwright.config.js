import { defineConfig, devices } from '@playwright/test'

const appUrl = 'http://127.0.0.1:5173'

export default defineConfig({
  testDir: './tests',
  use: { baseURL: appUrl, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: 'npm run dev',
    url: appUrl,
    reuseExistingServer: !process.env.CI,
  },
})
