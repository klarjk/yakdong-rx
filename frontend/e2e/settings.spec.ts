// 설정 E2E — 001-N9. 여정 J4(우리 한의원 기준을 설정 화면만으로 맞춘다)·성공 조건 5·6.
// 실행은 합류 노드(001-N11)가 한다. 노드 포트는 YAKDONG_E2E_PORT=8613. 가짜 값만 쓴다(공개 저장소).
import { expect, test } from "@playwright/test";

import { installLateBridge } from "./support/bridge";

test("설정 화면에서 환산·계산식·약종을 맞추면 새 처방이 그 값으로 시작한다", async ({ page }) => {
  await installLateBridge(page);
  await page.goto("/#/settings");
  await expect(page.getByRole("heading", { name: "설정" })).toBeVisible();

  // 빈 칸은 기본값으로 채우지 않고 그 칸에 사유를 보인다(서버 검증 하나)
  const conversion = page.getByLabel("환산 1돈 (g)");
  await conversion.fill("");
  await page.getByRole("button", { name: "설정 저장" }).click();
  await expect(page.getByText("빨간 칸을 고쳐 주세요")).toBeVisible();
  await expect(page.getByText("값을 넣어 주세요")).toBeVisible();

  // 환산 1돈 · 두 계산식 · 약종 둘(나머지 셋은 비워 둔다)
  await conversion.fill("3.75");
  await page.getByLabel("첫째 줄 계수").fill("1.35");
  await page.getByLabel("첫째 줄 상수").fill("800");
  await page.getByLabel("둘째 줄 계수").fill("2");
  await page.getByLabel("둘째 줄 상수").fill("300");
  await page.getByLabel("약종 1", { exact: true }).fill("한재");
  await page.getByLabel("약종 1 첩수").fill("20");
  await page.getByLabel("약종 1 용량 cc").fill("120");
  await page.getByLabel("약종 1 포수").fill("42");
  await page.getByLabel("약종 2", { exact: true }).fill("반재");
  await page.getByLabel("약종 2 첩수").fill("10");
  await page.getByLabel("약종 2 용량 cc").fill("120");
  await page.getByLabel("약종 2 포수").fill("21");

  // 결제 정보 인쇄 끄기(성공 조건 6)
  await page.getByText("결제일·결제수단 인쇄").click();

  // 파일 이름 예시는 서버가 만든다
  await page.getByLabel("파일 이름 형식").fill("{이름}_{날짜}");
  await expect(page.getByText(/이렇게 저장됩니다 → 홍길동_\d{6}\.xlsx/)).toBeVisible();

  await page.getByRole("button", { name: "설정 저장" }).click();
  await expect(page.getByText("설정을 저장했습니다.")).toBeVisible();

  // 다시 열어도 저장값이 그대로다
  await page.reload();
  await expect(page.getByLabel("환산 1돈 (g)")).toHaveValue("3.75");
  await expect(page.getByLabel("약종 1", { exact: true })).toHaveValue("한재");
  await expect(page.getByRole("checkbox", { name: /결제일·결제수단 인쇄/ })).not.toBeChecked();

  // 처방전 화면 — 약종은 이름 있는 둘만, 고르면 세 칸이 프리셋 값으로 채워진다
  await page.goto("/#/prescription");
  const kinds = page.getByRole("radiogroup", { name: "약종" });
  await expect(kinds.getByRole("radio")).toHaveCount(2);
  await kinds.getByRole("radio", { name: "반재" }).click();
  await expect(page.getByLabel("첩수")).toHaveValue("10");
  await expect(page.getByLabel("용량 cc")).toHaveValue("120");
  await expect(page.getByLabel("포수")).toHaveValue("21");
  await expect(page.getByLabel("1돈 g")).toHaveValue("3.75");
});
