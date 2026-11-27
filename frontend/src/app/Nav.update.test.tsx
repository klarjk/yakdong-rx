import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CompareProvider, MAX_PICKS, useCompare, type ComparePick } from "@/features/compare/state";

import { Nav } from "./Nav";
import { SessionProvider } from "./session";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 시험용 클라이언트에 기준 주소를 준다(ComparePage.test와 같은 방식).
vi.mock("@/api/client", async () => {
  const { default: createClient } = await import("openapi-fetch");
  return {
    api: createClient({ baseUrl: "http://127.0.0.1", fetch: (request: Request) => globalThis.fetch(request) }),
    onAuthFailure: () => () => undefined,
  };
});

const DOWNLOADING = "새 판을 받는 중입니다";
const READY = "새 판을 받았습니다 — 다시 켜면 새 판이 적용됩니다";

type Status = { active: boolean; started: number; ready: number };
type Step = Status | number;

// 조회마다 큐 앞에서 하나씩 꺼내 응답한다. 큐가 비면 마지막 응답을 되풀이한다.
let queue: Step[] = [];
let last: Step = { active: true, started: 0, ready: 0 };
let statusCalls = 0;

function respond(step: Step): Response {
  if (typeof step === "number") return new Response("{}", { status: step, headers: { "Content-Type": "application/json" } });
  return new Response(JSON.stringify(step), { status: 200, headers: { "Content-Type": "application/json" } });
}

beforeEach(() => {
  vi.useFakeTimers();
  queue = [];
  last = { active: true, started: 0, ready: 0 };
  statusCalls = 0;
  vi.stubEnv("DEV", false);
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation(async (input: Request | string | URL) => {
      const url = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      if (!url.includes("/api/settings/update-status")) return respond({ active: true, started: 0, ready: 0 });
      statusCalls += 1;
      const step = queue.length > 0 ? (queue.shift() as Step) : last;
      last = step;
      return respond(step);
    }),
  );
  window.pywebview = {
    api: { get_token: vi.fn<() => Promise<string>>().mockResolvedValue("tok"), set_dirty: vi.fn().mockResolvedValue(undefined) },
  };
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  delete window.pywebview;
});

const PICK = { kind: "user", id: 1 } as unknown as ComparePick;
const picks = (n: number): ComparePick[] => Array.from({ length: n }, (_, i) => ({ kind: "user", id: i + 1 }) as unknown as ComparePick);

function Toggler({ pick, label }: { pick: ComparePick; label: string }) {
  const { toggle } = useCompare();
  return <button onClick={() => toggle(pick)}>{label}</button>;
}

function renderNav() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <CompareProvider>
        <SessionProvider>
          <MemoryRouter initialEntries={["/prescription"]}>
            <Nav />
            <Toggler pick={PICK} label="담기시험" />
          </MemoryRouter>
        </SessionProvider>
      </CompareProvider>
    </QueryClientProvider>,
  );
}

/** 마운트 즉시의 첫 조회까지 흘려보낸다. */
async function flush() {
  for (let i = 0; i < 5; i++) {
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
  }
}
async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}
const has = (text: string) => screen.queryByText(text) !== null;

describe("받기 알림 (ADR-006 결정 16)", () => {
  it("마운트 즉시 첫 조회를 하고 수가 0이면 알림이 없다", async () => {
    renderNav();
    await flush();

    expect(statusCalls).toBe(1);
    expect(has(DOWNLOADING)).toBe(false);
    expect(has(READY)).toBe(false);
  });

  it("ready가 오르면 완료 알림이 닫기를 누를 때까지 남는다", async () => {
    queue = [{ active: true, started: 0, ready: 0 }, { active: true, started: 1, ready: 1 }];
    renderNav();
    await flush();
    await advance(5000);

    expect(has(READY)).toBe(true);
    await advance(60000);
    expect(has(READY)).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "알림 닫기" }));
    expect(has(READY)).toBe(false);
  });

  it("started만 오르면 받는 중 알림이 4초 뒤 사라진다", async () => {
    queue = [{ active: true, started: 0, ready: 0 }, { active: true, started: 1, ready: 0 }];
    renderNav();
    await flush();
    await advance(5000);

    expect(has(DOWNLOADING)).toBe(true);
    expect(has(READY)).toBe(false);
    await advance(3900);
    expect(has(DOWNLOADING)).toBe(true);
    await advance(200);
    expect(has(DOWNLOADING)).toBe(false);
  });

  it("같은 수가 다시 오면 알림이 다시 뜨지 않는다", async () => {
    queue = [{ active: true, started: 1, ready: 0 }];
    renderNav();
    await flush();
    expect(has(DOWNLOADING)).toBe(true);
    await advance(4100);
    expect(has(DOWNLOADING)).toBe(false);

    await advance(5000);
    await advance(5000);
    expect(statusCalls).toBeGreaterThanOrEqual(3);
    expect(has(DOWNLOADING)).toBe(false);
  });

  it("완료 알림을 닫은 뒤 같은 수가 오면 다시 뜨지 않는다", async () => {
    queue = [{ active: true, started: 1, ready: 1 }];
    renderNav();
    await flush();
    fireEvent.click(screen.getByRole("button", { name: "알림 닫기" }));

    await advance(10000);
    expect(has(READY)).toBe(false);
  });

  it("started와 ready가 함께 오르면 완료 알림만 뜬다", async () => {
    queue = [{ active: true, started: 0, ready: 0 }, { active: true, started: 2, ready: 1 }];
    renderNav();
    await flush();
    await advance(5000);

    expect(has(READY)).toBe(true);
    expect(has(DOWNLOADING)).toBe(false);
  });

  it("active가 거짓이면 조회를 멈추고 알림이 없다", async () => {
    queue = [{ active: false, started: 3, ready: 3 }];
    renderNav();
    await flush();
    const calls = statusCalls;

    await advance(30000);
    expect(statusCalls).toBe(calls);
    expect(has(READY)).toBe(false);
    expect(has(DOWNLOADING)).toBe(false);
  });

  it("active가 거짓이 되면 떠 있던 완료 알림을 거두고 조회를 멈춘다", async () => {
    queue = [{ active: true, started: 1, ready: 1 }, { active: false, started: 0, ready: 0 }];
    renderNav();
    await flush();
    expect(has(READY)).toBe(true);

    await advance(5000);
    expect(has(READY)).toBe(false);
    const calls = statusCalls;
    await advance(30000);
    expect(statusCalls).toBe(calls);
  });

  it("완료 알림이 떠 있는 동안 비교 담기 알림이 오면 그것이 보이고 사라진 뒤 완료 알림이 돌아온다", async () => {
    queue = [{ active: true, started: 1, ready: 1 }];
    renderNav();
    await flush();
    expect(has(READY)).toBe(true);

    fireEvent.click(screen.getByText("담기시험"));
    expect(screen.getByText(/비교 탭에 추가되었습니다/)).toBeInTheDocument();
    expect(has(READY)).toBe(false);

    await advance(4100);
    expect(screen.queryByText(/비교 탭에 추가되었습니다/)).toBeNull();
    expect(has(READY)).toBe(true);
  });

  it("완료 알림이 떠 있는 동안 가득 참 알림이 오면 그것이 보이고 사라진 뒤 완료 알림이 돌아온다", async () => {
    queue = [{ active: true, started: 1, ready: 1 }];
    function Filler() {
      const { toggle } = useCompare();
      return <button onClick={() => picks(MAX_PICKS + 1).forEach(toggle)}>가득시험</button>;
    }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <CompareProvider>
          <SessionProvider>
            <MemoryRouter>
              <Nav />
              <Filler />
            </MemoryRouter>
          </SessionProvider>
        </CompareProvider>
      </QueryClientProvider>,
    );
    await flush();
    expect(has(READY)).toBe(true);

    fireEvent.click(screen.getByText("가득시험"));
    expect(screen.getByText(/비교 탭이 가득 찼습니다/)).toBeInTheDocument();
    expect(has(READY)).toBe(false);

    await advance(6100);
    expect(screen.queryByText(/비교 탭이 가득 찼습니다/)).toBeNull();
    expect(has(READY)).toBe(true);
  });

  it("받는 중 알림 뒤에도 완료 알림이 돌아온다", async () => {
    queue = [{ active: true, started: 1, ready: 1 }, { active: true, started: 2, ready: 1 }];
    renderNav();
    await flush();
    expect(has(READY)).toBe(true);

    await advance(5000);
    expect(has(DOWNLOADING)).toBe(true);
    expect(has(READY)).toBe(false);

    await advance(4100);
    expect(has(DOWNLOADING)).toBe(false);
    expect(has(READY)).toBe(true);
  });

  it("401이면 조회를 멈춘다", async () => {
    queue = [401];
    renderNav();
    await flush();
    const calls = statusCalls;
    expect(calls).toBeGreaterThanOrEqual(1);

    await advance(30000);
    expect(statusCalls).toBe(calls);
    expect(has(READY)).toBe(false);
  });

  it("서버 오류(500)면 그 회차만 버리고 다음 5초에 다시 읽는다", async () => {
    queue = [500, { active: true, started: 1, ready: 1 }];
    renderNav();
    await flush();
    expect(statusCalls).toBe(1);
    expect(has(READY)).toBe(false);

    await advance(5000);
    expect(statusCalls).toBe(2);
    expect(has(READY)).toBe(true);
  });
it("잠깐 칸에 담기 알림이 떠 있을 때 받는 중 알림이 오면 나중 것인 받는 중 알림이 보인다", async () => {
    queue = [{ active: true, started: 0, ready: 0 }, { active: true, started: 1, ready: 0 }];
    renderNav();
    await flush();
    await advance(3000);
    fireEvent.click(screen.getByText("담기시험"));
    expect(screen.getByText(/비교 탭에 추가되었습니다/)).toBeInTheDocument();

    await advance(2000);
    expect(has(DOWNLOADING)).toBe(true);
    expect(screen.queryByText(/비교 탭에 추가되었습니다/)).toBeNull();
  });

  it("받는 중 알림이 떠 있을 때 담기 알림이 오면 나중 것인 담기 알림이 보인다", async () => {
    queue = [{ active: true, started: 1, ready: 0 }];
    renderNav();
    await flush();
    expect(has(DOWNLOADING)).toBe(true);

    fireEvent.click(screen.getByText("담기시험"));
    expect(screen.getByText(/비교 탭에 추가되었습니다/)).toBeInTheDocument();
    expect(has(DOWNLOADING)).toBe(false);
  });
});
