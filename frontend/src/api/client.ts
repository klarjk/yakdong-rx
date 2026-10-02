// API 호출 계층 — 모든 화면은 이 클라이언트로만 서버를 부른다(직접 fetch 금지, ADR-002 4-3).
// 001-N18 소유. 노드는 가져다 쓰고 고치지 않는다(ADR-002 2-6 #4).
//
// 이 파일에 처방 변경용 낙관적 갱신 도우미를 두지 않는다(ADR-002 3-7) — 서버 응답이 오기 전에
// 저장된 것처럼 보이지 않는다. 화면 계산·숫자 서식·정규화 함수도 두지 않는다(ADR-002 3).
import createClient, { type Middleware } from "openapi-fetch";

import { getToken } from "./bridge";
import type { paths } from "./schema";

export const TOKEN_HEADER = "X-Yakdong-Token";

type AuthFailureListener = () => void;
const authFailureListeners = new Set<AuthFailureListener>();

/** 토큰을 못 얻었거나 서버가 401을 돌려줬을 때 불린다. 앱 껍데기가 "앱을 다시 시작하세요"를 보인다. */
export function onAuthFailure(listener: AuthFailureListener): () => void {
  authFailureListeners.add(listener);
  return () => authFailureListeners.delete(listener);
}

export function notifyAuthFailure(): void {
  for (const listener of authFailureListeners) listener();
}

const tokenMiddleware: Middleware = {
  async onRequest({ request }) {
    let token: string;
    try {
      token = await getToken();
    } catch (error) {
      notifyAuthFailure();
      throw error;
    }
    request.headers.set(TOKEN_HEADER, token);
    return request;
  },
  onResponse({ response }) {
    if (response.status === 401) notifyAuthFailure();
    return response;
  },
};

/** 같은 출처의 서버. 기준 주소를 비워 두면 화면을 내준 출처(설치본·E2E)나 Vite 프록시(개발)로 간다. */
export const api = createClient<paths>({ baseUrl: "" });
api.use(tokenMiddleware);
