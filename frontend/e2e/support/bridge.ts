// E2E 흉내 창 다리 — 001-N18 소유. 화면 노드의 시험도 이것으로 토큰을 받는다.
//
// **다리를 페이지 스크립트 시작 뒤에 넣고 `pywebviewready`를 낸다**(ADR-002 4-5). 설치본의 pywebview도
// 다리를 비동기로 늦게 넣는다 — 미리·동기적으로 심으면 화면의 "다리 기다리기" 갈래가 시험에서 돌지 않는다.
import type { Page } from "@playwright/test";

export const E2E_TOKEN = (): string => {
  const token = process.env.YAKDONG_E2E_TOKEN;
  if (!token) throw new Error("YAKDONG_E2E_TOKEN이 없습니다 — playwright.config.ts가 정한다");
  return token;
};

/** 늦게 주입되는 흉내 다리를 건다. `set_dirty` 호출은 `window.__dirtyCalls`에 쌓인다. */
export async function installLateBridge(
  page: Page,
  { token = E2E_TOKEN(), delayMs = 300 }: { token?: string; delayMs?: number } = {},
): Promise<void> {
  await page.addInitScript(
    ({ token: t, delayMs: d }) => {
      const w = window as unknown as Record<string, unknown>;
      w.__dirtyCalls = [];
      window.addEventListener("DOMContentLoaded", () => {
        window.setTimeout(() => {
          w.pywebview = {
            api: {
              get_token: async () => t,
              set_dirty: async (dirty: boolean) => {
                (w.__dirtyCalls as boolean[]).push(dirty);
              },
            },
          };
          window.dispatchEvent(new Event("pywebviewready"));
        }, d);
      });
    },
    { token, delayMs },
  );
}
