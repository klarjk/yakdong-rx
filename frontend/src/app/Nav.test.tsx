import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CompareProvider } from "@/features/compare/state";

import { Nav } from "./Nav";
import { SessionProvider, useEditStatus, type EditStatus } from "./session";

const setDirtyMock = vi.fn<(dirty: boolean) => Promise<void>>();

beforeEach(() => {
  setDirtyMock.mockReset();
  vi.stubEnv("DEV", false);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(
      async () =>
        new Response(JSON.stringify({ notices: [] }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    ),
  );
  window.pywebview = {
    api: { get_token: vi.fn<() => Promise<string>>().mockResolvedValue("tok"), set_dirty: setDirtyMock },
  };
});

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  delete window.pywebview;
});

function SetStatus({ status }: { status: EditStatus }) {
  const { set } = useEditStatus();
  return <button onClick={() => set(status)}>상태 지정</button>;
}

function renderNav(status?: EditStatus) {
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}>
      <CompareProvider>
        <SessionProvider>
          <MemoryRouter initialEntries={["/prescription"]}>
            <Nav />
            {status ? <SetStatus status={status} /> : null}
          </MemoryRouter>
        </SessionProvider>
      </CompareProvider>
    </QueryClientProvider>,
  );
}

describe("Nav", () => {
  it("메뉴 링크 세 개가 정해진 순서로 보이고 되돌리기는 메뉴에 없다", () => {
    renderNav();

    const labels = screen.getAllByRole("link").map((a) => a.textContent);
    expect(labels).toEqual(["처방전", "비교0/3", "불러오기", "설정"]);
  });

  it("편집 상태가 none이면 저장 표시가 없고 set_dirty(false)가 불린다", async () => {
    renderNav({ kind: "none" });
    fireEvent.click(screen.getByText("상태 지정"));

    expect(screen.queryByText(/저장 전/)).not.toBeInTheDocument();
    expect(screen.queryByText(/저장됨/)).not.toBeInTheDocument();
    await waitFor(() => expect(setDirtyMock).toHaveBeenCalledWith(false));
    expect(setDirtyMock).not.toHaveBeenCalledWith(true);
  });

  it("dirty이면 「저장 전」이 보이고 다리의 set_dirty(true)가 불린다", async () => {
    renderNav({ kind: "dirty" });
    fireEvent.click(screen.getByText("상태 지정"));

    expect(await screen.findByText("저장 전")).toBeInTheDocument();
    await waitFor(() => expect(setDirtyMock).toHaveBeenCalledWith(true));
  });

  it("saved이면 「저장됨 10:30」이 보이고 dirty는 해제된다", async () => {
    renderNav({ kind: "saved", at: "10:30" });
    fireEvent.click(screen.getByText("상태 지정"));

    expect(await screen.findByText("저장됨 10:30")).toBeInTheDocument();
    expect(screen.queryByText("저장 전")).not.toBeInTheDocument();
    expect(setDirtyMock).not.toHaveBeenCalledWith(true);
  });
});
