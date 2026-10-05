// 앱 껍데기 E2E — 001-N18. 토큰 다리 · 메뉴 4개와 해시 경로 · CSP · 글꼴.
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

test("메뉴 넷이 해시 경로로 화면을 바꾸고 고른 메뉴를 표시한다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");
  const nav = page.getByRole("navigation", { name: "메뉴" });

  await expect(nav.getByRole("link")).toHaveText(["처방전", "되돌리기", "불러오기", "설정"]);

  for (const [label, hash, heading] of [
    ["되돌리기", "#/prescription/deleted", "지운 처방"],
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
  expect(await page.evaluate(() => document.fonts.check('800 19px "Gothic A1"'))).toBe(true);
});
