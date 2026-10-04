// 처방 서식 E2E — 001-N10. 처방전을 서식으로 저장 → 약재를 바꿈 → 처방명으로 찾아 얹기(여정 J3, 성공 조건 4).
// 같은 이름으로 다시 저장하면 덮어쓸지 묻는다. 실행은 합류 노드(001-N11)가 한다. 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("처방전을 서식으로 저장하고 처방명으로 찾아 다시 얹는다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");

  // 환자 없이도 서식은 저장된다 — 서식은 환자 기록이 아니다
  await page.getByLabel("처방명", { exact: true }).fill("보중익기탕");
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("약재 1 이름").fill("황기");
  await page.getByLabel("약재 1 돈수").fill("3.75");
  await page.getByLabel("약재 2 이름").fill("감초");
  await page.getByLabel("약재 2 돈수").fill("1");

  await page.getByRole("button", { name: "서식 불러오기" }).click();
  await page.getByRole("button", { name: "현재 처방을 서식으로 저장" }).click();
  await expect(page.getByText("서식으로 저장했습니다 — 보중익기탕")).toBeVisible();

  // 같은 이름으로 다시 저장하면 묻는다
  await page.getByRole("button", { name: "현재 처방을 서식으로 저장" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("같은 이름의 서식이 있습니다")).toBeVisible();
  await dialog.getByRole("button", { name: "그만두기" }).click();
  await page.getByRole("button", { name: "처방 서식 닫기" }).click();

  // 약재·처방명을 바꾼 뒤 서식을 얹으면 서식의 약재로 통째 바뀐다
  await page.getByLabel("처방명", { exact: true }).fill("다른 처방");
  await page.getByLabel("약재 1 이름").fill("당귀");
  await page.getByLabel("약재 1 돈수").fill("2");
  await page.getByLabel("약재 3 이름").fill("천궁");
  // 후보 목록이 열려 있는 동안 Base UI가 바깥을 aria-hidden으로 가린다 — 사람처럼 칸을 떠나 닫는다
  await page.keyboard.press("Tab");

  await page.getByRole("button", { name: "서식 불러오기" }).click();
  await page.getByLabel("처방명으로 찾기").fill("보중");
  await page.getByRole("button", { name: "보중익기탕 얹기" }).click();

  await expect(page.getByLabel("처방명", { exact: true })).toHaveValue("보중익기탕");
  await expect(page.getByLabel("약재 1 이름")).toHaveValue("황기");
  await expect(page.getByLabel("약재 1 돈수")).toHaveValue("3.75"); // 서버의 format_exact 그대로
  await expect(page.getByLabel("약재 2 이름")).toHaveValue("감초");
  await expect(page.getByLabel("약재 3 이름")).toHaveValue("");
  await expect(page.getByLabel("첩수")).toHaveValue("2");
  // 그램은 얹은 뒤 서버 미리보기가 다시 계산한다(3.75돈 × 4g × 2첩 = 30g)
  await expect(page.getByText("≈ 30 g").first()).toBeVisible();
});
