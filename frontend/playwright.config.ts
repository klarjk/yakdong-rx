// E2E 설정 — ADR-002 2-6 #10. 001-N18 소유, 노드는 고치지 않는다. 자기 시험은 e2e/<폴더 이름>.spec.ts 하나.
//
// - 맥에서 개발용 서버(`python -m yakdong_rx.dev`)가 **빌드된 화면을 직접 내주는** 모양으로 돈다(설치본과
//   같은 서빙 경로). `npm run e2e`가 먼저 빌드한다.
// - 포트는 YAKDONG_E2E_PORT(합류 8610 · 노드별 8611~8614). `reuseExistingServer: false` — 다른 워크트리의
//   서버로 시험이 도는 일을 막는다.
// - 자료 폴더는 실행마다 새 임시 폴더(YAKDONG_RX_HOME). 토큰도 실행마다 새로 만든다.
// 이 파일은 실행기와 각 워커에서 다시 읽힌다 — 토큰·폴더는 환경 변수에 한 번만 정해 물려준다.
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { randomBytes } from "node:crypto";

import { defineConfig, devices } from "@playwright/test";

import { e2ePort } from "./scripts/ports.ts";

const port = e2ePort();
process.env.YAKDONG_E2E_TOKEN ??= randomBytes(32).toString("base64url");
process.env.YAKDONG_E2E_HOME ??= mkdtempSync(join(tmpdir(), `yakdong-rx-e2e-${port}-`));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    locale: "ko-KR",
    viewport: { width: 1440, height: 900 },
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    command: `uv run --project .. python -m yakdong_rx.dev --port ${port}`,
    url: `http://127.0.0.1:${port}/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      YAKDONG_RX_DEV_TOKEN: process.env.YAKDONG_E2E_TOKEN,
      YAKDONG_RX_HOME: process.env.YAKDONG_E2E_HOME,
    },
  },
});
