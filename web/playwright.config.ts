import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

// Two projects run the same specs: "online" with the engine up, "offline" with every request to the
// engine refused (the API is down). Both servers start here, so `npm run e2e` is one command.
const repo = path.resolve(__dirname, "..");
const python = process.platform === "win32" ? path.join(repo, ".venv", "Scripts", "python.exe") : path.join(repo, ".venv", "bin", "python");

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  projects: [
    { name: "online", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 720 } } },
    { name: "offline", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 720 } } },
  ],
  webServer: [
    {
      command: `"${python}" -m uvicorn api.main:app --port 8000`,
      cwd: repo,
      url: "http://127.0.0.1:8000/status",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run build && npm run start",
      url: "http://localhost:3000",
      reuseExistingServer: !process.env.CI,
      timeout: 300_000,
    },
  ],
});
