// 처방 서식 E2E — 001-N10. 처방전을 서식으로 저장 → 약재를 바꿈 → 처방명으로 찾아 얹기(여정 J3, 성공 조건 4).
// 같은 이름으로 다시 저장하면 덮어쓸지 묻는다. 실행은 합류 노드(001-N11)가 한다. 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("처방전을 서식으로 저장하고 처방명으로 찾아 다시 얹는다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");

  // 환자 없이도 서식은 저장된다 — 서식은 환자 기록이 아니다
  await page.getByLabel("처방명", { exact: true }).fill("가짜처방갑");
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("약재 1 이름").fill("황기");
  await page.getByLabel("약재 1 돈수").fill("3.75");
  await page.getByLabel("약재 2 이름").fill("감초");
  await page.getByLabel("약재 2 돈수").fill("1");

  // 서식 찾기 판은 가운데 열에 늘 있다. 결과와 확인은 단추 위 줄글로 뜬다
  await page.getByRole("button", { name: "서식으로 저장" }).click();
  await expect(page.getByText("서식으로 저장했습니다 — 가짜처방갑")).toBeVisible();

  // 같은 이름으로 다시 저장하면 묻는다 — [덮어씁니다]를 누르지 않으면 덮지 않는다
  await page.getByRole("button", { name: "서식으로 저장" }).click();
  await expect(page.getByText("같은 이름의 서식이 있습니다 — 덮어쓸까요?")).toBeVisible();
  await expect(page.getByText("되돌릴 수 없습니다 — 옛 내용이 사라지고 다시 불러올 수 없습니다.")).toBeVisible();

  // 약재·처방명을 바꾼 뒤 서식을 얹으면 서식의 약재로 통째 바뀐다
  await page.getByLabel("처방명", { exact: true }).fill("다른 처방");
  await page.getByLabel("약재 1 이름").fill("당귀");
  await page.getByLabel("약재 1 돈수").fill("2");
  await page.getByLabel("약재 3 이름").fill("천궁");
  await page.getByLabel("처방 불러오기").fill("가짜처방");
  await page.getByRole("button", { name: "가짜처방갑 얹기" }).click();

  await expect(page.getByLabel("처방명", { exact: true })).toHaveValue("가짜처방갑");
  await expect(page.getByLabel("약재 1 이름")).toHaveValue("황기");
  await expect(page.getByLabel("약재 1 돈수")).toHaveValue("3.75"); // 서버의 format_exact 그대로
  await expect(page.getByLabel("약재 2 이름")).toHaveValue("감초");
  await expect(page.getByLabel("약재 3 이름")).toHaveValue("");
  await expect(page.getByLabel("첩수")).toHaveValue("2");
  // 그램은 얹은 뒤 서버 미리보기가 다시 계산한다(3.75돈 × 4g × 2첩 = 30g)
  await expect(page.getByLabel("약재 1 그램")).toHaveText("30");
  // 고르면 후보만 비우고 찾기 칸은 남는다
  await expect(page.getByLabel("처방 불러오기")).toHaveValue("가짜처방");
  await expect(page.getByRole("button", { name: "가짜처방갑 얹기" })).toBeHidden();
});
