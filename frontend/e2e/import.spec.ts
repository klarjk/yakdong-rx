// 엑셀 처방전 가져오기 E2E — 002-N5. 여정 J1~J5·성공 조건 1·2·10(화면 몫). 가짜 값만 쓴다(공개 저장소).
//
// 표본은 e2e/support/make_fake_xlsx.py가 내장 서식 사본에 가짜 값을 채워 `.generated/e2e-import/`에 만든다
// (커밋 대상이 아니다). 개발용 서버 화면은 다리가 없어 숨은 file input으로 올린다.
import { execFileSync } from "node:child_process";
import { join, resolve } from "node:path";

import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

const FRONTEND = process.cwd(); // `npm run e2e`는 frontend 폴더에서 돈다
const OUT = join(FRONTEND, ".generated", "e2e-import");
const sample = (name: string) => join(OUT, name);

test.beforeAll(() => {
  execFileSync(
    "uv",
    ["run", "--project", resolve(FRONTEND, ".."), "python", "-I", join(FRONTEND, "e2e/support/make_fake_xlsx.py"), OUT],
    { stdio: "inherit" },
  );
});

test("샘플로 칸을 맞추고 템플릿을 저장한 뒤 파일을 미리보기·가져오고 환자 화면에서 확인한다", async ({ page }) => {
  await installLateBridge(page);

  // J1 — 설정 화면에서 가져오기 화면으로
  await page.goto("/#/settings");
  await page.getByRole("button", { name: "가져오기 시작" }).click();
  await expect(page).toHaveURL(/#\/settings\/import/);
  await expect(page.getByRole("heading", { name: "엑셀 처방전 가져오기" })).toBeVisible();

  // 템플릿이 없으면 2단계는 막혀 있다
  await expect(page.getByRole("button", { name: "파일 올리기" })).toBeDisabled();

  // 성공 조건 1 — 샘플을 올리면 이 앱 서식으로 알아보고 필수 4항목 칸이 채워진다
  await page.getByLabel("샘플 파일").setInputFiles(sample("샘플.xlsx"));
  await expect(page.getByText("이 앱의 처방전 서식으로 알아봤습니다")).toBeVisible();
  const list = page.getByRole("list", { name: "항목" });
  const row = (label: string) => list.getByRole("button", { name: new RegExp(`^${label}`) });
  await expect(row("날짜 \\*")).toContainText("G1");
  await expect(row("차트번호 \\*")).toContainText("C1");
  await expect(row("이름 \\*")).toContainText("B2");
  await expect(row("처방명 \\*")).toContainText("G3");
  await expect(row("처방명 \\*")).toContainText("보중익기탕");

  // 성공 조건 2 — 항목을 고르고 다른 칸을 누르면 그 항목의 칸이 바뀐다. 원래 칸으로 되돌린다
  await row("처방명 \\*").click();
  await expect(page.getByText("「처방명」을(를) 놓을 칸을 누르세요.")).toBeVisible();
  await page.getByRole("button", { name: "B3", exact: true }).click();
  await expect(row("처방명 \\*")).toContainText("B3");
  await expect(row("처방명 \\*")).not.toContainText("G3");
  await row("처방명 \\*").click();
  await page.getByRole("button", { name: "G3", exact: true }).click();
  await expect(row("처방명 \\*")).toContainText("G3");
  await expect(row("처방명 \\*")).not.toContainText("B3");

  // J3 — 샘플 템플릿 저장
  await page.getByRole("button", { name: "샘플 템플릿 저장" }).click();
  await expect(page.getByText("샘플 템플릿을 저장했습니다. 이제 나머지 파일을 넣어 주세요.")).toBeVisible();

  // J4 — 파일 셋(정상 둘 · 필수 항목 비움 하나)을 올려 미리보기
  await page.getByLabel("가져올 파일").setInputFiles([sample("정상-1.xlsx"), sample("정상-2.xlsx"), sample("이름비움.xlsx")]);
  await expect(page.getByText("넣은 파일 3개")).toBeVisible();
  await page.getByRole("button", { name: "미리보기" }).click();
  const previewBox = page.getByRole("region", { name: "미리보기 결과" });
  await expect(previewBox.getByText("미리보기를 마쳤습니다.")).toBeVisible();
  await expect(previewBox.getByText(/^가져올 수 있음 2$/)).toBeVisible();
  await expect(previewBox.getByText(/^건너뜀 1$/)).toBeVisible();
  // 건너뛴 파일은 전체 진행에 사유별로 쌓인다
  const overview = page.getByRole("region", { name: "전체 진행" });
  await overview.locator("summary", { hasText: "필수 항목 없음" }).click();
  await expect(overview.getByText(/이름비움\.xlsx — 필수 항목 없음\(이름\)/)).toBeVisible();

  // J5·성공 조건 10(화면 몫) — 가져오기 뒤 결과에 가져온 수가, 전체 진행에 건너뛴 수와 건너뛴 파일 이름이 보인다
  await page.getByRole("button", { name: "가져오기 (2개)" }).click();
  const resultBox = page.getByRole("region", { name: "가져오기 결과" });
  await expect(resultBox.getByText("가져오기를 마쳤습니다.")).toBeVisible();
  await expect(resultBox.getByText(/^가져옴 2$/)).toBeVisible();
  await expect(overview.getByText(/가져옴 2 · 건너뜀 1 /)).toBeVisible();
  await expect(overview.getByText(/이름비움\.xlsx/)).toBeVisible();

  // 가져온 가짜 환자가 환자 화면에 보이고, 그 처방을 열면 가져온 처방 경고 띠가 뜬다
  await page.getByRole("button", { name: "설정으로" }).click();
  await page.goto("/#/patients");
  await page.getByRole("searchbox", { name: "환자 찾기" }).fill("김가짜");
  await expect(page.getByRole("row").filter({ hasText: "김가짜" })).toHaveCount(1);
  await page.getByRole("button", { name: "2 김가짜 처방 목록" }).click();
  await page.getByRole("dialog").getByRole("button", { name: /처방 열기$/ }).click();
  await expect(page.getByRole("status").filter({ hasText: "엑셀에서 가져온 처방입니다" })).toBeVisible();
});
