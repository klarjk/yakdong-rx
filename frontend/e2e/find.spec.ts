// 찾기 탭 E2E — 010-N4. 처방명으로 찾기 → 펼쳐 보기(옆판 지면) → 서식으로 저장 → 서식 찾기 판에 그 서식이 뜬다.
// 사양서 docs/dev/design/find-tab/spec.md, ADR-009. 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("처방명으로 찾은 처방을 옆판에서 펼쳐 보고 서식으로 저장하면 서식 찾기에 뜬다", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await installLateBridge(page);
  await page.goto("/");

  // 찾을 처방 한 건 — 환자를 등록하고 약재 하나로 저장한다
  const card = page.getByRole("region", { name: "환자" });
  await card.getByPlaceholder("차트번호 또는 이름").fill("0777");
  await card.getByRole("button", { name: "찾기" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("차트번호").fill("0777");
  await dialog.getByLabel("이름").fill("박가짜");
  await dialog.getByRole("button", { name: "찾기" }).click();
  await dialog.getByRole("button", { name: "새로 등록" }).click();
  await expect(card.getByText("박가짜", { exact: true })).toBeVisible();
  await page.getByLabel("처방명", { exact: true }).fill("가짜찾기탕");
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("약재 1 이름").fill("백출");
  await page.getByLabel("약재 1 돈수").fill("2.5");
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("banner").getByText(/저장됨 \d\d:\d\d/)).toBeVisible();

  // 메뉴 「찾기」 — 화면 경로는 그대로다
  await page.getByRole("navigation", { name: "메뉴" }).getByRole("link", { name: "찾기" }).click();
  await expect(page).toHaveURL(/#\/patients$/);
  await expect(page.getByRole("heading", { level: 1, name: "찾기" })).toBeVisible();

  // 처방명 일부로 찾으면 처방 묶음에 그 처방 줄이 뜬다. 환자 묶음도 같은 글자로 따로 찾는다
  await page.getByRole("searchbox", { name: "찾기" }).fill("찾기탕");
  const list = page.getByRole("listbox", { name: "처방" });
  const line = list.getByRole("option", { name: /가짜찾기탕/ });
  await expect(line).toHaveCount(1);
  await expect(line).toContainText("777");
  await expect(line).toContainText("2첩");

  // 펼쳐 보기 — 줄을 고르면 옆판 지면에 약재 구성이 읽기 전용으로 보인다(그램 열 없음)
  await line.click();
  await expect(line).toHaveAttribute("aria-selected", "true");
  const side = page.getByRole("complementary", { name: "고른 처방" });
  await expect(side.getByRole("heading", { name: "가짜찾기탕" })).toBeVisible();
  await expect(side.getByRole("cell", { name: "백출" })).toBeVisible();
  await expect(side.getByRole("cell", { name: "2.5", exact: true })).toBeVisible();
  await expect(side.getByRole("columnheader", { name: "그램" })).toHaveCount(0);

  // 1280×800에서 화면이 가로·세로로 넘치지 않는다(사양서 대조 1)
  const overflow = await page.evaluate(() => {
    const main = document.querySelector("main")!;
    return { x: main.scrollWidth > main.clientWidth, y: main.scrollHeight > main.clientHeight };
  });
  expect(overflow).toEqual({ x: false, y: false });

  // 서식으로 저장 — 이름 칸은 처방명으로 미리 채워지고, 고친 이름으로 저장된다
  const actions = side.getByRole("button", { name: "서식으로 저장" });
  const before = (await actions.boundingBox())!;
  await actions.click();
  const name = side.getByLabel("서식 이름");
  await expect(name).toHaveValue("가짜찾기탕");
  await expect(name).toBeFocused();
  await name.fill("가짜찾기탕 서식");
  await side.getByRole("button", { name: "저장", exact: true }).click();
  await expect(side.getByText("저장했습니다 — 내 서식 「가짜찾기탕 서식」")).toBeVisible();
  // 결과 자리가 열려도 단추 줄은 움직이지 않는다(사양서 대조 6)
  const after = (await actions.boundingBox())!;
  expect(after.y).toBe(before.y);

  // 같은 이름으로 다시 저장하면 덮어쓸지 묻는다
  await actions.click();
  await name.fill("가짜찾기탕 서식");
  await side.getByRole("button", { name: "저장", exact: true }).click();
  await expect(side.getByText(/같은 이름의 서식이 이미 있습니다\. 덮어쓸까요\?/)).toBeVisible();
  await side.getByRole("button", { name: "그만두기" }).click();

  // 서식 찾기 판(처방전 화면)에 그 서식이 뜬다
  await page.getByRole("navigation", { name: "메뉴" }).getByRole("link", { name: "처방전" }).click();
  await page.getByLabel("처방 불러오기").fill("가짜찾기탕 서식");
  await expect(page.getByRole("button", { name: "가짜찾기탕 서식 얹기" })).toBeVisible();
});

test("기간 칸은 치는 동안 찾지 않고, 읽지 못한 기간은 서버 문장 한 줄로 거절한다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/#/patients");

  const finds: string[] = [];
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname === "/api/prescription/find") finds.push(`${url.searchParams.get("start")}|${url.searchParams.get("end")}`);
  });

  const start = page.getByLabel("기간 시작일");
  await start.click();
  await start.pressSequentially("11월");
  await page.waitForTimeout(400);
  expect(finds).toEqual([]);

  await start.press("Enter");
  const rxs = page.getByRole("region", { name: "처방" });
  await expect(rxs.getByRole("alert")).toHaveText("기간의 시작일을 날짜로 읽지 못했습니다 — 2026.7.24처럼 써 주세요.");
  expect(finds).toEqual(["11월|"]);

  await rxs.getByRole("button", { name: "기간 지우기" }).click();
  await expect(rxs.getByRole("alert")).toHaveCount(0);
  await expect(rxs.getByText("처방명이나 약재명을 치면 여기에 처방이 나옵니다")).toBeVisible();
});
