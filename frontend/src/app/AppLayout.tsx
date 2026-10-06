// 화면 틀 — 상단 띠 + 화면 자리. 토큰 실패(실패 모드 ⑤)면 화면 대신 다시 시작 안내를 보인다.
import { Suspense, useEffect } from "react";
import { Outlet } from "react-router";

import { Nav } from "./Nav";
import { useAuthFailed } from "./session";

/**
 * 파일을 창에 놓으면 웹뷰는 그 파일로 창을 옮긴다 — 자기 출처를 떠나 토큰·다리가 끊긴다. 어느 화면이든
 * 문서 전체의 끌어 놓기 기본 동작을 막는다(ADR-003 3-4). 놓인 파일은 가져오기 화면·파이썬 처리기가 받는다.
 * 파일을 끌 때만 막는다 — 입력칸 사이의 글자 끌어 놓기는 그대로 둔다.
 */
function usePreventFileNavigation() {
  useEffect(() => {
    const prevent = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
    };
    document.addEventListener("dragover", prevent);
    document.addEventListener("drop", prevent);
    return () => {
      document.removeEventListener("dragover", prevent);
      document.removeEventListener("drop", prevent);
    };
  }, []);
}

export function AppLayout() {
  const authFailed = useAuthFailed();
  usePreventFileNavigation();
  return (
    <div className="flex h-full flex-col">
      <Nav />
      <main className="min-h-0 flex-1 overflow-auto">
        {authFailed ? (
          <div role="alert" className="flex h-full flex-col items-center justify-center gap-2">
            <p className="m-0 text-page font-extrabold">앱을 다시 시작하세요.</p>
            <p className="m-0 text-body text-muted">창을 닫고 바탕화면 아이콘으로 다시 여세요.</p>
          </div>
        ) : (
          <Suspense fallback={null}>
            <Outlet />
          </Suspense>
        )}
      </main>
    </div>
  );
}
