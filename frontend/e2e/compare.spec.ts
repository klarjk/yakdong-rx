// 처방 비교 탭 E2E — 006-N4. 서식 찾기 줄의 [비교]로 담고 → 비교 탭에서 작성 중 처방과 나란히 보고 → [얹기]로 처방전에 얹는다.
// 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("서식을 비교에 담아 작성 중 처방과 견주고 처방전에 얹는다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");

  // 서식 하나를 저장한다
  await page.getByLabel("처방명", { exact: true }).fill("가짜비교탕");
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("약재 1 이름").fill("황기");
  await page.getByLabel("약재 1 돈수").fill("3.75");
  await page.getByLabel("약재 2 이름").fill("감초");
  await page.getByLabel("약재 2 돈수").fill("1");
  await page.getByRole("button", { name: "서식으로 저장" }).click();
  await expect(page.getByText("서식으로 저장했습니다 — 가짜비교탕")).toBeVisible();

  // 처방전에는 다른 약재(감초만 겹친다)
  await page.getByLabel("처방명", { exact: true }).fill("다른 처방");
  await page.getByLabel("약재 1 이름").fill("당귀");
  await page.getByLabel("약재 1 돈수").fill("2");

  // 서식 찾기 줄의 [비교] — 줄의 얹기는 일어나지 않는다
  await page.getByLabel("처방 불러오기").fill("가짜비교");
  await page.getByRole("button", { name: "가짜비교탕 비교에 담기" }).click();
  await expect(page.getByText("비교 탭에 추가되었습니다 (1/3)")).toBeVisible();
  await expect(page.getByRole("button", { name: "가짜비교탕 비교에서 빼기" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("처방명", { exact: true })).toHaveValue("다른 처방");
  await expect(page.getByRole("link", { name: "비교, 3개 중 1개 담김" })).toContainText("1/3");

  // 비교 탭 — 작성 중 칸과 담은 칸이 같은 약재 같은 줄로 놓인다
  await page.getByRole("link", { name: /^비교/ }).click();
  const picked = page.getByRole("region", { name: "가짜비교탕", exact: true });
  await expect(picked).toBeVisible();
  await expect(page.getByRole("region", { name: /\(작성 중\)$/ })).toBeVisible();
  await expect(page.getByRole("button", { name: "같은 약재 같은 줄" })).toHaveAttribute("aria-pressed", "true");
  await expect(picked.getByLabel("작성 중에 없는 약재").first()).toBeVisible(); // 황기는 작성 중에 없다

  // [얹기] — 처방전으로 돌아가 저장 안 한 편집을 버리고 서식이 얹힌다
  await picked.getByRole("button", { name: "가짜비교탕 얹기" }).click();
  await page.getByRole("button", { name: "버리고 진행" }).click();
  await expect(page.getByLabel("처방명", { exact: true })).toHaveValue("가짜비교탕");
  await expect(page.getByLabel("약재 1 이름")).toHaveValue("황기");
  await expect(page.getByLabel("약재 2 이름")).toHaveValue("감초");
  await expect(page.getByLabel("첩수")).toHaveValue("2");
  // 담긴 목록은 처방전으로 돌아와도 남는다
  await expect(page.getByRole("link", { name: "비교, 3개 중 1개 담김" })).toContainText("1/3");
});
