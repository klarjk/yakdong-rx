// 되돌리기 화면 — 메뉴에 없는 화면이라 처방전으로 돌아가는 링크가 유일한 화면상 길이다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});

beforeEach(() => {
  vi.stubGlobal("fetch", async () =>
    new Response(JSON.stringify({ entries: [], total: 0 }), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("처방전으로 링크를 누르면 처방전 화면으로 돌아간다", async () => {
  // Arrange — 화면은 fetch 흉내를 낀 뒤에 불러온다(클라이언트가 만들어질 때의 fetch를 쥔다).
  const { default: DeletedPage } = await import("./DeletedPage");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/prescription/deleted"]}>
        <Routes>
          <Route path="/prescription/deleted" element={<DeletedPage />} />
          <Route path="/prescription" element={<p>처방전 화면</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  expect(await screen.findByText("지운 처방이 없습니다.")).toBeInTheDocument();

  // Act
  await userEvent.click(screen.getByRole("link", { name: "처방전으로" }));

  // Assert
  expect(screen.getByText("처방전 화면")).toBeInTheDocument();
});
