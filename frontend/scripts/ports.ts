// 포트 배정 — ADR-002 2-6 #11·#12. 001-N18 소유. 계산식은 이 파일 한 곳에만 둔다.
// 합류·메인 8610 · 001-N7 8611 · 001-N8 8612 · 001-N9 8613 · 001-N10 8614 (YAKDONG_E2E_PORT).

export const BASE_E2E_PORT = 8610;

export function e2ePort(env: NodeJS.ProcessEnv = process.env): number {
  return Number(env.YAKDONG_E2E_PORT ?? String(BASE_E2E_PORT));
}

/** 개발 실행의 Vite·서버 포트 — E2E 포트에서 유도한다. 예: 8612 → Vite 5175 · 서버 8602. */
export function devPorts(env: NodeJS.ProcessEnv = process.env): { vite: number; server: number } {
  const offset = e2ePort(env) - BASE_E2E_PORT;
  return { vite: 5173 + offset, server: 8600 + offset };
}
