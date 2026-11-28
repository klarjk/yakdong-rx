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
// 서식 가져오기 표본 — 앱 발행 함수로 만든다(복용주의 도형 강조가 실물 모양으로 남는다, 007-N5).
const FORMULA_OUT = join(FRONTEND, ".generated", "e2e-formula-import");
const formulaSample = (name: string) => join(FORMULA_OUT, name);

test.beforeAll(() => {
  execFileSync(
    "uv",
    ["run", "--project", resolve(FRONTEND, ".."), "python", "-I", join(FRONTEND, "e2e/support/make_fake_xlsx.py"), OUT],
    { stdio: "inherit" },
  );
  execFileSync(
    "uv",
    [
      "run",
      "--project",
      resolve(FRONTEND, ".."),
      "python",
      "-I",
      join(FRONTEND, "e2e/support/make_fake_formula_xlsx.py"),
      FORMULA_OUT,
    ],
    { stdio: "inherit" },
  );
});

test("샘플로 칸을 맞추고 템플릿을 저장한 뒤 파일을 미리보기·가져오고 환자 화면에서 확인한다", async ({ page }) => {
  await installLateBridge(page);

  // J1 — 설정 화면에서 가져오기 화면으로
  await page.goto("/#/settings");
  await page.getByRole("button", { name: "엑셀 처방전 가져오기" }).click();
  await page.getByRole("button", { name: "가져오기 시작" }).click();
  await expect(page).toHaveURL(/#\/settings\/import/);
  await expect(page.getByRole("heading", { name: "엑셀 처방전 가져오기" })).toBeVisible();

  // 템플릿이 없으면 2단계는 막혀 있다
  await expect(page.getByRole("button", { name: "파일 올리기", exact: true })).toBeDisabled();

  // 성공 조건 1 — 샘플을 올리면 이 앱 서식으로 알아보고 필수 4항목 칸이 채워진다
  await page.getByLabel("샘플 파일").setInputFiles(sample("샘플.xlsx"));
  await expect(page.getByText("이 앱의 처방전 서식으로 알아봤습니다")).toBeVisible();
  const list = page.getByRole("list", { name: "항목" });
  const row = (label: string) => list.getByRole("button", { name: new RegExp(`^${label}`) });
  await expect(row("날짜 \\*")).toContainText("G1");
  await expect(row("차트번호 \\*")).toContainText("C1");
  await expect(row("이름 \\*")).toContainText("B2");
  await expect(row("처방명 \\*")).toContainText("G3");
  await expect(row("처방명 \\*")).toContainText("가짜처방갑");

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
  await page.getByLabel("가져올 파일", { exact: true }).setInputFiles([sample("정상-1.xlsx"), sample("정상-2.xlsx"), sample("이름비움.xlsx")]);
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

test("서식 폴더 파일을 서식 갈래로 넣어 같은 이름을 덮어쓰고 서식 찾기에서 고른다", async ({ page }) => {
  await installLateBridge(page);

  // 내 서식에 같은 이름이 미리 있다 — 가져오기에서 「같은 이름 있음」으로 걸린다
  await page.goto("/");
  await page.getByLabel("처방명", { exact: true }).fill("가짜서식탕");
  await page.getByLabel("약재 1 이름").fill("감초");
  await page.getByLabel("약재 1 돈수").fill("1");
  await page.getByRole("button", { name: "서식으로 저장" }).click();
  await expect(page.getByText("서식으로 저장했습니다 — 가짜서식탕")).toBeVisible();

  // 샘플 템플릿을 (다시) 저장한다 — 앱 발행 파일이라 이 앱 서식으로 알아본다
  await page.goto("/#/settings/import");
  await page.getByLabel("샘플 파일").setInputFiles(sample("샘플.xlsx"));
  await expect(page.getByText("이 앱의 처방전 서식으로 알아봤습니다")).toBeVisible();
  await page.getByRole("button", { name: "샘플 템플릿 저장" }).click();
  await expect(page.getByText("샘플 템플릿을 저장했습니다. 이제 나머지 파일을 넣어 주세요.")).toBeVisible();

  // 환자 처방 하나 + 서식 폴더의 파일 둘(개발 실행은 폴더를 못 넣어 「서식 파일 올리기」로 서식 갈래에 넣는다)
  await page.getByLabel("가져올 파일", { exact: true }).setInputFiles(formulaSample("환자.xlsx"));
  await expect(page.getByText("넣은 파일 1개")).toBeVisible();
  await page
    .getByLabel("서식으로 가져올 파일")
    .setInputFiles([formulaSample("서식/가짜서식탕.xlsx"), formulaSample("서식/새가짜서식탕.xlsx")]);
  await expect(page.getByText("넣은 파일 3개")).toBeVisible();

  const overview = page.getByRole("region", { name: "전체 진행" });
  const patientCell = overview.getByRole("group", { name: "환자 처방" });
  const formulaCell = overview.getByRole("group", { name: "서식" });
  await expect(patientCell.getByText("1개", { exact: true })).toBeVisible();
  await expect(formulaCell.getByText("2개 · 내 서식으로 들어갑니다")).toBeVisible();

  // 미리보기 — 같은 이름은 기본 건너뜀, 환자 칸이 채워진 서식에는 「환자 정보 있음」
  await page.getByRole("button", { name: "미리보기" }).click();
  await expect(page.getByRole("region", { name: "미리보기 결과" }).getByText("미리보기를 마쳤습니다.")).toBeVisible();
  const taken = formulaCell.getByRole("list", { name: "같은 이름 있음" });
  const row = taken.getByRole("listitem").filter({ hasText: "가짜서식탕" });
  await expect(row.getByText("건너뜀", { exact: true })).toBeVisible();
  await expect(row.getByText("환자 정보 있음")).toBeVisible();
  await expect(taken.getByText("덮어쓰기 0 / 1")).toBeVisible();
  await expect(formulaCell.locator("summary", { hasText: "환자 정보 있음" })).toBeVisible();

  // 덮어쓰기 체크 — 응답 뒤 「덮어씀」과 되돌릴 수 없음 고지 두 자리
  await taken.getByRole("checkbox", { name: "가짜서식탕 덮어쓰기" }).click();
  await expect(taken.getByRole("checkbox", { name: "가짜서식탕 덮어쓰기" })).toBeChecked();
  await expect(row.getByText("덮어씀", { exact: true })).toBeVisible();
  await expect(taken.getByText("덮어쓰기 1 / 1")).toBeVisible();
  await expect(page.getByText("서식 1개는 덮어씁니다 — 되돌릴 수 없음")).toBeVisible();

  // 가져오기 — 서식 둘(덮어쓴 하나 포함)이 들어간다
  await page.getByRole("button", { name: /^가져오기 \(\d+개\)$/ }).click();
  const resultBox = page.getByRole("region", { name: "가져오기 결과" });
  await expect(resultBox.getByText("가져오기를 마쳤습니다.")).toBeVisible();
  await expect(resultBox.getByText(/서식 2\(덮어씀 1\)/)).toBeVisible();
  await expect(formulaCell.getByRole("list", { name: "같은 이름 있음" })).toBeHidden();

  // 서식 찾기에 둘 다 뜨고, 덮어쓴 서식은 파일의 약재로 얹힌다
  await page.goto("/");
  await page.getByLabel("처방 불러오기").fill("가짜서식");
  await expect(page.getByRole("button", { name: "새가짜서식탕 얹기" })).toBeVisible();
  await page.getByRole("button", { name: "가짜서식탕 얹기", exact: true }).click();
  await expect(page.getByLabel("처방명", { exact: true })).toHaveValue("가짜서식탕");
  await expect(page.getByLabel("약재 1 이름")).toHaveValue("생강");
});
