// 앱 껍데기 E2E — 001-N18. 토큰 다리 · 메뉴 3개와 해시 경로 · CSP · 글꼴.
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("늦게 주입된 다리로 토큰을 받아 첫 API 호출이 성공한다", async ({ page }) => {
  await installLateBridge(page);
  const boot = page.waitForResponse((r) => r.url().endsWith("/api/common/boot"));

  await page.goto("/");

  const response = await boot;
  expect(response.status()).toBe(200);
  expect(response.request().headers()["x-yakdong-token"]).toBeTruthy();
  await expect(page).toHaveURL(/#\/prescription$/);
});

test("메뉴 셋이 해시 경로로 화면을 바꾸고 고른 메뉴를 표시한다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "메뉴" });

  await expect(nav.getByRole("link")).toHaveText(["처방전", "비교", "불러오기", "설정"]);

  for (const [label, hash, heading] of [
    ["불러오기", "#/patients", "환자"],
    ["설정", "#/settings", "설정"],
  ] as const) {
    await nav.getByRole("link", { name: label }).click();
    await expect(page).toHaveURL(new RegExp(`${hash.replace(/[/#]/g, "\\$&")}$`));
    await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
    await expect(nav.getByRole("link", { name: label })).toHaveAttribute("aria-current", "page");
  }
});

test("토큰이 틀리면 화면 대신 다시 시작 안내를 보인다", async ({ page }) => {
  await installLateBridge(page, { token: "wrong-token" });

  await page.goto("/");

  await expect(page.getByRole("alert")).toContainText("앱을 다시 시작하세요");
});

test("CSP 위반 없이 뜨고 동봉 글꼴을 쓴다", async ({ page }) => {
  const violations: string[] = [];
  page.on("console", (msg) => {
    if (/Content Security Policy|Refused to/i.test(msg.text())) violations.push(msg.text());
  });
  await installLateBridge(page);

  const response = await page.goto("/");
  await page.getByRole("navigation", { name: "메뉴" }).waitFor();
  await page.evaluate(() => document.fonts.ready);

  expect(response?.headers()["content-security-policy"]).toContain("script-src 'self'");
  expect(violations).toEqual([]);
  expect(await page.evaluate(() => document.fonts.check('700 17px "Pretendard Variable"'))).toBe(true);
});

test("가장 좁은 창(1280)에서 받기 완료 알림 문구와 닫기 단추가 상단 띠 한 줄에 들어간다", async ({ page }) => {
  // 개발용 서버는 자동 업데이트가 꺼진 실행이라 창구 응답만 바꿔 넣는다(ADR-006 16-4 — 줄 너비 확인).
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.route("**/api/settings/update-status", (route) =>
    route.fulfill({ json: { active: true, started: 1, ready: 1 } }),
  );
  await installLateBridge(page);
  await page.goto("/");

  const line = page.getByRole("status").filter({ hasText: "새 판을 받았습니다" });
  const text = line.getByText("새 판을 받았습니다 — 다시 켜면 새 판이 적용됩니다");
  const close = line.getByRole("button", { name: "알림 닫기" });
  await expect(text).toBeVisible();
  await expect(close).toBeVisible();

  const header = (await page.locator("header").boundingBox())!;
  const box = (await close.boundingBox())!;
  expect(box.x + box.width).toBeLessThanOrEqual(header.x + header.width);
  expect(box.y).toBeGreaterThanOrEqual(header.y);
  expect(box.y + box.height).toBeLessThanOrEqual(header.y + header.height);
  // 문구가 잘리지 않았다.
  expect(await text.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);

  await close.click();
  await expect(text).toBeHidden();
});
