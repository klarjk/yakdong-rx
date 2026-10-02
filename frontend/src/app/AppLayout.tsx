// 화면 틀 — 상단 띠 + 화면 자리. 토큰 실패(실패 모드 ⑤)면 화면 대신 다시 시작 안내를 보인다.
import { Suspense } from "react";
import { Outlet } from "react-router";

import { Nav } from "./Nav";
import { useAuthFailed } from "./session";

export function AppLayout() {
  const authFailed = useAuthFailed();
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
