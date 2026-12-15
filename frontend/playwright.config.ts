import { defineConfig } from '@playwright/test'

const apiPort = 18170
const sitePort = 15173
const api = `http://127.0.0.1:${apiPort}`
const site = `http://127.0.0.1:${sitePort}`

export default defineConfig({
  testDir: './e2e',
  use: { browserName: 'chromium', baseURL: site },
  webServer: [
    {
      cwd: '..',
      command: `python -m examples.serve_browser_tests ${apiPort}`,
      url: `${api}/openapi.json`,
      gracefulShutdown: { signal: 'SIGINT', timeout: 5000 },
    },
    {
      command: `vite --host 127.0.0.1 --port ${sitePort} --strictPort`,
      env: { VITE_API_TARGET: api },
      url: site,
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5000 },
    },
  ],
})
