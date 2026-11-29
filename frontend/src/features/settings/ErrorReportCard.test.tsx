// 오류 보고 카드 — 서버가 준 목록을 그대로 보이고, 만들기·폴더 열기 결과를 알림 줄로 보인다(사양서 6절).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function serve(make: () => Response, open: () => Response = () => json({ opened: true })) {
  const calls: string[] = [];
  fetchMock.mockImplementation(async (request: Request) => {
    const { pathname } = new URL(request.url);
    calls.push(`${request.method} ${pathname}`);
    if (pathname === "/api/common/error-report" && request.method === "GET") {
      return json({
        included: ["가", "나"],
        excluded: ["다"],
        channels: [{ key: "github", label: "게시판", url: "https://example.invalid/new", note: "계정이 필요합니다." }],
      });
    }
    if (pathname === "/api/common/error-report" && request.method === "POST") return make();
    if (pathname === "/api/common/error-report/folder/open") return open();
    return json({ message: "없음" }, 404);
  });
  return calls;
}

async function renderCard() {
  const { ErrorReportCard } = await import("./ErrorReportCard");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ErrorReportCard />
    </QueryClientProvider>,
  );
}

function serveChannel(opened: boolean) {
  serve(() => json({ file_name: "x.txt" }));
  const base = fetchMock.getMockImplementation()!;
  const posted: { path: string; body: string }[] = [];
  fetchMock.mockImplementation(async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/common/error-report/channel/github/open") {
      posted.push({ path: `${request.method} ${pathname}`, body: await request.clone().text() });
      return json({ opened });
    }
    return base(request);
  });
  return posted;
}

describe("신고 창구", () => {
  it("창구 단추를 누르면 키로 열기를 요청하고 요청 본문에 주소를 싣지 않는다", async () => {
    const posted = serveChannel(true);
    const user = userEvent.setup();
    await renderCard();

    await user.click(await screen.findByRole("button", { name: "게시판 열기" }));

    expect(posted).toHaveLength(1);
    expect(posted[0]?.path).toBe("POST /api/common/error-report/channel/github/open");
    expect(posted[0]?.body).not.toContain("http");
    expect(screen.queryByText("브라우저를 열지 못했습니다.")).not.toBeInTheDocument();
  });

  it("열지 못하면 알리고 직접 입력할 주소를 보인다", async () => {
    serveChannel(false);
    const user = userEvent.setup();
    await renderCard();

    await user.click(await screen.findByRole("button", { name: "게시판 열기" }));

    expect(await screen.findByText("브라우저를 열지 못했습니다.")).toBeInTheDocument();
    expect(screen.getByText(/직접 입력해 주세요: https:\/\/example.invalid\/new/)).toBeInTheDocument();
  });

  it("환자 정보 가리기 안내를 보인다", async () => {
    serveChannel(true);
    await renderCard();

    expect(await screen.findByText("환자 정보는 가려 주세요")).toBeInTheDocument();
  });
});

describe("오류 보고 카드", () => {
  it("서버가 준 목록을 그대로 보이고, 만든 파일 이름과 폴더 열기를 보인다", async () => {
    const calls = serve(() => json({ file_name: "error-report-20261119-120000.txt" }));
    const user = userEvent.setup();
    await renderCard();

    expect(await screen.findByText(/— 가, 나$/)).toBeInTheDocument();
    expect(screen.getByText(/— 다$/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "오류 보고 파일 만들기" }));
    expect(await screen.findByText("만들었습니다 — error-report-20261119-120000.txt")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "폴더 열기" }));
    expect(calls).toContain("POST /api/common/error-report/folder/open");
    expect(screen.queryByText("폴더를 열지 못했습니다.")).not.toBeInTheDocument();
  });

  it("만들지 못하면 서버 사유와 함께 실패를 보인다", async () => {
    serve(() => json({ message: "보고 폴더에 쓰지 못했습니다." }, 409));
    const user = userEvent.setup();
    await renderCard();

    await user.click(await screen.findByRole("button", { name: "오류 보고 파일 만들기" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("만들지 못했습니다.");
    expect(screen.getByRole("alert")).toHaveTextContent("보고 폴더에 쓰지 못했습니다.");
  });

  it("폴더를 못 열면 알린다", async () => {
    serve(
      () => json({ file_name: "error-report-20261119-120000.txt" }),
      () => json({ opened: false }),
    );
    const user = userEvent.setup();
    await renderCard();

    await user.click(await screen.findByRole("button", { name: "오류 보고 파일 만들기" }));
    await user.click(await screen.findByRole("button", { name: "폴더 열기" }));

    expect(await screen.findByText("폴더를 열지 못했습니다.")).toBeInTheDocument();
  });
});
