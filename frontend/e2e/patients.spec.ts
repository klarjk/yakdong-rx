// 환자 화면 E2E — 001-N8. 등록 → 찾기(앞의 0) → 고치기 → 처방 쓰기로 처방전 화면이 그 환자로 열린다.
// 실행은 합류 노드(001-N11)가 한다. 노드 포트 YAKDONG_E2E_PORT=8612. 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("환자를 등록·찾기·고치고 그 환자의 새 처방을 연다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/#/patients");
  await expect(page.getByRole("heading", { level: 1, name: "찾기" })).toBeVisible();

  // 등록 — 숫자로만 된 차트번호는 앞의 0을 뺀 값이 정본이다(ADR-003 §1)
  await page.getByRole("button", { name: "새 환자 등록" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("차트번호").fill("0123");
  await dialog.getByLabel("이름").fill("홍길동");
  await dialog.getByRole("button", { name: "등록" }).click();
  await expect(page.getByText("등록했습니다 — 123 홍길동")).toBeVisible();

  // 앞의 0만 다른 번호는 같은 번호로 거절되고 대화상자가 열린 채 칸 아래에 사유가 붙는다
  await page.getByRole("button", { name: "새 환자 등록" }).click();
  await dialog.getByLabel("차트번호").fill("123");
  await dialog.getByLabel("이름").fill("김철수");
  await dialog.getByRole("button", { name: "등록" }).click();
  await expect(dialog.getByText("이미 등록된 차트번호입니다.")).toBeVisible();
  await expect(dialog.getByLabel("차트번호")).toHaveAttribute("aria-invalid", "true");
  await dialog.getByRole("button", { name: "취소" }).click();

  // 동명이인 — 둘 다 보이고 아무것도 자동으로 고르지 않는다
  await page.getByRole("button", { name: "새 환자 등록" }).click();
  await dialog.getByLabel("차트번호").fill("456");
  await dialog.getByLabel("이름").fill("홍길동");
  await dialog.getByRole("button", { name: "등록" }).click();
  await expect(page.getByText("등록했습니다 — 456 홍길동")).toBeVisible();

  const search = page.getByRole("searchbox", { name: "찾기" });
  await search.fill("홍길동");
  const rows = page.getByRole("row").filter({ hasText: "홍길동" });
  await expect(rows).toHaveCount(2);
  await expect(rows.filter({ hasText: "123" })).toHaveCount(1);

  // 고치기 — 이름만 바꾼다
  await page.getByRole("button", { name: "123 홍길동 고치기" }).click();
  await expect(dialog.getByLabel("차트번호")).toHaveValue("123");
  await dialog.getByLabel("이름").fill("홍길순");
  await dialog.getByRole("button", { name: "고치기" }).click();
  await expect(page.getByText("고쳤습니다 — 123 홍길순")).toBeVisible();

  // 처방 쓰기 — 앞의 0을 붙여 찾아도 같은 환자다. 처방전 화면이 그 환자로 열린다
  await search.fill("0123");
  await page.getByRole("button", { name: "123 홍길순 처방 쓰기" }).click();
  // 처방전 화면은 환자를 연 뒤 주소의 환자 번호를 지운다 — 주소가 아니라 화면으로 확인한다
  await expect(page).toHaveURL(/#\/prescription/);
  const card = page.getByRole("region", { name: "환자" });
  await expect(card.getByText("123", { exact: true })).toBeVisible();
  await expect(card.getByText("홍길순", { exact: true })).toBeVisible();
});
