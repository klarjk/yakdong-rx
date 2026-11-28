// 찾기 탭의 처방 묶음 — 요청 규칙(검색칸·기간)·거절·옆판 지면·서식으로 저장. 서버는 fetch 흉내로 대신한다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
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

const PERIOD_NONE = { start: null, end: null };

function row(id: number, name: string) {
  return {
    id,
    date: "2026.9.30",
    formula_name: name,
    formula_source: null,
    chub_count: 10,
    imported_original: false,
    patient: { id: 1, chart_no: "0001", name: "홍길동" },
  };
}
const ROW_1 = row(11, "가짜탕");
const ROW_2 = row(12, "다른가짜탕");

const APPLIED = {
  items: [
    { herb_name: "가짜감초", processing: "", don: "3" },
    { herb_name: "가짜인삼", processing: "", don: "7.5" },
  ],
};

type Handler = (request: Request) => Response | Promise<Response>;
let onFind: Handler;
let onApplied: Handler;
let onSave: Handler;
const all: Request[] = [];

function calls(method: string, path: string): Request[] {
  return all.filter((r) => r.method === method && new URL(r.url).pathname === path);
}
function finds(): URL[] {
  return calls("GET", "/api/prescription/find").map((r) => new URL(r.url));
}

beforeEach(() => {
  all.length = 0;
  onFind = () => json({ rows: [ROW_1, ROW_2], more: false, period: PERIOD_NONE });
  onApplied = () => json(APPLIED);
  onSave = () => json({ formula_name: "가짜탕", replaced: false });
  vi.stubGlobal("fetch", (request: Request) => {
    all.push(request);
    const path = new URL(request.url).pathname;
    if (path === "/api/patients") return Promise.resolve(json({ patients: [], more: false }));
    if (path === "/api/patients/chart-no-conflicts") return Promise.resolve(json({ groups: [] }));
    if (path === "/api/prescription/find") return Promise.resolve(onFind(request));
    if (/^\/api\/prescription\/\d+\/applied$/.test(path)) return Promise.resolve(onApplied(request));
    if (path === "/api/formula/user/from-prescription") return Promise.resolve(onSave(request));
    return Promise.resolve(json({ message: "없음" }, 404));
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function renderPage() {
  // openapi-fetch는 클라이언트를 만들 때의 fetch를 붙든다 — 흉내 낸 fetch를 건 뒤에 모듈을 새로 읽는다.
  vi.resetModules();
  const { default: PatientsPage } = await import("./PatientsPage");
  const { CompareProvider } = await import("@/features/compare/state");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <CompareProvider>
        <MemoryRouter initialEntries={["/patients"]}>
          <Routes>
            <Route path="/patients" element={<PatientsPage />} />
            <Route path="/prescription" element={<p>처방전 화면</p>} />
          </Routes>
        </MemoryRouter>
      </CompareProvider>
    </QueryClientProvider>,
  );
}

const searchbox = () => screen.getByRole("searchbox", { name: "찾기" });

/** 검색칸에 쳐서 처방 줄 둘이 뜰 때까지 기다린다. */
async function findRows(user: ReturnType<typeof userEvent.setup>) {
  await renderPage();
  await user.type(searchbox(), "가짜");
  await screen.findAllByRole("option");
}

describe("처방 찾기 요청 규칙", () => {
  it("검색칸 글자는 다듬지 않고 q로 가며 기간 칸은 치는 동안 요청에 들어가지 않는다", async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.type(searchbox(), " 가짜탕 ");
    await user.type(screen.getByRole("textbox", { name: "기간 시작일" }), "2026.9");
    await screen.findAllByRole("option");

    const sent = finds();
    expect(sent.map((u) => u.searchParams.get("q"))).toContain(" 가짜탕 ");
    // 기간 칸을 치는 동안(포커스가 아직 칸 안)에는 start가 요청에 실린 적이 없다.
    expect(sent.every((u) => !u.searchParams.get("start"))).toBe(true);
  });

  it("기간 칸을 벗어나면 그때의 글자가 start로 간다", async () => {
    const user = userEvent.setup();
    await renderPage();
    await user.type(searchbox(), "가짜");
    await screen.findAllByRole("option");

    await user.type(screen.getByRole("textbox", { name: "기간 시작일" }), "2026.9");
    await user.tab();

    await waitFor(() => expect(finds().some((u) => u.searchParams.get("start") === "2026.9")).toBe(true));
    expect(finds().filter((u) => u.searchParams.get("start")).every((u) => u.searchParams.get("start") === "2026.9")).toBe(true);
  });

  it("기간 칸에서 Enter를 치면 그 글자가 end로 간다", async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.type(screen.getByRole("textbox", { name: "기간 끝일" }), "2026.10{Enter}");

    await waitFor(() => expect(finds().some((u) => u.searchParams.get("end") === "2026.10")).toBe(true));
  });

  it("검색칸과 기간이 모두 비면 처방 찾기를 부르지 않고 안내 문구를 보인다", async () => {
    await renderPage();

    expect(await screen.findByText("처방명이나 약재명을 치면 여기에 처방이 나옵니다")).toBeInTheDocument();
    // 환자 묶음 요청이 끝날 시간을 준 뒤에도 처방 요청은 없다.
    await waitFor(() => expect(calls("GET", "/api/patients").length).toBeGreaterThan(0));
    expect(finds()).toHaveLength(0);
  });

  it("더 있다고 하면 머리에 N건 이상과 목록 끝에 앞의 N건만 보인다는 문구를 보인다", async () => {
    const user = userEvent.setup();
    onFind = () => json({ rows: [ROW_1, ROW_2], more: true, period: PERIOD_NONE });
    await renderPage();

    await user.type(searchbox(), "가짜");

    expect(await screen.findByText("2건 이상")).toBeInTheDocument();
    expect(screen.getByText(/앞의 2건만 보입니다/)).toBeInTheDocument();
  });

  it("더 없으면 N건만 보이고 앞의 N건만 보인다는 문구는 없다", async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.type(searchbox(), "가짜");

    expect(await screen.findByText("2건")).toBeInTheDocument();
    expect(screen.queryByText(/건만 보입니다/)).not.toBeInTheDocument();
  });

  it("기간이 거절되면 서버 문장을 알림으로 보이고 직전의 처방 줄은 남지 않는다", async () => {
    const user = userEvent.setup();
    onFind = (request) =>
      new URL(request.url).searchParams.get("start")
        ? json({ message: "시작일을 읽지 못했습니다: 2026.13", field: "start" }, 422)
        : json({ rows: [ROW_1, ROW_2], more: false, period: PERIOD_NONE });
    await renderPage();
    await user.type(searchbox(), "가짜");
    await screen.findAllByRole("option");

    await user.type(screen.getByRole("textbox", { name: "기간 시작일" }), "2026.13");
    await user.tab();

    expect(await screen.findByRole("alert")).toHaveTextContent("시작일을 읽지 못했습니다: 2026.13");
    expect(screen.queryAllByRole("option")).toHaveLength(0);
  });
});

describe("옆판", () => {
  it("처방 줄을 누르면 선택 표시가 서고 지면에 약재명과 돈이 그려진다", async () => {
    const user = userEvent.setup();
    await findRows(user);
    const [first, second] = screen.getAllByRole("option");

    await user.click(first!);

    expect(first).toHaveAttribute("aria-selected", "true");
    expect(second).toHaveAttribute("aria-selected", "false");
    const panel = await screen.findByRole("complementary", { name: "고른 처방" });
    expect(await within(panel).findByText("가짜감초")).toBeInTheDocument();
    expect(within(panel).getByText("가짜인삼")).toBeInTheDocument();
    expect(within(panel).getByText("7.5")).toBeInTheDocument();
    expect(calls("GET", "/api/prescription/11/applied")).toHaveLength(1);
  });

  it("처방 목록에서 아래 화살표를 치면 다음 줄이 선택된다", async () => {
    const user = userEvent.setup();
    await findRows(user);
    const [first, second] = screen.getAllByRole("option");
    await user.click(first!);

    await user.keyboard("{ArrowDown}");

    expect(second).toHaveAttribute("aria-selected", "true");
    expect(first).toHaveAttribute("aria-selected", "false");
  });

  it("그 처방이 없으면 찾지 못했다는 문구를 보이고 저장·비교는 꺼지고 열기는 살아 있다", async () => {
    const user = userEvent.setup();
    onApplied = () => json({ message: "없음" }, 404);
    await findRows(user);

    await user.click(screen.getAllByRole("option")[0]!);

    expect(await screen.findByText("그 처방을 찾지 못했습니다")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "서식으로 저장" })).toBeDisabled();
    expect(screen.getByRole("button", { name: /비교에 담기/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "열기" })).toBeEnabled();
  });
});

describe("서식으로 저장", () => {
  async function openEditor(user: ReturnType<typeof userEvent.setup>) {
    await findRows(user);
    await user.click(screen.getAllByRole("option")[0]!);
    await user.click(await screen.findByRole("button", { name: "서식으로 저장" }));
    return screen.findByRole("textbox", { name: "서식 이름" });
  }

  it("이름 칸이 처방명으로 미리 채워지고 저장은 처방 번호·이름·덮어쓰기 거짓을 보낸다", async () => {
    const user = userEvent.setup();
    const name = await openEditor(user);
    expect(name).toHaveValue("가짜탕");

    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(await screen.findByText(/저장했습니다 — 내 서식 「가짜탕」/)).toBeInTheDocument();
    const posts = calls("POST", "/api/formula/user/from-prescription");
    expect(posts).toHaveLength(1);
    expect(await posts[0]!.json()).toEqual({ prescription_id: 11, formula_name: "가짜탕", overwrite: false });
  });

  it("같은 이름이 있으면 덮어쓰기 단추와 경고가 뜨고 덮어쓰기는 overwrite 참으로 보낸다", async () => {
    const user = userEvent.setup();
    onSave = async (request) => {
      const body = (await request.clone().json()) as { overwrite: boolean };
      return body.overwrite ? json({ formula_name: "가짜탕", replaced: true }) : json({ message: "이름 중복" }, 409);
    };
    await openEditor(user);

    await user.click(screen.getByRole("button", { name: "저장" }));
    const overwrite = await screen.findByRole("button", { name: "덮어쓰기" });
    expect(screen.getByText(/같은 이름의 서식이 이미 있습니다/)).toBeInTheDocument();
    expect(screen.getByText(/되돌릴 수 없습니다/)).toBeInTheDocument();
    await user.click(overwrite);

    expect(await screen.findByText(/덮어썼습니다 — 내 서식 「가짜탕」/)).toBeInTheDocument();
    const posts = calls("POST", "/api/formula/user/from-prescription");
    expect(await posts[1]!.json()).toMatchObject({ overwrite: true });
  });

  it("덮어쓰기 확인 뒤 이름을 한 글자 고치면 저장 단추로 돌아오고 다시 보낼 때는 overwrite 거짓이다", async () => {
    const user = userEvent.setup();
    onSave = () => json({ message: "이름 중복" }, 409);
    const name = await openEditor(user);
    await user.click(screen.getByRole("button", { name: "저장" }));
    await screen.findByRole("button", { name: "덮어쓰기" });

    await user.type(name, "2");

    expect(screen.queryByRole("button", { name: "덮어쓰기" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(calls("POST", "/api/formula/user/from-prescription")).toHaveLength(2));
    const posts = calls("POST", "/api/formula/user/from-prescription");
    expect(await posts[1]!.json()).toEqual({ prescription_id: 11, formula_name: "가짜탕2", overwrite: false });
  });

  it("서버가 막으면 이유를 저장하지 않았다는 문장으로 보인다", async () => {
    const user = userEvent.setup();
    onSave = () => json({ blocking: ["서식 이름이 비어 있습니다."] }, 422);
    const name = await openEditor(user);
    await user.clear(name);

    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(await screen.findByText("저장하지 않았습니다 — 서식 이름이 비어 있습니다.")).toBeInTheDocument();
    expect(screen.queryByText(/저장했습니다/)).not.toBeInTheDocument();
  });

  it("응답이 오기 전에는 저장 완료 문구가 없고 응답이 오면 그때 보인다", async () => {
    const user = userEvent.setup();
    let release: (r: Response) => void = () => undefined;
    onSave = () => new Promise<Response>((resolve) => (release = resolve));
    await openEditor(user);

    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(await screen.findByText("저장 중…")).toBeInTheDocument();
    expect(screen.queryByText(/저장했습니다/)).not.toBeInTheDocument();
    release(json({ formula_name: "가짜탕", replaced: false }));
    expect(await screen.findByText(/저장했습니다 — 내 서식/)).toBeInTheDocument();
  });
});

describe("리뷰 반영 경계", () => {
  it("검색칸을 비웠다가 다시 치면 새 응답 전에는 그 전의 무관한 처방 줄을 되살리지 않는다", async () => {
    const user = userEvent.setup();
    await findRows(user);
    await user.clear(searchbox());
    await screen.findByText("처방명이나 약재명을 치면 여기에 처방이 나옵니다");
    let release: (r: Response) => void = () => undefined;
    onFind = () => new Promise<Response>((resolve) => (release = resolve));

    await user.type(searchbox(), "새글자");
    await waitFor(() => expect(finds().some((u) => u.searchParams.get("q") === "새글자")).toBe(true));

    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(within(screen.getByRole("region", { name: "처방" })).getAllByText("찾는 중…").length).toBeGreaterThan(0);
    release(json({ rows: [ROW_2], more: false, period: PERIOD_NONE }));
    expect(await screen.findByRole("option", { name: /다른가짜탕/ })).toBeInTheDocument();
  });

  it("이름 칸에서 Esc를 치면 이름 칸만 닫히고 포커스는 서식으로 저장 단추로 간다", async () => {
    const user = userEvent.setup();
    await findRows(user);
    await user.click(screen.getAllByRole("option")[0]!);
    const side = screen.getByRole("complementary", { name: "고른 처방" });
    await user.click(within(side).getByRole("button", { name: "서식으로 저장" }));
    const name = within(side).getByLabelText("서식 이름");
    expect(name).toHaveFocus();

    await user.keyboard("{Escape}");

    expect(within(side).queryByLabelText("서식 이름")).not.toBeInTheDocument();
    expect(within(side).getByRole("button", { name: "서식으로 저장" })).toHaveFocus();
    expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
  });

  it("저장했다는 줄은 다른 줄을 골랐다가 돌아와도 다시 보이지 않는다", async () => {
    const user = userEvent.setup();
    await findRows(user);
    await user.click(screen.getAllByRole("option")[0]!);
    const side = screen.getByRole("complementary", { name: "고른 처방" });
    await user.click(within(side).getByRole("button", { name: "서식으로 저장" }));
    await user.click(within(side).getByRole("button", { name: "저장" }));
    expect(await within(side).findByText(/저장했습니다 — 내 서식/)).toBeInTheDocument();

    await user.click(screen.getAllByRole("option")[1]!);
    await user.click(screen.getAllByRole("option")[0]!);

    expect(within(screen.getByRole("complementary", { name: "고른 처방" })).queryByText(/저장했습니다/)).not.toBeInTheDocument();
  });
});
