// pywebview 창 다리 — 화면이 토큰을 받는 유일한 길(ADR-002 4-3·4-5). 001-N18 소유.
// 다리가 노출하는 메서드는 둘뿐이다: get_token · set_dirty.

type BridgeApi = {
  get_token: () => Promise<string>;
  set_dirty: (dirty: boolean) => Promise<void>;
};

declare global {
  interface Window {
    pywebview?: { api?: BridgeApi };
  }
}

/** 다리를 기다리는 상한. 넘으면 실패 모드 ⑤("앱을 다시 시작하세요"). */
export const BRIDGE_WAIT_MS = 10_000;

export class TokenUnavailableError extends Error {
  constructor() {
    super("token unavailable");
    this.name = "TokenUnavailableError";
  }
}

function waitForBridge(timeoutMs: number): Promise<BridgeApi> {
  const ready = window.pywebview?.api;
  if (ready) return Promise.resolve(ready);
  return new Promise((resolve, reject) => {
    // pywebview는 페이지 스크립트가 시작된 뒤 다리를 비동기로 넣고 `pywebviewready`를 낸다.
    const timer = window.setTimeout(() => {
      window.removeEventListener("pywebviewready", onReady);
      reject(new TokenUnavailableError());
    }, timeoutMs);
    function onReady() {
      window.clearTimeout(timer);
      const api = window.pywebview?.api;
      if (api) resolve(api);
      else reject(new TokenUnavailableError());
    }
    window.addEventListener("pywebviewready", onReady, { once: true });
  });
}

let tokenPromise: Promise<string> | null = null;

/**
 * 토큰을 얻는다. 한 번 얻으면 메모리에 둔다 — 화면 저장소(localStorage 등)에 쓰지 않는다.
 * 1) 개발 실행이면 개발 토큰(운영 빌드에서는 이 갈래가 잘린다) 2) 다리가 있으면 get_token
 * 3) 없으면 `pywebviewready`를 최대 10초 기다린다.
 */
export function getToken(timeoutMs: number = BRIDGE_WAIT_MS): Promise<string> {
  if (tokenPromise) return tokenPromise;
  if (import.meta.env.DEV) {
    const devToken = import.meta.env.VITE_YAKDONG_DEV_TOKEN;
    tokenPromise = devToken ? Promise.resolve(devToken) : Promise.reject(new TokenUnavailableError());
    return tokenPromise;
  }
  tokenPromise = waitForBridge(timeoutMs).then(async (api) => {
    const token = await api.get_token();
    if (!token) throw new TokenUnavailableError();
    return token;
  });
  // 실패한 약속을 붙잡아 두지 않는다 — 다음 호출이 다시 시도할 수 있다.
  tokenPromise.catch(() => {
    tokenPromise = null;
  });
  return tokenPromise;
}

/** 저장 안 한 편집이 있는지 창에 알린다. 창을 닫을 때 확인 대화상자의 근거다(ADR-002 7-4). */
export function setDirty(dirty: boolean): void {
  const api = window.pywebview?.api;
  if (api) void api.set_dirty(dirty);
}

/** 시험 전용 — 붙잡아 둔 토큰을 비운다. */
export function resetTokenForTests(): void {
  tokenPromise = null;
}
