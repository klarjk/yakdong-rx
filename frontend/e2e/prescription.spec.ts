// 처방전 E2E — 001-N7(005-N6이 3열 화면에 맞춰 고침). 환자 등록 → 약재 → 미리보기 → 저장(경고 확인) → 발행(확인) →
// 과거 처방 줄에서 지우기 → 「삭제한 처방」 링크로 가서 되살리기, 첫 실행 알림. 확인과 결과는 대화상자가 아니라 단추 위 줄글이다.
//
// 발행은 응답을 흉내 낸다 — 실제 발행은 맥에서 연결 프로그램을 띄운다. 서버 발행은 pytest가 덮는다.
// 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("처방 한 건을 쓰고 저장·발행·지우기·되살리기까지 간다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/");

  // 새 자료 폴더 알림(실행마다 새 임시 폴더라 첫 실행이다)
  await expect(page.getByText("처음 실행했습니다.")).toBeVisible();
  await page.getByRole("button", { name: "알림 닫기" }).click();
  await expect(page.getByText("처음 실행했습니다.")).toBeHidden();

  // 환자 등록 — 환자 카드의 찾기 칸에서 못 찾으면 환자 찾기 대화상자가 받는다
  const card = page.getByRole("region", { name: "환자" });
  await card.getByPlaceholder("차트번호 또는 이름").fill("0001");
  await card.getByRole("button", { name: "찾기" }).click();
  // (앞선 시험이 넣은 환자의 번호가 일부 겹치면 후보 단계로, 아무도 없으면 안내와 함께 열린다 — 어느 쪽이든 다시 찾는다)
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("차트번호").fill("0001");
  await dialog.getByLabel("이름").fill("홍길동");
  await dialog.getByRole("button", { name: "찾기" }).click();
  await expect(dialog.getByText("없는 차트번호입니다.")).toBeVisible();
  await dialog.getByRole("button", { name: "새로 등록" }).click();
  // 앞의 0은 빠진 값으로 등록된다(ADR-003 §1)
  await expect(card.getByText("홍길동", { exact: true })).toBeVisible();
  await expect(card.getByText("1", { exact: true })).toBeVisible();

  // 약재와 세 칸 — 같은 약재 두 줄은 저장 때 경고 확인을 부른다
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("용량 cc").fill("100");
  await page.getByLabel("포수").fill("3");
  await page.getByLabel("약재 1 이름").fill("황기");
  await page.getByLabel("약재 1 돈수").fill("3.75");
  await page.getByLabel("약재 2 이름").fill("황기");
  await page.getByLabel("약재 2 돈수").fill("1");

  // 미리보기는 서버가 계산한다(3.75돈 × 4g × 2첩 = 30g)
  await expect(page.getByLabel("약재 1 그램")).toHaveText("30");

  await expect(page.getByRole("banner").getByText("저장 전")).toBeVisible();
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByText("확인이 필요합니다 — 아직 저장하지 않았습니다")).toBeVisible();
  await page.getByRole("button", { name: "확인하고 저장" }).click();
  await expect(page.getByRole("banner").getByText(/저장됨 \d\d:\d\d/)).toBeVisible();
  await expect(page.getByText("아직 발행 안 됨")).toBeVisible();

  // 미발행 표시는 지면 밖(아래)에 있다 — 30번째 약재 줄을 가리지 않는다(005-N8 결함 A)
  const sheet = page.locator(".pf-sheet");
  const sheetBox = (await sheet.boundingBox())!;
  const badgeBox = (await page.getByText("아직 발행 안 됨").boundingBox())!;
  expect(badgeBox.y).toBeGreaterThanOrEqual(sheetBox.y + sheetBox.height);

  // 인쇄 — 단추는 창의 인쇄를 부른다(창 인쇄는 흉내). 종이에는 지면만 A4 한 장으로 나온다(console-look 사양서 7절)
  await page.evaluate(() => {
    (window as unknown as { printed: number }).printed = 0;
    window.print = () => {
      (window as unknown as { printed: number }).printed += 1;
    };
  });
  await page.getByRole("button", { name: "인쇄", exact: true }).click();
  await expect.poll(() => page.evaluate(() => (window as unknown as { printed: number }).printed)).toBe(1);

  await page.emulateMedia({ media: "print" });
  await expect(page.getByRole("banner")).toBeHidden();
  await expect(page.getByRole("button", { name: "저장", exact: true })).toBeHidden();
  await expect(page.getByLabel("약종")).toBeHidden();
  await expect(page.getByText("아직 발행 안 됨")).toBeHidden();
  const printed = (await sheet.boundingBox())!;
  // 210×296mm(96dpi) — 화면 배율이 풀려 있다
  expect(Math.round(printed.width)).toBe(794);
  expect(Math.round(printed.height)).toBe(1119);
  expect(await page.locator(".pf-title").isVisible()).toBe(true);
  const pdf = (await page.pdf({ preferCSSPageSize: true })).toString("latin1");
  expect(pdf.match(/\/Type\s*\/Page[^s]/g) ?? []).toHaveLength(1);
  await page.emulateMedia({ media: "screen" });

  // 발행 — 응답 흉내
  await page.route("**/api/prescription/*/export", (route) =>
    route.fulfill({
      json: { file_name: "261004_0001_홍길동.xlsx", warnings: [], missing_highlights: 0 },
    }),
  );
  await page.getByRole("button", { name: "발행", exact: true }).click();
  await expect(page.getByText("이 처방을 발행할까요? — 아직 발행하지 않았습니다")).toBeVisible();
  await page.getByRole("button", { name: "발행합니다" }).click();
  await expect(page.getByText("발행했습니다 — 261004_0001_홍길동.xlsx")).toBeVisible();

  // 과거 처방 줄에서 지우기 → 「삭제한 처방」 링크로 되돌리기 화면에 가서 되살리기
  const history = page.getByRole("list", { name: "과거 처방 목록" });
  await history.getByRole("listitem").first().hover();
  await history.getByRole("button", { name: /삭제$/ }).click();
  await expect(page.getByText("이 처방을 삭제할까요? — 아직 지우지 않았습니다")).toBeVisible();
  await page.getByRole("button", { name: "삭제합니다" }).click();
  await expect(page.getByText("삭제했습니다")).toBeVisible();

  // 되돌리기는 상단 메뉴에 없다(console-look 사양서 3-1) — 과거 처방 머리의 링크로 간다.
  await page.getByRole("link", { name: "삭제한 처방" }).click();
  const row = page.getByRole("row", { name: /홍길동/ });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: /되살리기/ }).click();
  await expect(page.getByText("되살렸습니다")).toBeVisible();
  await expect(page.getByText("지운 처방이 없습니다.")).toBeVisible();
});

test("앱 안 인쇄가 결제 정보 인쇄·흑백 인쇄 설정을 발행과 같이 따른다", async ({ page }) => {
  // 설정 두 값만 바꿔 준다 — 결제 정보 인쇄 끔, 흑백 인쇄 켬(설정 저장 경로는 pytest가 덮는다)
  await page.route("**/api/prescription/options", async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    await route.fulfill({ response, json: { ...body, payment_print: false, mono_print: true } });
  });
  await installLateBridge(page);
  await page.goto("/");

  await page.getByLabel("결제일").fill("2026-10-04");
  await page.locator(".pf-tag").first().click();
  const picked = page.locator(".pf-tag input:checked + span").first();
  // 화면은 그대로다 — 고른 날짜가 보이고 고른 항목은 빨강이다
  await expect(page.locator(".pf-paydate-text")).toHaveText(/10월\s+4일/);
  await expect(picked).toHaveCSS("color", "rgb(255, 0, 0)");

  await page.emulateMedia({ media: "print" });
  await expect(page.locator(".pf-paydate-text")).toBeHidden();
  await expect(page.locator(".pf-paydate-blank")).toBeVisible();
  await expect(picked).toHaveCSS("color", "rgb(0, 0, 0)");
  await expect(picked).toHaveCSS("text-decoration-line", "underline");
  await page.emulateMedia({ media: "screen" });
});
