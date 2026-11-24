// 처방전 E2E — 001-N7. 환자 등록 → 약재 → 미리보기 → 저장(경고 확인) → 발행 → 지우기 → 되살리기, 첫 실행 알림.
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

  // 환자 등록
  await page.getByRole("button", { name: "새로 입력" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByText("차트번호나 이름으로 찾습니다.")).toBeVisible();
  await dialog.getByLabel("차트번호").fill("0001");
  await dialog.getByLabel("이름").fill("홍길동");
  await dialog.getByRole("button", { name: "찾기" }).click();
  await expect(dialog.getByText("없는 차트번호입니다.")).toBeVisible();
  await dialog.getByRole("button", { name: "새로 등록" }).click();
  // 앞의 0은 빠진 값으로 등록된다(ADR-003 §1)
  await expect(page.getByText("차트번호 1", { exact: true })).toBeVisible();

  // 약재와 세 칸 — 같은 약재 두 줄은 저장 때 경고 확인을 부른다
  await page.getByLabel("첩수").fill("2");
  await page.getByLabel("용량 cc").fill("100");
  await page.getByLabel("포수").fill("3");
  await page.getByLabel("약재 1 이름").fill("황기");
  await page.getByLabel("약재 1 돈수").fill("3.75");
  await page.getByLabel("약재 2 이름").fill("황기");
  await page.getByLabel("약재 2 돈수").fill("1");

  // 미리보기는 서버가 계산한다(3.75돈 × 4g × 2첩 = 30g)
  await expect(page.getByText("≈ 30 g").first()).toBeVisible();

  await expect(page.getByRole("banner").getByText("저장 전")).toBeVisible();
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(page.getByRole("dialog").getByText("확인해 주세요")).toBeVisible();
  await page.getByRole("button", { name: "이대로 저장" }).click();
  await expect(page.getByRole("banner").getByText(/저장됨 \d\d:\d\d/)).toBeVisible();

  // 발행 — 응답 흉내
  await page.route("**/api/prescription/*/export", (route) =>
    route.fulfill({
      json: { file_name: "261004_0001_홍길동.xlsx", warnings: [], missing_highlights: 0, opened: true },
    }),
  );
  await page.getByRole("button", { name: "발행", exact: true }).click();
  await expect(page.getByText("발행했습니다 — 261004_0001_홍길동.xlsx")).toBeVisible();

  // 지우기 → 되돌리기 화면에서 되살리기
  await page.getByRole("button", { name: "이 처방 지우기" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "지우기" }).click();
  await expect(page.getByText("지웠습니다.")).toBeVisible();

  // 되돌리기는 상단 메뉴에 없다(console-look 사양서 3-1) — 경로로 바로 간다.
  await page.evaluate(() => {
    window.location.hash = "#/prescription/deleted";
  });
  const row = page.getByRole("row", { name: /홍길동/ });
  await expect(row).toBeVisible();
  await row.getByRole("button", { name: /되살리기/ }).click();
  await expect(page.getByText("되살렸습니다")).toBeVisible();
  await expect(page.getByText("지운 처방이 없습니다.")).toBeVisible();
});
