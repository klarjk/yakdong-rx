// 한글 입력기 시험 설정 — `npm run test:ime`. 브라우저 원격 제어(CDP)로 조합 입력을 흉내 낸다.
// 실제 윈도우 입력기와 같다는 보장은 없다 — 실물 확인은 사람 손(001-N19·N12)이 한다.
import { defineConfig, devices } from "@playwright/test";

const port = 5199;

export default defineConfig({
  testDir: "./ime",
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${port}`, locale: "ko-KR" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npx vite --port ${port} --strictPort`,
    cwd: "..",
    url: `http://127.0.0.1:${port}/harness/ime/index.html`,
    reuseExistingServer: false,
  },
});
