// 설치본 자동 확인 — 003-N9. DEV_PLAN-003 여정 J6·성공 조건 4.
// 조용히 설치된 앱을 띄워 처방 작성 → 저장 → 엑셀 발행 → 엑셀 가져오기를 조작하고 단계마다 캡처를 남긴다.
//
// - 붙는 대상은 설치본의 진짜 창이다(support/app.ts). 토큰은 진짜 창 다리가 건네고, 발행은 진짜 파일을 쓴다.
// - 가져오기의 파일 고르기는 운영체제 창이다 — 화면에서는 닿지 않아 support/file-dialog.ps1이 답한다.
// - 가짜 값만 쓴다(공개 저장소). 가져올 파일은 e2e/support/make_fake_xlsx.py가 만든 표본이다.
// - 캡처·발행물은 YAKDONG_RX_VERIFY_OUT에 쌓이고 워크플로가 결과물로 올린다.
import { copyFileSync, mkdirSync, openSync, readSync, closeSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { expect, test, type Browser, type Page } from "@playwright/test";

import { answerFileDialog, closeGracefully, dismissOpenWith, killIfRunning, launchInstalled, requireEnv, Shots } from "./support/app";

/** 발행 폴더의 앱 기본값(`config.DEFAULT_EXPORT_DIR`) — 새 자료 폴더라 설정을 건드리지 않았다. */
const exportDir = () => join(requireEnv("LOCALAPPDATA"), "yakdong-rx", "exports");

function isZip(path: string): boolean {
  const file = openSync(path, "r");
  try {
    const head = Buffer.alloc(2);
    readSync(file, head, 0, 2, 0);
    return head.toString("latin1") === "PK";
  } finally {
    closeSync(file);
  }
}

test("설치본에서 처방을 쓰고 저장·발행한 뒤 엑셀 처방전을 가져온다", async () => {
  // 빌드 기계 밖에서는 돌리지 않는다 — 설치본은 진짜 자료 폴더를 쓰므로 가짜 환자가 실제 장부에 들어가고
  // (장부에는 물리 삭제가 없다), 뒷정리가 떠 있는 앱을 강제로 끝낸다.
  if (process.env.GITHUB_ACTIONS !== "true") throw new Error("GitHub 윈도우 빌드에서만 돌립니다");
  const exe = requireEnv("YAKDONG_RX_INSTALLED_EXE");
  const out = requireEnv("YAKDONG_RX_VERIFY_OUT");
  const fixtures = requireEnv("YAKDONG_RX_VERIFY_FIXTURES");
  mkdirSync(out, { recursive: true });
  const shots = new Shots(out);

  let browser: Browser | undefined;
  let page: Page | undefined;
  try {
    await test.step("앱 실행", async () => {
      ({ browser, page } = await launchInstalled(exe));
      // 새 자료 폴더의 첫 실행 알림 — 화면이 서버에 닿았다는 뜻이다(토큰이 창 다리로 건너왔다).
      await expect(page.getByText("처음 실행했습니다.")).toBeVisible({ timeout: 60_000 });
      await shots.desktop("launch-desktop");
      await shots.page(page, "launch");
      await page.getByRole("button", { name: "알림 닫기" }).click();
    });
    if (!page) throw new Error("앱 화면이 없습니다");
    const app = page;

    await test.step("처방 작성", async () => {
      await app.getByRole("button", { name: "새로 입력" }).click();
      const dialog = app.getByRole("dialog");
      await dialog.getByLabel("차트번호").fill("0001");
      await dialog.getByLabel("이름").fill("홍길동");
      await dialog.getByRole("button", { name: "찾기" }).click();
      await expect(dialog.getByText("없는 차트번호입니다.")).toBeVisible();
      await dialog.getByRole("button", { name: "새로 등록" }).click();
      await expect(app.getByText("차트번호 1", { exact: true })).toBeVisible();

      await app.getByLabel("첩수").fill("2");
      await app.getByLabel("용량 cc").fill("100");
      await app.getByLabel("포수").fill("3");
      await app.getByLabel("약재 1 이름").fill("황기");
      await app.getByLabel("약재 1 돈수").fill("3.75");
      // 미리보기는 서버가 계산한다(3.75돈 × 4g × 2첩 = 30g) — 묶음 안의 계산 코드가 돈다는 뜻이다.
      await expect(app.getByText("≈ 30 g").first()).toBeVisible();
      await shots.page(app, "written");
    });

    await test.step("저장", async () => {
      await app.getByRole("button", { name: "저장", exact: true }).click();
      const saved = app.getByRole("banner").getByText(/저장됨 \d\d:\d\d/);
      const confirm = app.getByRole("button", { name: "이대로 저장" });
      await expect(saved.or(confirm)).toBeVisible();
      if (await confirm.isVisible()) await confirm.click();
      await expect(saved).toBeVisible();
      await shots.page(app, "saved");
    });

    await test.step("엑셀 발행", async () => {
      await app.getByRole("button", { name: "발행", exact: true }).click();
      // 빌드 기계에는 엑셀이 없을 수 있다 — 열기까지 됐든 파일만 만들었든 발행은 된 것이다.
      await expect(app.getByText(/^발행했습니다 — |^파일은 만들었지만 열지 못했습니다\.$/)).toBeVisible({ timeout: 60_000 });
      await shots.page(app, "published");
      await shots.desktop("published-desktop");
      // 엑셀이 없는 빌드 기계에서는 윈도우가 "이 파일을 열 앱 고르기" 창을 띄운다(윈도우 3회차 실측).
      // 다음 단계의 파일 고르기 창을 가리지 않게 닫는다.
      await dismissOpenWith();

      const files = readdirSync(exportDir()).filter((name) => name.endsWith(".xlsx") && !name.startsWith("~$"));
      expect(files, "발행 폴더의 xlsx").toHaveLength(1);
      const published = join(exportDir(), files[0]!);
      expect(isZip(published), "발행물이 xlsx(zip)인가").toBe(true);
      copyFileSync(published, join(out, "published.xlsx"));
    });

    await test.step("엑셀 가져오기", async () => {
      await app.getByRole("navigation", { name: "메뉴" }).getByRole("link", { name: "설정" }).click();
      await app.getByRole("button", { name: "가져오기 시작" }).click();
      await expect(app.getByRole("heading", { name: "엑셀 처방전 가져오기" })).toBeVisible();

      // 샘플 — 운영체제 파일 고르기 창이 뜬다
      await app.getByRole("button", { name: "샘플 고르기" }).click();
      await answerFileDialog(join(fixtures, "샘플.xlsx"));
      await expect(app.getByText("이 앱의 처방전 서식으로 알아봤습니다")).toBeVisible();
      await shots.page(app, "import-sample");
      await app.getByRole("button", { name: "샘플 템플릿 저장" }).click();
      await expect(app.getByText("샘플 템플릿을 저장했습니다. 이제 나머지 파일을 넣어 주세요.")).toBeVisible();

      // 가져올 파일
      await app.getByRole("button", { name: "파일 고르기" }).click();
      await answerFileDialog(join(fixtures, "정상-1.xlsx"));
      await expect(app.getByText("넣은 파일 1개")).toBeVisible();
      await app.getByRole("button", { name: "미리보기" }).click();
      const previewBox = app.getByRole("region", { name: "미리보기 결과" });
      await expect(previewBox.getByText("미리보기를 마쳤습니다.")).toBeVisible();
      await expect(previewBox.getByText(/^가져올 수 있음 1$/)).toBeVisible();
      await shots.page(app, "import-preview");

      await app.getByRole("button", { name: "가져오기 (1개)" }).click();
      const resultBox = app.getByRole("region", { name: "가져오기 결과" });
      await expect(resultBox.getByText("가져오기를 마쳤습니다.")).toBeVisible();
      await expect(resultBox.getByText(/^가져옴 1$/)).toBeVisible();
      await shots.page(app, "import-done");

      // 가져온 가짜 환자가 환자 화면에 보인다
      await app.getByRole("button", { name: "설정으로" }).click();
      await app.getByRole("navigation", { name: "메뉴" }).getByRole("link", { name: "불러오기" }).click();
      await app.getByRole("searchbox", { name: "환자 찾기" }).fill("김가짜");
      await expect(app.getByRole("row").filter({ hasText: "김가짜" })).toHaveCount(1);
      await shots.page(app, "imported-patient");
    });

    await test.step("앱 종료", async () => {
      await browser?.close(); // 붙은 줄만 끊는다 — 앱은 그대로다
      browser = undefined;
      await closeGracefully();
    });
  } finally {
    // 어디서 멈췄든 마지막 화면을 남긴다 — 기동 실패 상자·운영체제 창은 바탕 화면 캡처에만 보인다.
    await shots.desktop("final-desktop").catch(() => undefined);
    if (browser && page) await shots.page(page, "final").catch(() => undefined);
    await browser?.close().catch(() => undefined);
    await killIfRunning();
  }
});
