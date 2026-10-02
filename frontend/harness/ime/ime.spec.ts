// 한글 입력기(조합 중 글자) 시험 — 부품 기반(Base UI) 확정 조건(ADR-002 「확정하지 않은 것」). `npm run test:ime`.
// 셋째 시험은 Base UI #5574를 재현한다 — SuggestField의 조합 끝내기 처리를 빼면 실패한다.
import { expect, test, type Page } from "@playwright/test";

const HARNESS = "/harness/ime/index.html";

async function compose(page: Page, steps: string[], commit: string | null) {
  const cdp = await page.context().newCDPSession(page);
  for (const step of steps) {
    await cdp.send("Input.imeSetComposition", { text: step, selectionStart: step.length, selectionEnd: step.length });
  }
  if (commit !== null) await cdp.send("Input.insertText", { text: commit });
}

test("일반 입력칸: 조합 중 글자가 커밋 뒤 한 번만 남는다", async ({ page }) => {
  await page.goto(HARNESS);
  await page.getByLabel("처방명").click();
  await compose(page, ["ㅅ", "사", "삼"], "삼");
  await compose(page, ["ㅇ", "요"], "요");
  await compose(page, ["ㅇ", "으", "음"], "음");
  await expect(page.locator("#text")).toHaveText("삼요음");
  await expect(page.getByLabel("처방명")).toHaveValue("삼요음");
});

test("자동완성 칸: 조합 입력이 값으로 들어가고 후보가 뜬다", async ({ page }) => {
  await page.goto(HARNESS);
  await page.getByLabel("약재").click();
  await compose(page, ["ㄱ", "가", "감"], "감");
  await compose(page, ["ㅊ", "초"], "초");
  await expect(page.locator("#herb")).toHaveText("감초");
  await expect(page.getByRole("option", { name: "감초" })).toBeVisible();
});

test("자동완성 칸: 조합 중에 마우스로 후보를 고르면 남은 글자 없이 그 후보가 된다", async ({ page }) => {
  await page.goto(HARNESS);
  await page.getByLabel("약재").click();
  await compose(page, ["ㄱ", "가", "감"], "감");
  await compose(page, ["ㄱ", "구"], null); // 커밋하지 않은 조합 중 글자
  await page.getByRole("option", { name: "감국" }).click();
  await expect(page.locator("#herb")).toHaveText("감국");
  await expect(page.getByLabel("약재")).toHaveValue("감국");
});
