import { CSPProvider } from "@base-ui/react/csp-provider";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";

import { createAppRouter } from "@/app/routes";
import { SessionProvider } from "@/app/session";
import { CompareProvider } from "@/features/compare/state";
import "@/styles/index.css";

const queryClient = new QueryClient({
  defaultOptions: {
    // 서버 상태는 같은 PC의 서버 하나에서 온다. 창 포커스마다 다시 받을 일이 없다.
    queries: { refetchOnWindowFocus: false },
  },
});

const root = document.getElementById("root");
if (root === null) throw new Error("#root가 없습니다");

createRoot(root).render(
  <StrictMode>
    {/* Base UI가 인라인 <style>을 끼워 넣지 않게 한다 — CSP의 style-src를 넓히지 않는다(ADR-002 4-6). */}
    <CSPProvider disableStyleElements>
      <QueryClientProvider client={queryClient}>
        <SessionProvider>
          <CompareProvider>
            <RouterProvider router={createAppRouter()} />
          </CompareProvider>
        </SessionProvider>
      </QueryClientProvider>
    </CSPProvider>
  </StrictMode>,
);
