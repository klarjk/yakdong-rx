// 나머지 파일 단계 — 올리기·미리보기·가져오기·취소·이어가기. 서버는 파일별 결과를 기억하는 fetch 흉내로,
// 창 다리는 window.pywebview 흉내로 대신한다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});

type Source = { id: number; display: string };
type Result = {
  id: number;
  display: string;
  status: "ok" | "imported" | "skipped";
  reason: string | null;
  message: string | null;
  new_patient: boolean;
  notes: string[];
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeSources(n: number): Source[] {
  return Array.from({ length: n }, (_, i) => ({ id: i + 1, display: `file-${i + 1}.xlsx` }));
}

function resultFor(source: Source, status: "ok" | "imported"): Result {
  return { ...source, status, reason: null, message: null, new_patient: false, notes: [] };
}

function skipped(source: Source, reason: string, message: string | null): Result {
  return { ...source, status: "skipped", reason, message, new_patient: false, notes: [] };
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
const setDirty = vi.fn();

/** 서버 쪽 상태·응답. 시험마다 beforeEach가 되돌린다. */
let serverSources: Source[];
/** 서버가 기억하는 파일별 마지막 결과 — check·commit 응답이 성공하면 적힌다. */
let serverResults: Map<number, Result>;
let roundSize: number;
/** 누적 건너뜀 응답에 싣는 이름 수(서버의 LISTED_SKIPPED). */
let listedSkipped: number;
let onCheck: (ids: number[], restart: boolean) => Promise<Response>;
let uploadFails = false;
let onBegin: () => Promise<Response>;
let onCommit: (batch: string, ids: number[]) => Promise<Response>;

function counts() {
  const out = { total: serverSources.length, unchecked: 0, ok: 0, skipped: 0, imported: 0 };
  for (const s of serverSources) {
    const r = serverResults.get(s.id);
    out[r ? r.status : "unchecked"] += 1;
  }
  return out;
}

async function remember(response: Response): Promise<Response> {
  if (response.ok) {
    const body = (await response.clone().json()) as { results?: Result[] };
    for (const r of body.results ?? []) serverResults.set(r.id, r);
  }
  return response;
}

beforeEach(() => {
  serverSources = makeSources(3);
  serverResults = new Map();
  roundSize = 1000;
  listedSkipped = 1000;
  uploadFails = false;
  const byIds = (ids: number[]) => serverSources.filter((s) => ids.includes(s.id));
  onCheck = async (ids) => json({ results: byIds(ids).map((s) => resultFor(s, "ok")) });
  onBegin = async () => json({ batch: "batch-1" });
  onCommit = async (_batch, ids) => json({ results: byIds(ids).map((s) => resultFor(s, "imported")) });

  fetchMock.mockReset();
  setDirty.mockReset();
  seenBodies.clear();
  fetchMock.mockImplementation(async (request: Request) => {
    const url = new URL(request.url);
    const { pathname } = url;
    if (pathname === "/api/import/session") {
      const c = counts();
      return json({
        // 서버는 갈래별 개수를 언제나 채워 보낸다 — 이 흉내의 파일은 모두 환자 갈래다.
        counts: { ...c, by_kind: { patient: c, formula: { total: 0, unchecked: 0, ok: 0, skipped: 0, imported: 0 } }, overwrite_selected: 0 },
        first_sources: serverSources.slice(0, 200),
        round_size: roundSize,
        template: null,
        template_broken: false,
        sample: null,
      });
    }
    if (pathname === "/api/import/next") {
      const stage = url.searchParams.get("stage");
      const waiting = serverSources.filter((s) => {
        const r = serverResults.get(s.id);
        return stage === "check" ? r === undefined : r?.status === "ok";
      });
      return json(waiting.slice(0, roundSize));
    }
    if (pathname === "/api/import/skipped") {
      const all = serverSources
        .map((s) => serverResults.get(s.id))
        .filter((r): r is Result => r?.status === "skipped");
      const by_reason: Record<string, number> = {};
      for (const r of all) by_reason[r.reason!] = (by_reason[r.reason!] ?? 0) + 1;
      return json({ results: all.slice(0, listedSkipped), by_reason, by_kind_reason: { patient: by_reason, formula: {} } });
    }
    if (pathname === "/api/import/sources/upload") {
      return uploadFails ? json({ message: "올리지 못했습니다." }, 500) : json({});
    }
    if (pathname === "/api/import/check") {
      const body = (await request.json()) as { ids: number[]; restart: boolean };
      seenBodies.set(pathname, [...(seenBodies.get(pathname) ?? []), body]);
      return remember(await onCheck(body.ids, body.restart));
    }
    if (pathname === "/api/import/begin") return onBegin();
    if (pathname === "/api/import/commit") {
      const body = (await request.json()) as { batch: string; ids: number[] };
      seenBodies.set(pathname, [...(seenBodies.get(pathname) ?? []), body]);
      return remember(await onCommit(body.batch, body.ids));
    }
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  delete window.pywebview;
});

/** 다리가 있는 창이면 choose_import까지 갖춘 흉내를 단다(화면이 다리 경로로 간다). */
function installBridge() {
  window.pywebview = {
    api: {
      get_token: vi.fn().mockResolvedValue("t"),
      set_dirty: setDirty,
      choose_import: vi.fn().mockResolvedValue({ added: 0, error: "" }),
    },
  };
}

/** 다리 없는 개발 실행에서도 창 닫기 확인이 보이도록 set_dirty만 있는 다리를 단다. */
function installDirtyOnlyBridge() {
  window.pywebview = { api: { get_token: vi.fn().mockResolvedValue("t"), set_dirty: setDirty } };
}

async function renderStep(enabled = true) {
  // openapi-fetch는 클라이언트를 만들 때의 fetch를 붙든다 — 흉내 낸 fetch를 건 뒤에 모듈을 새로 읽는다.
  vi.resetModules();
  const { SourcesStep } = await import("./SourcesStep");
  const { SessionProvider } = await import("@/app/session");
  // 앱 안 이동 확인(useBlocker)이 데이터 라우터를 요구한다 — 모듈을 새로 읽었으므로 라우터도 같은 판을 쓴다.
  const { createMemoryRouter, Link, RouterProvider } = await import("react-router");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = createMemoryRouter(
    [
      {
        path: "/settings/import",
        element: (
          <>
            <Link to="/prescription">처방전으로</Link>
            <SourcesStep enabled={enabled} />
          </>
        ),
      },
      { path: "/prescription", element: <p>처방전 화면</p> },
    ],
    { initialEntries: ["/settings/import"] },
  );
  render(
    <QueryClientProvider client={client}>
      <SessionProvider>
        <RouterProvider router={router} />
      </SessionProvider>
    </QueryClientProvider>,
  );
}

// 「넣은 파일 N개」 — 「넣은 파일 보기」 요약과 가르려고 글자 끝의 「개」까지 맞춘다.
const countText = () => screen.getByText(/^넣은 파일\s*개$/).textContent;

/** 다리 없는 실행: 파일 하나를 올리면 서버 목록을 다시 읽는다. */
async function loadByUpload(user: ReturnType<typeof userEvent.setup>, expected: number) {
  await user.upload(screen.getByLabelText("가져올 파일"), new File(["x"], "a.xlsx"));
  await waitFor(() => expect(countText()).toBe(`넣은 파일 ${expected}개`));
}

/** 다리 있는 실행: 파이썬 드롭 처리기가 내는 사건으로 목록을 다시 읽는다. */
async function loadByEvent(expected: number) {
  await act(async () => {
    window.dispatchEvent(new Event("yakdong:import-sources"));
  });
  await waitFor(() => expect(countText()).toBe(`넣은 파일 ${expected}개`));
}

function callsTo(path: string): Request[] {
  return fetchMock.mock.calls.map(([r]) => r).filter((r) => new URL(r.url).pathname === path);
}

/** 흉내 서버가 읽어 둔 요청 본문(Request 본문은 한 번만 읽힌다). */
const seenBodies = new Map<string, unknown[]>();

async function bodiesTo<T>(path: string): Promise<T[]> {
  return (seenBodies.get(path) ?? []) as T[];
}

const checkedIds = async () => (await bodiesTo<{ ids: number[] }>("/api/import/check")).flatMap((b) => b.ids);
const committedIds = async () => (await bodiesTo<{ ids: number[] }>("/api/import/commit")).flatMap((b) => b.ids);
const range = (from: number, to: number) => Array.from({ length: to - from + 1 }, (_, i) => from + i);

/** 미리보기를 눌러 그 차례가 끝날 때까지 기다린다. */
async function previewOnce(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("button", { name: "미리보기" }));
  await screen.findByText(/^미리보기를 (마쳤|멈췄)습니다\.$/);
}

describe("미리보기", () => {
  it("아직 확인하지 않은 파일을 5개씩 나눠 보내고 restart는 켜지 않는다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(12);
    await renderStep();
    await loadByUpload(user, 12);

    await user.click(screen.getByRole("button", { name: "미리보기" }));

    expect(await screen.findByText("미리보기를 마쳤습니다.")).toBeInTheDocument();
    const bodies = await bodiesTo<{ ids: number[]; restart: boolean }>("/api/import/check");
    expect(bodies.map((b) => b.ids.length)).toEqual([5, 5, 2]);
    expect(bodies.map((b) => b.restart)).toEqual([false, false, false]);
    // 번호는 빠짐·겹침 없이 순서대로 간다.
    expect(bodies.flatMap((b) => b.ids)).toEqual(serverSources.map((s) => s.id));
    expect(screen.getByText(/가져올 수 있음/).textContent).toBe("가져올 수 있음 12");
    expect(await screen.findByRole("button", { name: "가져오기 (12개)" })).toBeEnabled();
    // 끝까지 돌면 진행 막대가 가득 차고 걸린 시간을 보인다.
    const bar = screen.getByRole("progressbar", { name: "미리보기 진행" });
    expect(bar).toHaveAttribute("aria-valuenow", "12");
    expect(bar).toHaveAttribute("aria-valuemax", "12");
    expect(screen.getByText(/^100% · 12 \/ 12개 · 걸린 시간/)).toBeInTheDocument();
    // 다 확인했으면 미리보기 단추를 끈다.
    expect(screen.getByRole("button", { name: "미리보기" })).toBeDisabled();
  });

  it("한 번 누르면 한 차례만 확인하고, 다시 누르면 남은 파일부터 이어서 확인한다", async () => {
    const user = userEvent.setup();
    roundSize = 5;
    serverSources = makeSources(12);
    await renderStep();
    await loadByUpload(user, 12);

    await previewOnce(user);
    expect(await checkedIds()).toEqual(range(1, 5));
    expect(await screen.findByRole("button", { name: "가져오기 (5개)" })).toBeEnabled();
    expect(within(screen.getByRole("region", { name: "전체 진행" })).getByText(/아직 확인 안 함 7/)).toBeInTheDocument();

    await previewOnce(user);
    await previewOnce(user);

    expect(await checkedIds()).toEqual(range(1, 12));
    expect(await screen.findByRole("button", { name: "가져오기 (12개)" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "미리보기" })).toBeDisabled();
  });

  it("건너뛴 파일은 전체 진행에서 사유별로 묶어 세고 파일 이름과 서버 문장을 보인다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(4);
    onCheck = async () =>
      json({
        results: [
          resultFor(serverSources[0]!, "ok"),
          skipped(serverSources[1]!, "missing_required", "날짜 칸이 비어 있습니다."),
          skipped(serverSources[2]!, "missing_required", "처방명 칸이 비어 있습니다."),
          skipped(serverSources[3]!, "duplicate", "이미 가져온 처방입니다."),
        ],
      });
    await renderStep();
    await loadByUpload(user, 4);

    await previewOnce(user);

    const run = screen.getByLabelText("미리보기 결과");
    expect(within(run).getByText(/^건너뜀/).textContent).toBe("건너뜀 3");
    expect(within(run).getByText(/가져올 수 있음/).textContent).toBe("가져올 수 있음 1");
    const overview = screen.getByRole("region", { name: "전체 진행" });
    await waitFor(() => expect(within(overview).getByText(/필수 항목 없음/).textContent).toBe("필수 항목 없음 2"));
    expect(within(overview).getByText(/^중복/).textContent).toBe("중복 1");
    expect(within(overview).getByText(/file-2\.xlsx/)).toBeInTheDocument();
    expect(screen.getByText("날짜 칸이 비어 있습니다.")).toBeInTheDocument();
    expect(screen.getByText("처방명 칸이 비어 있습니다.")).toBeInTheDocument();
    expect(screen.getByText("이미 가져온 처방입니다.")).toBeInTheDocument();
    // 가져올 수 있는 파일은 1개뿐이다.
    expect(screen.getByRole("button", { name: "가져오기 (1개)" })).toBeEnabled();
  });

  it("건너뛴 파일 이름이 서버가 준 앞부분뿐이면 사유별 전체 개수와 나머지 개수를 보인다", async () => {
    const user = userEvent.setup();
    listedSkipped = 1;
    serverSources = makeSources(3);
    onCheck = async (ids) =>
      json({ results: ids.map((id) => skipped(serverSources[id - 1]!, "unreadable", null)) });
    await renderStep();
    await loadByUpload(user, 3);

    await previewOnce(user);

    const overview = screen.getByRole("region", { name: "전체 진행" });
    await waitFor(() => expect(within(overview).getByText(/^열 수 없음/, { selector: "summary" }).textContent).toBe("열 수 없음 3"));
    expect(within(overview).getByText(/file-1\.xlsx/)).toBeInTheDocument();
    expect(within(overview).queryByText(/file-2\.xlsx/)).not.toBeInTheDocument();
    expect(within(overview).getByText("외 2개")).toBeInTheDocument();
  });

  it("가져올 수 있는 파일이 하나도 없으면 가져오기 단추가 막힌다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(1);
    onCheck = async () => json({ results: [skipped(serverSources[0]!, "not_xlsx", "엑셀 파일이 아닙니다.")] });
    await renderStep();
    await loadByUpload(user, 1);

    await previewOnce(user);

    expect(screen.getByRole("button", { name: /^가져오기/ })).toBeDisabled();
  });

  it("묶음 하나가 실패하면 거기서 멈추고 사유를 보이며 확인한 파일만 가져오기를 연다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(12);
    let call = 0;
    onCheck = async (ids) => {
      call += 1;
      if (call === 2) return json({ message: "미리보기 중 오류가 났습니다." }, 500);
      return json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "ok")) });
    };
    await renderStep();
    await loadByUpload(user, 12);

    await user.click(screen.getByRole("button", { name: "미리보기" }));

    expect(await screen.findByText("미리보기 중 오류가 났습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/check")).toHaveLength(2);
    expect(screen.getByText("미리보기를 멈췄습니다.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "가져오기 (5개)" })).toBeEnabled();
  });
});

describe("duration", () => {
  it("밀리초를 초·분·시간 단위 문장으로 바꾼다(경계 포함)", async () => {
    const { duration } = await import("./SourcesStep");

    expect(duration(0)).toBe("0초");
    expect(duration(59_499)).toBe("59초");
    expect(duration(60_000)).toBe("1분 0초");
    expect(duration(3_599_000)).toBe("59분 59초");
    expect(duration(3_600_000)).toBe("1시간 0분");
    expect(duration(-5_000)).toBe("0초");
  });
});

describe("미리보기 진행 표시", () => {
  it("첫 응답 전엔 남은 시간을 계산 중이라 하고, 첫 묶음 뒤엔 막대·백분율·남은 시간을 보인다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(12);
    const gates: Array<() => void> = [];
    let call = 0;
    onCheck = (ids) => {
      call += 1;
      const response = () => json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "ok")) });
      if (call > 2) return Promise.resolve(response());
      return new Promise<Response>((resolve) => gates.push(() => resolve(response())));
    };
    await renderStep();
    await loadByUpload(user, 12);

    await user.click(screen.getByRole("button", { name: "미리보기" }));

    // 첫 묶음 응답 전
    expect(await screen.findByText(/남은 시간 계산 중/)).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "미리보기 진행" })).toHaveAttribute("aria-valuenow", "0");

    // 첫 묶음만 풀고 둘째 묶음은 잡아 둔다
    await waitFor(() => expect(gates).toHaveLength(1));
    await act(async () => gates[0]!());
    await waitFor(() => expect(gates).toHaveLength(2));
    const bar = screen.getByRole("progressbar", { name: "미리보기 진행" });
    expect(bar).toHaveAttribute("aria-valuenow", "5");
    expect(bar).toHaveAttribute("aria-valuemax", "12");
    expect(screen.getByText(/41% · 5 \/ 12개/)).toBeInTheDocument();
    expect(screen.getByText(/남은 시간 약/)).toBeInTheDocument();
    expect(screen.queryByText(/남은 시간 계산 중/)).not.toBeInTheDocument();

    // 마무리해 다음 시험에 새지 않게 한다
    await act(async () => gates[1]!());
    expect(await screen.findByText("미리보기를 마쳤습니다.")).toBeInTheDocument();
  });
});

describe("가져오기", () => {
  async function previewed(user: ReturnType<typeof userEvent.setup>, n: number) {
    serverSources = makeSources(n);
    await renderStep();
    await loadByUpload(user, n);
    await user.click(screen.getByRole("button", { name: "미리보기" }));
    return screen.findByRole("button", { name: `가져오기 (${n}개)` });
  }

  it("begin으로 묶음 번호를 받은 뒤 5개씩 commit을 보낸다", async () => {
    const user = userEvent.setup();
    const commit = await previewed(user, 12);

    await user.click(commit);

    expect(await screen.findByText("가져오기를 마쳤습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/begin")).toHaveLength(1);
    const bodies = await bodiesTo<{ batch: string; ids: number[] }>("/api/import/commit");
    expect(bodies.map((b) => b.batch)).toEqual(["batch-1", "batch-1", "batch-1"]);
    expect(bodies.map((b) => b.ids.length)).toEqual([5, 5, 2]);
    expect(bodies.flatMap((b) => b.ids)).toEqual(serverSources.map((s) => s.id));
    expect(screen.getByLabelText("가져오기 결과")).toHaveTextContent("가져옴 12");
    // begin이 commit보다 먼저다.
    const order = fetchMock.mock.calls
      .map(([r]) => new URL(r.url).pathname)
      .filter((p) => p === "/api/import/begin" || p === "/api/import/commit");
    expect(order[0]).toBe("/api/import/begin");
  });

  it("확인해서 가져올 수 있는 파일만 보내고, 여러 차례에 걸친 것도 한 번에 끝까지 가져온다", async () => {
    const user = userEvent.setup();
    roundSize = 5;
    serverSources = makeSources(12);
    onCheck = async (ids) =>
      json({
        results: ids.map((id) =>
          id === 3 ? skipped(serverSources[2]!, "duplicate", null) : resultFor(serverSources[id - 1]!, "ok"),
        ),
      });
    await renderStep();
    await loadByUpload(user, 12);
    await previewOnce(user);
    await previewOnce(user);
    await previewOnce(user);

    await user.click(await screen.findByRole("button", { name: "가져오기 (11개)" }));

    expect(await screen.findByText("가져오기를 마쳤습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/begin")).toHaveLength(1);
    expect(await committedIds()).toEqual(range(1, 12).filter((id) => id !== 3));
    expect(screen.getByRole("progressbar", { name: "가져오기 진행" })).toHaveAttribute("aria-valuenow", "11");
  });

  it("begin이 503이면 commit을 부르지 않고 서버 문장을 보인다", async () => {
    const user = userEvent.setup();
    const commit = await previewed(user, 3);
    onBegin = async () => json({ message: "백업을 만들지 못해 시작하지 않았습니다." }, 503);

    await user.click(commit);

    expect(await screen.findByText("백업을 만들지 못해 시작하지 않았습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/begin")).toHaveLength(1);
    expect(callsTo("/api/import/commit")).toHaveLength(0);
    expect(screen.queryByLabelText("가져오기 결과")).not.toBeInTheDocument();
  });

  it("취소하면 다음 묶음을 보내지 않고, 다시 누르면 남은 파일부터 이어서 가져온다", async () => {
    const user = userEvent.setup();
    const commit = await previewed(user, 12);
    let release: () => void = () => undefined;
    onCommit = (_batch, ids) =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "imported")) }));
      });

    await user.click(commit);
    await user.click(await screen.findByRole("button", { name: "취소" }));
    await waitFor(() => expect(callsTo("/api/import/commit")).toHaveLength(1));
    await act(async () => release());

    expect(await screen.findByText("가져오기를 멈췄습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/commit")).toHaveLength(1);
    expect(screen.getByLabelText("가져오기 결과")).toHaveTextContent("가져옴 5");
    expect(screen.getByText(/취소로/).textContent).toMatch(/^취소로 7개를 가져오지 않았습니다\./);
    expect(screen.queryByRole("button", { name: "취소" })).not.toBeInTheDocument();

    onCommit = async (_batch, ids) =>
      json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "imported")) });
    await user.click(await screen.findByRole("button", { name: "가져오기 (7개)" }));

    expect(await screen.findByText("가져오기를 마쳤습니다.")).toBeInTheDocument();
    expect(await committedIds()).toEqual(range(1, 12));
  });

  it("묶음이 실패하면 거기서 멈추고 그 묶음부터를 저장 실패로 올린다", async () => {
    const user = userEvent.setup();
    const commit = await previewed(user, 12);
    let call = 0;
    onCommit = async (_batch, ids) => {
      call += 1;
      if (call === 2) return json({ message: "저장 중 오류가 났습니다." }, 500);
      return json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "imported")) });
    };

    await user.click(commit);

    expect(await screen.findByText("저장 중 오류가 났습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/commit")).toHaveLength(2);
    expect(screen.getByText(/^저장하지 못했거나 확인하지 못함/).textContent).toBe("저장하지 못했거나 확인하지 못함 7");
  });

  it("가져오기가 끝나면 미리보기를 비우고 가져오기 단추를 다시 끈다", async () => {
    const user = userEvent.setup();
    const commit = await previewed(user, 3);
    expect(screen.getByLabelText("미리보기 결과")).toBeInTheDocument();

    await user.click(commit);

    await screen.findByText("가져오기를 마쳤습니다.");
    expect(screen.queryByLabelText("미리보기 결과")).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("button", { name: /^가져오기/ })).toBeDisabled());
    expect(within(screen.getByRole("region", { name: "전체 진행" })).getByText(/가져옴 3/)).toBeInTheDocument();
  });
});

describe("미리보기가 끝까지 돌지 않았을 때", () => {
  it("취소하면 확인한 파일만 가져오고, 다시 미리보기하면 남은 파일부터 확인한다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(12);
    let release: () => void = () => undefined;
    onCheck = (ids) =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "ok")) }));
      });
    await renderStep();
    await loadByUpload(user, 12);

    await user.click(screen.getByRole("button", { name: "미리보기" }));
    await user.click(await screen.findByRole("button", { name: "취소" }));
    await waitFor(() => expect(callsTo("/api/import/check")).toHaveLength(1));
    await act(async () => release());

    expect(await screen.findByText("미리보기를 멈췄습니다.")).toBeInTheDocument();
    expect(callsTo("/api/import/check")).toHaveLength(1);
    expect(screen.getByText(/취소로/).textContent).toMatch(/^취소로 7개를 확인하지 않았습니다\./);
    expect(screen.getByText(/가져올 수 있음/).textContent).toBe("가져올 수 있음 5");

    await user.click(await screen.findByRole("button", { name: "가져오기 (5개)" }));
    expect(await screen.findByText("가져오기를 마쳤습니다.")).toBeInTheDocument();
    // 확인하지 않은 6~12번은 보내지 않는다.
    expect(await committedIds()).toEqual(range(1, 5));
    expect(screen.getByLabelText("가져오기 결과")).toHaveTextContent("가져옴 5");

    onCheck = async (ids) => json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "ok")) });
    await previewOnce(user);
    expect(await checkedIds()).toEqual(range(1, 12));
  });
});

describe("파일 넣기 실패", () => {
  it("올리기가 실패하면 문장을 보이고 앞의 미리보기 화면을 비운다(서버가 기억한 확인 결과는 남는다)", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(2);
    await renderStep();
    await loadByUpload(user, 2);
    await previewOnce(user);
    uploadFails = true;

    await user.upload(screen.getByLabelText("가져올 파일"), new File(["x"], "b.xlsx"));

    expect(await screen.findByText("올리지 못했습니다.")).toBeInTheDocument();
    expect(screen.queryByLabelText("미리보기 결과")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "가져오기 (2개)" })).toBeEnabled();
  });
});

describe("도는 중에 놓은 파일", () => {
  it("목록을 그 자리에서 다시 읽지 않고 끝난 뒤 다시 읽어 이어서 확인하라고 안내한다", async () => {
    const user = userEvent.setup();
    installBridge();
    serverSources = makeSources(2);
    let release: () => void = () => undefined;
    onCheck = (ids) =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "ok")) }));
      });
    await renderStep();
    await loadByEvent(2);
    const readsBefore = callsTo("/api/import/session").length;
    await user.click(screen.getByRole("button", { name: "미리보기" }));
    await waitFor(() => expect(callsTo("/api/import/check")).toHaveLength(1));

    // 미리보기가 도는 중에 파이썬 처리기가 파일을 더 넣고 사건을 낸다.
    serverSources = makeSources(3);
    await act(async () => {
      window.dispatchEvent(new Event("yakdong:import-sources"));
    });

    // 도는 동안은 목록을 다시 읽지도, 지우지도 않는다.
    expect(callsTo("/api/import/session")).toHaveLength(readsBefore);
    expect(countText()).toBe("넣은 파일 2개");
    expect(screen.getByLabelText("미리보기 결과")).toBeInTheDocument();

    await act(async () => release());

    expect(await screen.findByText(/진행 중에 놓은 파일이 목록에 더해졌습니다/)).toBeInTheDocument();
    expect(callsTo("/api/import/session")).toHaveLength(readsBefore + 1);
    await waitFor(() => expect(countText()).toBe("넣은 파일 3개"));
    // 새 파일은 아직 확인하지 않았다 — 미리보기로 이어서 확인할 수 있다.
    expect(screen.getByRole("button", { name: "미리보기" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "가져오기 (2개)" })).toBeEnabled();
  });
});

describe("창 닫기 확인(set_dirty)", () => {
  it("가져오는 동안 true를 알리고 끝나면 false로 거둔다", async () => {
    const user = userEvent.setup();
    installBridge();
    serverSources = makeSources(2);
    await renderStep();
    await loadByEvent(2);
    await user.click(screen.getByRole("button", { name: "미리보기" }));
    const commit = await screen.findByRole("button", { name: "가져오기 (2개)" });
    expect(setDirty).not.toHaveBeenCalledWith(true);
    let release: () => void = () => undefined;
    onCommit = (_batch, ids) =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "imported")) }));
      });

    await user.click(commit);

    await waitFor(() => expect(setDirty).toHaveBeenLastCalledWith(true));
    await waitFor(() => expect(callsTo("/api/import/commit")).toHaveLength(1));
    await act(async () => release());
    expect(await screen.findByText("가져오기를 마쳤습니다.")).toBeInTheDocument();
    await waitFor(() => expect(setDirty).toHaveBeenLastCalledWith(false));
  });

  it("begin이 거절돼도 true로 남지 않는다", async () => {
    const user = userEvent.setup();
    installBridge();
    serverSources = makeSources(2);
    await renderStep();
    await loadByEvent(2);
    await user.click(screen.getByRole("button", { name: "미리보기" }));
    const commit = await screen.findByRole("button", { name: "가져오기 (2개)" });
    onBegin = async () => json({ message: "시작하지 않았습니다." }, 503);

    await user.click(commit);

    await screen.findByText("시작하지 않았습니다.");
    await waitFor(() => expect(setDirty).toHaveBeenLastCalledWith(false));
  });
});

describe("앱 안 이동 확인", () => {
  /** 가져오기를 시작해 첫 commit 응답을 붙잡아 둔다. 놓아주는 함수를 돌려준다. */
  async function holdCommit(user: ReturnType<typeof userEvent.setup>) {
    serverSources = makeSources(10);
    await renderStep();
    await loadByUpload(user, 10);
    await previewOnce(user);
    let release: () => void = () => undefined;
    onCommit = (_batch, ids) =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "imported")) }));
      });
    await user.click(await screen.findByRole("button", { name: "가져오기 (10개)" }));
    await waitFor(() => expect(callsTo("/api/import/commit")).toHaveLength(1));
    return () => release();
  }

  it("가져오는 동안 다른 화면으로 가려 하면 묻고, 머무르면 이동하지 않고 끝까지 가져온다", async () => {
    const user = userEvent.setup();
    const release = await holdCommit(user);

    await user.click(screen.getByRole("link", { name: "처방전으로" }));

    const dialog = await screen.findByRole("dialog", { name: "가져오기가 진행 중입니다" });
    await user.click(within(dialog).getByRole("button", { name: "머무르기" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.queryByText("처방전 화면")).not.toBeInTheDocument();
    await act(async () => release());
    await waitFor(() => expect(callsTo("/api/import/commit")).toHaveLength(2));
    await act(async () => release());
    expect(await screen.findByText("가져오기를 마쳤습니다.")).toBeInTheDocument();
    expect(await committedIds()).toEqual(range(1, 10));
  });

  it("멈추고 이동을 고르면 그 화면으로 가고 남은 묶음을 보내지 않는다", async () => {
    const user = userEvent.setup();
    const release = await holdCommit(user);

    await user.click(screen.getByRole("link", { name: "처방전으로" }));
    const dialog = await screen.findByRole("dialog", { name: "가져오기가 진행 중입니다" });
    await user.click(within(dialog).getByRole("button", { name: "멈추고 이동" }));

    expect(await screen.findByText("처방전 화면")).toBeInTheDocument();
    await act(async () => release());
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(callsTo("/api/import/commit")).toHaveLength(1);
  });

  it("가져오기를 눌러 시작(begin)을 기다리는 동안에도 묻고, 멈추고 이동하면 commit을 보내지 않는다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(2);
    await renderStep();
    await loadByUpload(user, 2);
    await previewOnce(user);
    let releaseBegin: () => void = () => undefined;
    const original = onBegin;
    onBegin = () =>
      new Promise<Response>((resolve) => {
        releaseBegin = () => void original().then(resolve);
      });
    await user.click(screen.getByRole("button", { name: "가져오기 (2개)" }));
    await waitFor(() => expect(callsTo("/api/import/begin")).toHaveLength(1));

    await user.click(screen.getByRole("link", { name: "처방전으로" }));
    const dialog = await screen.findByRole("dialog", { name: "가져오기가 진행 중입니다" });
    await user.click(within(dialog).getByRole("button", { name: "멈추고 이동" }));

    expect(await screen.findByText("처방전 화면")).toBeInTheDocument();
    await act(async () => releaseBegin());
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(callsTo("/api/import/commit")).toHaveLength(0);
  });

  it("미리보기가 도는 동안 이동하려 하면 미리보기 문구로 묻는다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(2);
    await renderStep();
    await loadByUpload(user, 2);
    let release: () => void = () => undefined;
    onCheck = (ids) =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ results: ids.map((id) => resultFor(serverSources[id - 1]!, "ok")) }));
      });
    await user.click(screen.getByRole("button", { name: "미리보기" }));
    await waitFor(() => expect(callsTo("/api/import/check")).toHaveLength(1));

    await user.click(screen.getByRole("link", { name: "처방전으로" }));

    const dialog = await screen.findByRole("dialog", { name: "미리보기가 진행 중입니다" });
    expect(dialog).toHaveTextContent("확인하지 않고 멈추며");
    await user.click(within(dialog).getByRole("button", { name: "머무르기" }));
    await act(async () => release());
    expect(await screen.findByText("미리보기를 마쳤습니다.")).toBeInTheDocument();
  });

  it("도는 일이 없으면 묻지 않고 바로 이동한다", async () => {
    const user = userEvent.setup();
    serverSources = makeSources(2);
    await renderStep();
    await loadByUpload(user, 2);
    await previewOnce(user);

    await user.click(screen.getByRole("link", { name: "처방전으로" }));

    expect(await screen.findByText("처방전 화면")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("다리가 있는 창", () => {
  it("화면에 끌어다 놓은 파일은 올리지 않는다(파이썬 처리기가 받는다)", async () => {
    installBridge();
    await renderStep();

    fireEvent.drop(screen.getByText(/폴더나 파일을 이 창에 끌어다 놓아도 됩니다/), {
      dataTransfer: { files: [new File(["x"], "a.xlsx")] },
    });

    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(callsTo("/api/import/sources/upload")).toHaveLength(0);
    expect(screen.queryByLabelText("가져올 파일")).not.toBeInTheDocument();
  });

  it("고정 사건을 받으면 서버의 가져오기 목록을 다시 읽고, 늘지 않았으면 안내한다", async () => {
    installBridge();
    serverSources = makeSources(2);
    await renderStep();
    expect(callsTo("/api/import/session")).toHaveLength(0);

    await loadByEvent(2);
    expect(callsTo("/api/import/session")).toHaveLength(1);
    expect(screen.queryByText(/새로 들어온 파일이 없습니다/)).not.toBeInTheDocument();

    // 같은 목록이 다시 오면 새 파일이 없다고 알린다.
    await act(async () => {
      window.dispatchEvent(new Event("yakdong:import-sources"));
    });
    expect(await screen.findByText(/새로 들어온 파일이 없습니다/)).toBeInTheDocument();
    expect(callsTo("/api/import/session")).toHaveLength(2);
  });
});

describe("넣은 파일 보기", () => {
  it("서버가 준 앞부분만 이름을 보이고 나머지는 개수로 알린다", async () => {
    installBridge();
    serverSources = makeSources(205);
    await renderStep();

    await loadByEvent(205);

    expect(screen.getByText("file-200.xlsx")).toBeInTheDocument();
    expect(screen.queryByText("file-201.xlsx")).not.toBeInTheDocument();
    expect(screen.getByText("외 5개")).toBeInTheDocument();
  });
});

describe("다리가 없는 개발 실행", () => {
  it("화면에 끌어다 놓은 파일은 올리고 서버 목록을 다시 읽는다", async () => {
    serverSources = makeSources(1);
    await renderStep();

    fireEvent.drop(screen.getByText(/파일을 이 창에 끌어다 놓아도 됩니다/), {
      dataTransfer: { files: [new File(["x"], "a.xlsx")] },
    });

    await waitFor(() => expect(callsTo("/api/import/sources/upload")).toHaveLength(1));
    await waitFor(() => expect(countText()).toBe("넣은 파일 1개"));
  });

  it("샘플 템플릿이 없으면(enabled=false) 끌어다 놓아도 올리지 않는다", async () => {
    installDirtyOnlyBridge();
    await renderStep(false);

    fireEvent.drop(screen.getByText(/파일을 이 창에 끌어다 놓아도 됩니다/), {
      dataTransfer: { files: [new File(["x"], "a.xlsx")] },
    });

    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(callsTo("/api/import/sources/upload")).toHaveLength(0);
    expect(screen.getByText("샘플 템플릿을 저장하면 파일을 넣을 수 있습니다.")).toBeInTheDocument();
  });
});


// ── 서식 갈래(ADR-007) ──
type FormulaRow = { id: number; name: string; display: string; overwrite: boolean; patientInfo?: boolean };
type KindTotals = { total: number; unchecked: number; ok: number; skipped: number; imported: number };

const totals = (p: Partial<KindTotals> = {}): KindTotals => ({ total: 0, unchecked: 0, ok: 0, skipped: 0, imported: 0, ...p });

/** 서버 응답 모양(FileResultOut)을 채운 서식 결과. */
function formulaResult(row: FormulaRow, extra: Record<string, unknown> = {}) {
  return {
    id: row.id,
    display: row.display,
    status: "skipped",
    reason: "name_taken",
    message: null,
    new_patient: false,
    notes: [],
    kind: "formula",
    formula_name: row.name,
    overwrite: row.overwrite,
    patient_info: row.patientInfo ?? false,
    ...extra,
  };
}

type FormulaServer = {
  patient: KindTotals;
  formula: KindTotals;
  /** 「같은 이름 있음」 행. 덮어쓰기 응답이 이 값을 바꾼다. */
  rows: FormulaRow[];
  holdNote: string | null;
  skippedExtra: Array<Record<string, unknown>>;
  byKindReason: Record<string, Record<string, number>>;
  flags: { results: Array<Record<string, unknown>>; truncated: boolean } | "fail";
  /** 덮어쓰기 요청 처리. 기본은 바로 적용한다. */
  onOverwrite: (body: { ids: number[]; on: boolean; all: boolean }) => Promise<Response>;
};

let fs: FormulaServer;

function applyOverwrite(body: { ids: number[]; on: boolean; all: boolean }): Response {
  for (const row of fs.rows) if (body.all || body.ids.includes(row.id)) row.overwrite = body.on;
  return json({ results: [], changed: fs.rows.length });
}

/** 기본 흉내 서버 위에 서식 갈래 응답을 얹는다(파일 올리기 응답은 기본 흉내가 맡는다). */
function useFormulaServer(init: Partial<FormulaServer>) {
  fs = {
    patient: totals(),
    formula: totals(),
    rows: [],
    holdNote: null,
    skippedExtra: [],
    byKindReason: {},
    flags: { results: [], truncated: false },
    onOverwrite: async (body) => applyOverwrite(body),
    ...init,
  };
  const base = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/import/session") {
      const sum = (key: keyof KindTotals) => fs.patient[key] + fs.formula[key];
      return json({
        counts: {
          total: sum("total"),
          unchecked: sum("unchecked"),
          ok: sum("ok"),
          skipped: sum("skipped"),
          imported: sum("imported"),
          by_kind: { patient: fs.patient, formula: fs.formula },
          overwrite_selected: fs.rows.filter((r) => r.overwrite).length,
        },
        first_sources: [],
        round_size: 1000,
        template: null,
        template_broken: false,
        sample: null,
        formula_hold_note: fs.holdNote,
      });
    }
    if (pathname === "/api/import/skipped") {
      const rows = fs.rows.map((r) => formulaResult(r));
      const nameTaken = { name_taken: fs.rows.length };
      const reasons: Record<string, Record<string, number>> = {
        formula: fs.rows.length > 0 ? { ...nameTaken } : {},
        ...fs.byKindReason,
      };
      if (fs.rows.length > 0 && fs.byKindReason.formula) reasons.formula = { ...nameTaken, ...fs.byKindReason.formula };
      const flat: Record<string, number> = {};
      for (const group of Object.values(reasons)) for (const [k, v] of Object.entries(group)) flat[k] = (flat[k] ?? 0) + v;
      return json({ results: [...rows, ...fs.skippedExtra], by_reason: flat, by_kind_reason: reasons });
    }
    if (pathname === "/api/import/formula-flags") {
      return fs.flags === "fail" ? json({ message: "읽지 못했습니다." }, 500) : json(fs.flags);
    }
    if (pathname === "/api/import/overwrite") {
      const body = (await request.json()) as { ids: number[]; on: boolean; all: boolean };
      seenBodies.set(pathname, [...(seenBodies.get(pathname) ?? []), body]);
      return fs.onOverwrite(body);
    }
    return base(request);
  });
}

/** 서식 갈래 응답을 얹어 화면을 그리고 파일을 하나 올려 목록을 읽게 한다. */
async function renderFormulaStep(init: Partial<FormulaServer>) {
  const user = userEvent.setup();
  await renderStep();
  useFormulaServer(init);
  const total = fs.patient.total + fs.formula.total;
  await loadByUpload(user, total);
  return user;
}

const overview = () => screen.getByRole("region", { name: "전체 진행" });
const groupOf = (name: "환자 처방" | "서식") => within(overview()).getByRole("group", { name });
const rowBox = (name: string) => screen.getByRole("checkbox", { name: `${name} 덮어쓰기` });
const SAME_NAME_ROWS = (): FormulaRow[] => [
  { id: 11, name: "가짜탕", display: "가짜탕.xlsx", overwrite: false },
  { id: 12, name: "시험탕", display: "시험탕.xlsx", overwrite: false },
];

describe("서식 갈래 두 칸", () => {
  it("서식 파일이 하나도 없어도 환자 처방·서식 두 칸이 그려지고 서식 칸은 빈 상태 문구를 보인다", async () => {
    await renderFormulaStep({ patient: totals({ total: 2, ok: 2 }) });

    expect(groupOf("환자 처방")).toBeInTheDocument();
    const formula = groupOf("서식");
    expect(within(formula).getByText(/^넣은 서식 파일이 없습니다\./)).toBeInTheDocument();
    expect(within(formula).queryByText("가져옴")).not.toBeInTheDocument();
  });

  it("환자 처방 파일이 없어도 두 칸이 그려지고 환자 처방 칸은 빈 상태 문구를 보인다", async () => {
    await renderFormulaStep({ formula: totals({ total: 1, ok: 1 }) });

    expect(within(groupOf("환자 처방")).getByText("넣은 환자 처방 파일이 없습니다.")).toBeInTheDocument();
    expect(within(groupOf("서식")).queryByText(/넣은 서식 파일이 없습니다/)).not.toBeInTheDocument();
  });

  it("갈래별 건수 줄은 서버가 준 갈래별 값을 그대로 보이고 서로 섞지 않는다", async () => {
    await renderFormulaStep({
      patient: totals({ total: 20, imported: 7, skipped: 3, ok: 6, unchecked: 4 }),
      formula: totals({ total: 5, imported: 1, skipped: 2, ok: 1, unchecked: 1 }),
    });

    const line = (g: HTMLElement) => within(g).getByText("확인 안 함").closest("p")!.textContent;
    expect(line(groupOf("환자 처방"))).toMatch(/가져옴 7.*건너뜀 3.*가져오기 전 6.*확인 안 함 4/);
    expect(line(groupOf("서식"))).toMatch(/가져옴 1.*건너뜀 2.*가져오기 전 1.*확인 안 함 1/);
    expect(within(groupOf("서식")).getByText(/^5개 · 내 서식으로 들어갑니다/)).toBeInTheDocument();
  });

  it("건너뜀 사유는 갈래별 개수대로 자기 칸에만 나온다", async () => {
    await renderFormulaStep({
      patient: totals({ total: 2, skipped: 2 }),
      formula: totals({ total: 1, skipped: 1 }),
      byKindReason: { patient: { duplicate: 2 }, formula: { unreadable: 1 } },
      skippedExtra: [
        { id: 1, display: "file-1.xlsx", status: "skipped", reason: "duplicate", message: null, new_patient: false, notes: [], kind: "patient" },
        { id: 21, display: "가짜서식.xlsx", status: "skipped", reason: "unreadable", message: null, new_patient: false, notes: [], kind: "formula" },
      ],
    });

    const patient = groupOf("환자 처방");
    const formula = groupOf("서식");
    expect(within(patient).getByText(/^중복/, { selector: "summary" }).textContent).toBe("중복 2");
    expect(within(patient).queryByText(/^열 수 없음/)).not.toBeInTheDocument();
    expect(within(formula).getByText(/^열 수 없음/, { selector: "summary" }).textContent).toBe("열 수 없음 1");
    expect(within(formula).queryByText(/^중복/)).not.toBeInTheDocument();
    expect(within(formula).getByText(/가짜서식\.xlsx/)).toBeInTheDocument();
  });

  it("같은 이름 있음은 건너뜀 묶음이 아니라 체크 목록에 나온다", async () => {
    await renderFormulaStep({
      formula: totals({ total: 3, skipped: 3 }),
      rows: SAME_NAME_ROWS(),
      byKindReason: { formula: { unreadable: 1 } },
    });

    const formula = groupOf("서식");
    expect(within(formula).getByRole("list", { name: "같은 이름 있음" })).toBeInTheDocument();
    expect(within(formula).getByText("가짜탕")).toBeInTheDocument();
    expect(within(within(formula).getByRole("list", { name: "같은 이름 있음" })).getAllByText("건너뜀")).toHaveLength(2);
    // 건너뜀 묶음의 사유 요약에는 같은 이름 있음이 없다.
    expect(within(formula).queryByText(/^같은 이름 있음/, { selector: "summary" })).not.toBeInTheDocument();
    expect(within(formula).getByText(/^열 수 없음/, { selector: "summary" })).toBeInTheDocument();
  });
});

describe("서식 덮어쓰기 체크", () => {
  it("줄 체크를 누르면 해당 번호로 요청하고, 응답이 오기 전에는 체크되지 않는다", async () => {
    let release: () => void = () => undefined;
    const user = await renderFormulaStep({
      formula: totals({ total: 2, skipped: 2 }),
      rows: SAME_NAME_ROWS(),
      onOverwrite: (body) =>
        new Promise<Response>((resolve) => {
          release = () => resolve(applyOverwrite(body));
        }),
    });
    expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "false");

    await user.click(rowBox("가짜탕"));

    await waitFor(() => expect(seenBodies.get("/api/import/overwrite")).toHaveLength(1));
    expect(seenBodies.get("/api/import/overwrite")![0]).toEqual({ ids: [11], on: true, all: false });
    expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "false");
    expect(rowBox("가짜탕")).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByText(/덮어씁니다 — 되돌릴 수 없음/)).not.toBeInTheDocument();

    await act(async () => release());

    await waitFor(() => expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "true"));
  });

  it("응답 뒤에는 체크·덮어씀 표시·덮어쓰기 개수·고지 문단·단추 옆 경고가 서버 값대로 나온다", async () => {
    const user = await renderFormulaStep({
      formula: totals({ total: 2, skipped: 2 }),
      rows: SAME_NAME_ROWS(),
    });
    const formula = groupOf("서식");
    expect(within(formula).getByText("덮어쓰기 0 / 2")).toBeInTheDocument();
    expect(within(formula).getByText(/^체크하지 않은 서식은 건너뜁니다/)).toBeInTheDocument();

    await user.click(rowBox("가짜탕"));

    await waitFor(() => expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "true"));
    expect(rowBox("시험탕")).toHaveAttribute("aria-checked", "false");
    expect(within(formula).getByText("덮어씀")).toBeInTheDocument();
    expect(within(formula).getByText("덮어쓰기 1 / 2")).toBeInTheDocument();
    expect(within(formula).getByText(/체크한 1개는 지금 있는 내 서식을 지우고 파일 내용으로 바꿉니다/)).toBeInTheDocument();
    expect(screen.getByText("서식 1개는 덮어씁니다 — 되돌릴 수 없음")).toBeInTheDocument();
  });

  it("체크를 다시 누르면 on false로 요청하고 응답 뒤 체크가 풀리며 경고가 사라진다", async () => {
    const rows = SAME_NAME_ROWS();
    rows[0]!.overwrite = true;
    const user = await renderFormulaStep({ formula: totals({ total: 2, skipped: 2 }), rows });
    expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "true");

    await user.click(rowBox("가짜탕"));

    await waitFor(() => expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "false"));
    expect(seenBodies.get("/api/import/overwrite")![0]).toEqual({ ids: [11], on: false, all: false });
    expect(screen.queryByText(/덮어씁니다 — 되돌릴 수 없음/)).not.toBeInTheDocument();
  });

  it("요청이 실패하면 체크는 그대로이고 바꾸지 못했다는 알림을 보인다", async () => {
    const user = await renderFormulaStep({
      formula: totals({ total: 2, skipped: 2 }),
      rows: SAME_NAME_ROWS(),
      onOverwrite: async () => json({ message: "실패" }, 500),
    });

    await user.click(rowBox("가짜탕"));

    expect(await screen.findByText("덮어쓰기 선택을 바꾸지 못했습니다. 잠시 뒤 다시 해 주세요.")).toBeInTheDocument();
    expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "false");
    await waitFor(() => expect(rowBox("가짜탕")).not.toHaveAttribute("aria-disabled", "true"));
  });
});

describe("서식 전체 선택", () => {
  const allBox = () => screen.getByRole("checkbox", { name: "전체 선택" });

  it("모두 해제 상태에서 누르면 all true·on true로 요청하고, 모두 체크된 뒤 다시 누르면 on false로 요청한다", async () => {
    const user = await renderFormulaStep({ formula: totals({ total: 2, skipped: 2 }), rows: SAME_NAME_ROWS() });
    expect(allBox()).toHaveAttribute("aria-checked", "false");

    await user.click(allBox());

    await waitFor(() => expect(allBox()).toHaveAttribute("aria-checked", "true"));
    expect(seenBodies.get("/api/import/overwrite")![0]).toEqual({ ids: [], on: true, all: true });
    expect(rowBox("가짜탕")).toHaveAttribute("aria-checked", "true");
    expect(rowBox("시험탕")).toHaveAttribute("aria-checked", "true");

    await user.click(allBox());

    await waitFor(() => expect(allBox()).toHaveAttribute("aria-checked", "false"));
    expect(seenBodies.get("/api/import/overwrite")![1]).toEqual({ ids: [], on: false, all: true });
  });

  it("일부만 체크되어 있으면 전체 선택 상자는 혼합(mixed)으로 알린다", async () => {
    const rows = SAME_NAME_ROWS();
    rows[1]!.overwrite = true;
    await renderFormulaStep({ formula: totals({ total: 2, skipped: 2 }), rows });

    expect(allBox()).toHaveAttribute("aria-checked", "mixed");
    expect(screen.getByText("덮어쓰기 1 / 2")).toBeInTheDocument();
  });
});

describe("서식 보류", () => {
  const HOLD = "서식 저장은 확인을 마칠 때까지 미룹니다(가짜 문장).";
  const held = () => ({
    patient: totals({ total: 4, ok: 2, unchecked: 2 }),
    formula: totals({ total: 5, ok: 1, unchecked: 3, skipped: 1 }),
    holdNote: HOLD,
  });

  it("보류 문장이 있으면 그 제목의 알림과 남은 개수 안내 본문을 보인다", async () => {
    await renderFormulaStep(held());

    expect(screen.getByText(HOLD)).toBeInTheDocument();
    expect(
      screen.getByText(
        "아직 확인하지 않은 서식이 3개 있습니다. 「미리보기」를 먼저 눌러 주세요. 지금 「가져오기」를 누르면 환자 처방 2개만 들어가고, 확인을 마친 서식 1개는 들어가지 않고 기다립니다.",
      ),
    ).toBeInTheDocument();
  });

  it("보류 중에는 단추 글이 서식 남은 수·환자 처방 수로 바뀌고 덮어쓰기 경고는 숨는다", async () => {
    await renderFormulaStep({ ...held(), rows: [{ ...SAME_NAME_ROWS()[0]!, overwrite: true }] });

    expect(screen.getByRole("button", { name: "미리보기 (서식 3개 남음)" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "가져오기 (환자 처방 2개)" })).toBeEnabled();
    expect(screen.queryByText(/덮어씁니다 — 되돌릴 수 없음/)).not.toBeInTheDocument();
  });

  it("보류 문장이 없으면 일반 단추 글을 쓰고 보류 알림이 없다", async () => {
    await renderFormulaStep({ patient: totals({ total: 2, ok: 2 }), formula: totals({ total: 1, ok: 1 }) });

    expect(screen.getByRole("button", { name: "가져오기 (3개)" })).toBeInTheDocument();
    expect(screen.queryByText(/아직 확인하지 않은 서식이/)).not.toBeInTheDocument();
    expect(screen.getByText("환자 처방 2 · 서식 1")).toBeInTheDocument();
  });
});

describe("넣기 전에 볼 것(표시 묶음)", () => {
  const flagged = (extra: Record<string, unknown>) => ({
    id: 31,
    display: "표시서식.xlsx",
    status: "ok",
    reason: null,
    message: null,
    new_patient: false,
    notes: [],
    kind: "formula",
    formula_name: "표시탕",
    ...extra,
  });

  it("환자 정보 있음과 복용주의 못 읽음을 각각 묶어 개수·이름·문장을 보인다", async () => {
    await renderFormulaStep({
      formula: totals({ total: 3, ok: 3 }),
      flags: {
        results: [
          flagged({ id: 31, formula_name: "표시탕", patient_info: true }),
          flagged({ id: 32, formula_name: "가짜탕", patient_info: true, display: "가짜.xlsx" }),
          flagged({ id: 33, formula_name: "못읽탕", caution: "unknown", caution_note: "복용주의 도형을 읽지 못했습니다(가짜)." }),
        ],
        truncated: false,
      },
    });

    const formula = groupOf("서식");
    expect(within(formula).getByText(/^환자 정보 있음/, { selector: "summary" }).textContent).toBe("환자 정보 있음 2");
    expect(within(formula).getByText(/^복용주의 못 읽음/, { selector: "summary" }).textContent).toBe("복용주의 못 읽음 1");
    expect(within(formula).getByText("표시탕")).toBeInTheDocument();
    expect(within(formula).getByText("복용주의 도형을 읽지 못했습니다(가짜).")).toBeInTheDocument();
  });

  it("표시 달린 서식이 없으면 넣기 전에 볼 것 제목이 없다", async () => {
    await renderFormulaStep({ formula: totals({ total: 1, ok: 1 }) });

    expect(screen.queryByText("넣기 전에 볼 것")).not.toBeInTheDocument();
  });

  it("표시 목록을 읽지 못하면 읽지 못했다는 문장을 보인다", async () => {
    await renderFormulaStep({ formula: totals({ total: 1, ok: 1 }), flags: "fail" });

    expect(await within(groupOf("서식")).findByText("표시 달린 서식 목록을 읽지 못했습니다.")).toBeInTheDocument();
  });
});

describe("서식으로 넣기 단추", () => {
  it("다리 없는 실행에서 서식 파일 올리기는 kind=formula로 올리고 환자 파일 올리기는 kind를 붙이지 않는다", async () => {
    const user = userEvent.setup();
    await renderStep();

    await user.upload(screen.getByLabelText("서식으로 가져올 파일"), new File(["x"], "가짜서식.xlsx"));
    await waitFor(() => expect(callsTo("/api/import/sources/upload")).toHaveLength(1));
    await user.upload(screen.getByLabelText("가져올 파일"), new File(["x"], "a.xlsx"));

    await waitFor(() => expect(callsTo("/api/import/sources/upload")).toHaveLength(2));
    const [formula, patient] = callsTo("/api/import/sources/upload") as [Request, Request];
    expect(new URL(formula.url).searchParams.get("kind")).toBe("formula");
    expect(new URL(patient.url).searchParams.has("kind")).toBe(false);
  });

  it("다리 있는 실행에서 서식 파일 고르기·서식 폴더 고르기는 각각 formula_files·formula_folder로 부른다", async () => {
    const user = userEvent.setup();
    installBridge();
    await renderStep();
    const choose = window.pywebview!.api!.choose_import as unknown as ReturnType<typeof vi.fn>;

    await user.click(screen.getByRole("button", { name: "서식 파일 고르기" }));
    await waitFor(() => expect(choose).toHaveBeenCalledTimes(1));
    await user.click(screen.getByRole("button", { name: "서식 폴더 고르기" }));

    await waitFor(() => expect(choose).toHaveBeenCalledTimes(2));
    expect(choose.mock.calls.map((c) => c[0])).toEqual(["formula_files", "formula_folder"]);
    expect(screen.queryByLabelText("서식으로 가져올 파일")).not.toBeInTheDocument();
  });
});

describe("가져오기 시작 대기 중 잠금", () => {
  it("가져오기를 눌러 백업 응답을 기다리는 동안 덮어쓰기 체크 상자와 가져오기 단추가 잠긴다", async () => {
    let release: () => void = () => undefined;
    onBegin = () =>
      new Promise<Response>((resolve) => {
        release = () => resolve(json({ message: "시작하지 않았습니다." }, 503));
      });
    const user = await renderFormulaStep({
      formula: totals({ total: 2, ok: 1, skipped: 1 }),
      rows: [
        { id: 11, name: "가짜탕", display: "가짜탕.xlsx", overwrite: true },
        { id: 12, name: "시험탕", display: "시험탕.xlsx", overwrite: false },
      ],
    });

    await user.click(screen.getByRole("button", { name: /^가져오기 \(/ }));

    await waitFor(() => expect(rowBox("시험탕")).toHaveAttribute("aria-disabled", "true"));
    expect(screen.getByRole("button", { name: /^가져오기/ })).toBeDisabled();
    await act(async () => release());
    await waitFor(() => expect(rowBox("시험탕")).not.toHaveAttribute("aria-disabled", "true"));
  });
});
