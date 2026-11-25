// 정보판 E2E — 006-N5. 확장이 없으면 정보판만(실제 서버 집계), 목록 확장이 있으면 [목록 | 정보판] 전환.
// 자료 폴더는 다른 시험과 공유하므로 숫자는 앞뒤 차이로 본다. 가짜 값만 쓴다(공개 저장소).
import { expect, test, type Page } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

async function count(page: Page, label: string): Promise<number> {
  const cell = page.locator(".ib-nums > div").filter({ hasText: label }).filter({ hasNotText: "이번 달" });
  const text = (await cell.first().locator(".ib-n").innerText()).replaceAll(",", "");
  return Number(text);
}

test("확장이 없으면 저장한 처방이 정보판 숫자와 자주 쓰는 약재에 오르고 서식 저장은 내 서식 숫자를 올린다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "정보판" })).toBeVisible();
  await expect(page.getByRole("tablist")).toHaveCount(0);

  // 환자 등록(처방 저장에 환자가 필요하다)
  const card = page.getByRole("region", { name: "환자" });
  await card.getByPlaceholder("차트번호 또는 이름").fill("0913");
  await card.getByRole("button", { name: "찾기" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("차트번호").fill("0913");
  await dialog.getByLabel("이름").fill("가짜환자");
  await dialog.getByRole("button", { name: "찾기" }).click();
  await dialog.getByRole("button", { name: "새로 등록" }).click();
  await expect(card.getByText("가짜환자", { exact: true })).toBeVisible();

  await expect(page.locator(".ib-nums .ib-n").first()).toBeVisible();
  const presBefore = await count(page, "처방");

  await page.getByLabel("처방명", { exact: true }).fill("가짜정보탕");
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("용량 cc").fill("100");
  await page.getByLabel("포수").fill("3");
  await page.getByLabel("약재 1 이름").fill("황기");
  await page.getByLabel("약재 1 돈수").fill("3.75");
  await expect(page.getByLabel("약재 1 그램")).toHaveText("30");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("banner").getByText(/저장됨 \d\d:\d\d/)).toBeVisible();

  await expect.poll(() => count(page, "처방")).toBe(presBefore + 1);
  const herbs = page.getByRole("region", { name: "자주 쓰는 약재" });
  await expect(herbs.getByRole("listitem").filter({ hasText: "황기" })).toBeVisible();

  // 서식으로 저장하면 같은 화면에서 내 서식 숫자가 1 늘어난다
  const formulaBefore = await count(page, "내 서식");
  await page.getByRole("button", { name: "서식으로 저장" }).click();
  await expect(page.getByText("서식으로 저장했습니다 — 가짜정보탕")).toBeVisible();
  await expect.poll(() => count(page, "내 서식")).toBe(formulaBefore + 1);
});

test("목록 확장이 있으면 목록 탭이 먼저이고 정보판을 다녀와도 목록 스크롤이 그대로이며 비교 탭을 다녀와도 정보판 선택이 남는다", async ({
  page,
}) => {
  await installLateBridge(page);
  await page.route("**/api/ext/slots", (route) =>
    route.fulfill({
      json: {
        list: { ext_id: "ext-a", title: "가짜 목록", poll_seconds: 5 },
        actions: [],
        status: [],
        formula_source: null,
        place: null,
      },
    }),
  );
  await page.route("**/api/ext/ext-a/list", (route) =>
    route.fulfill({
      json: {
        state: "ok",
        rows: Array.from({ length: 30 }, (_, i) => ({
          ref: `r${i}`,
          title: `가짜줄${i + 1}`,
          subtitle: "",
          badges: ["딱지"],
          group: "",
        })),
        more: false,
        message: "",
      },
    }),
  );
  await page.goto("/");

  const listTab = page.getByRole("tab", { name: /가짜 목록/ });
  const infoTab = page.getByRole("tab", { name: "정보판" });
  await expect(listTab).toHaveAttribute("aria-selected", "true");
  const scroller = page.getByTestId("ext-list-scroll");
  await expect(scroller.getByRole("button").first()).toBeVisible();

  await scroller.evaluate((el) => {
    el.scrollTop = 300;
  });
  await expect.poll(() => scroller.evaluate((el) => el.scrollTop)).toBe(300);

  await infoTab.click();
  await expect(infoTab).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".ib-nums")).toBeVisible();
  await listTab.click();
  await expect(listTab).toHaveAttribute("aria-selected", "true");
  await expect.poll(() => scroller.evaluate((el) => el.scrollTop)).toBe(300);

  // 정보판을 고르고 비교 탭에 갔다 오면 정보판 쪽이 남는다
  await infoTab.click();
  await page.getByRole("link", { name: /^비교/ }).click();
  await page.getByRole("link", { name: "처방전" }).first().click();
  await expect(page.getByRole("tab", { name: "정보판" })).toHaveAttribute("aria-selected", "true");
  await expect(page.locator(".ib-nums")).toBeVisible();
});
