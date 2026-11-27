// pywebview 창 다리 — 화면이 토큰을 받는 유일한 길(ADR-002 4-3·4-5). 001-N18 소유.
// 다리가 노출하는 메서드는 넷뿐이다: get_token · set_dirty · choose_folder · choose_import(ADR-003 3-5).
// choose_import는 고른 경로를 화면에 돌려주지 않는다 — 서버의 가져오기 목록에 넣고 개수만 준다.

/** 가져오기 고르기의 종류 — 샘플 하나 · 여러 파일 · 폴더 · 서식으로 넣을 파일 · 서식으로 넣을 폴더(ADR-007). */
export type ImportKind = "sample" | "files" | "folder" | "formula_files" | "formula_folder";

/** `error`: `""`(정상·취소) · `"origin"` · `"unknown"` · `"failed"` · 목록 상한 안내 문장. */
export type ImportChosen = { added: number; error: string };

type BridgeApi = {
  get_token: () => Promise<string>;
  set_dirty: (dirty: boolean) => Promise<void>;
  /** 폴더 고르기 창. 취소하면 빈 문자열. */
  choose_folder?: () => Promise<string>;
  /** 가져올 파일 고르기 창. 경로 대신 넣은 개수를 돌려준다. */
  choose_import?: (kind: ImportKind) => Promise<ImportChosen>;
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

/** 폴더 고르기 창을 쓸 수 있는가. 다리가 없는 개발 실행(브라우저)에서는 거짓이다. */
export function canChooseFolder(): boolean {
  return typeof window.pywebview?.api?.choose_folder === "function";
}

/** 폴더 고르기 창을 띄운다. 고른 경로를 돌려주고, 취소했거나 다리가 없으면 `null`. */
export async function chooseFolder(): Promise<string | null> {
  const choose = window.pywebview?.api?.choose_folder;
  if (!choose) return null;
  const path = await choose();
  return path || null;
}

/**
 * 가져오기 고르기 창·파이썬 드롭 처리기를 쓸 수 있는가. 거짓이면(다리 없는 개발 실행) 화면이 파일 입력과
 * 드롭을 올리기로 받는다. 참이면 화면의 드롭은 올리지 않는다 — 파이썬 처리기와 두 번 넣지 않게(ADR-003 3-2).
 */
export function canChooseImport(): boolean {
  return typeof window.pywebview?.api?.choose_import === "function";
}

/** 가져오기 고르기 창을 띄운다. 다리가 없으면 `null`. */
export async function chooseImport(kind: ImportKind): Promise<ImportChosen | null> {
  const choose = window.pywebview?.api?.choose_import;
  if (!choose) return null;
  return choose(kind);
}

/** 시험 전용 — 붙잡아 둔 토큰을 비운다. */
export function resetTokenForTests(): void {
  tokenPromise = null;
}
