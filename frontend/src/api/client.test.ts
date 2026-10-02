import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

// jsdom 환경의 Request는 상대 주소를 풀지 못한다(브라우저와 다름) — 요청마다 기준 주소를 준다.
const OPTS = { baseUrl: "http://127.0.0.1" };

async function load() {
  vi.resetModules();
  vi.stubGlobal("fetch", fetchMock);
  const bridge = await import("./bridge");
  const client = await import("./client");
  return { bridge, client };
}

function ok(): Response {
  return new Response(JSON.stringify({ notices: [] }), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function bridgeWith(token: string) {
  window.pywebview = {
    api: {
      get_token: vi.fn<() => Promise<string>>().mockResolvedValue(token),
      set_dirty: vi.fn<(dirty: boolean) => Promise<void>>(),
    },
  };
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubEnv("DEV", false);
  delete window.pywebview;
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  delete window.pywebview;
});

describe("api 클라이언트", () => {
  it("요청 머리글 X-Yakdong-Token에 다리에서 받은 토큰을 싣는다", async () => {
    const { client } = await load();
    bridgeWith("tok-xyz");
    fetchMock.mockResolvedValue(ok());

    await client.api.GET("/api/common/boot", OPTS);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const request = fetchMock.mock.calls[0]![0];
    expect(request.headers.get("X-Yakdong-Token")).toBe("tok-xyz");
  });

  it("응답이 401이면 onAuthFailure 구독자를 부른다", async () => {
    const { client } = await load();
    bridgeWith("tok");
    fetchMock.mockResolvedValue(new Response("{}", { status: 401 }));
    const listener = vi.fn();
    client.onAuthFailure(listener);

    await client.api.GET("/api/common/boot", OPTS);

    expect(listener).toHaveBeenCalledTimes(1);
  });

  it("200 응답에는 구독자를 부르지 않는다", async () => {
    const { client } = await load();
    bridgeWith("tok");
    fetchMock.mockResolvedValue(ok());
    const listener = vi.fn();
    client.onAuthFailure(listener);

    await client.api.GET("/api/common/boot", OPTS);

    expect(listener).not.toHaveBeenCalled();
  });

  it("구독을 해지하면 더는 불리지 않는다", async () => {
    const { client } = await load();
    const listener = vi.fn();
    const off = client.onAuthFailure(listener);

    off();
    client.notifyAuthFailure();

    expect(listener).not.toHaveBeenCalled();
  });

  it("토큰을 못 얻으면 구독자를 부르고 요청은 나가지 않는다", async () => {
    const { bridge, client } = await load();
    const listener = vi.fn();
    client.onAuthFailure(listener);
    vi.useFakeTimers();

    // 다리가 없다 — 기본 상한(10초)이 지나면 거절된다.
    const call = expect(client.api.GET("/api/common/boot", OPTS)).rejects.toBeInstanceOf(
      bridge.TokenUnavailableError,
    );
    await vi.advanceTimersByTimeAsync(10_000);
    await call;

    expect(listener).toHaveBeenCalledTimes(1);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
