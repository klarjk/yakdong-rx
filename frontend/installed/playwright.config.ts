// 설치본 자동 확인(003-N9) 설정 — GitHub 윈도우 빌드에서만 돈다(DEV_PLAN-003 여정 J6·성공 조건 4).
//
//   (frontend 폴더에서) npx playwright test --config installed/playwright.config.ts
//
// 브라우저를 띄우지 않는다 — 설치된 앱의 창에 붙는다(support/app.ts). 그래서 webServer·projects가 없고
// Playwright 브라우저를 내려받을 필요도 없다. 파일 이름이 `.spec.ts`가 아닌 것은 기본 E2E(`npm run e2e`)에
// 걸리지 않게 하려는 것이다.
//
// trace·video·HAR를 켜지 않는다 — 산출 폴더가 공개 결과물로 올라가고, 거기에는 요청 머리의 토큰이 실린다.
import { tmpdir } from "node:os";
import { join } from "node:path";

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: ".",
  testMatch: "journey.pw.ts",
  workers: 1,
  retries: 0,
  timeout: 10 * 60_000,
  expect: { timeout: 20_000 },
  reporter: [["list"]],
  outputDir: join(process.env.YAKDONG_RX_VERIFY_OUT ?? tmpdir(), "playwright"),
});
