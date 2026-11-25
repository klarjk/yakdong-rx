// 비교 탭 — 서버 비교 창구의 응답을 그대로 그린다(표시·줄 놓기·읽지 못한 칸·빈 상태)와 [비우기]·[얹기] 동작.
// 화면은 계산하지 않는다 — 응답 값이 곧 화면 값이어야 한다(ADR-005 결정 2).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useEffect, useState, type ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1", fetch: (request: Request) => globalThis.fetch(request) }),
    onAuthFailure: () => () => undefined,
  };
});

type Pick = { kind: "user" | "template" | "prescription"; id: number };

const item = (no: number, herb_name: string, don: string, gram: string, mark: string | null = null) => ({
  no,
  herb_name,
  don,
  gram,
  mark,
});

function okColumn(title: string, items: ReturnType<typeof item>[], extra: Record<string, unknown> = {}) {
  return {
    status: "ok",
    title,
    badge: "내 서식",
    summary: "요약줄",
    counts: { same: 1, diff: 1, extra: 1, missing: 0 },
    chub_count: "20",
    herb_count: String(items.length),
    total_herb_g: "30",
    apply_as: null,
    apply_note: null,
    items,
    ...extra,
  };
}

const DRAFT_COL = okColumn("작성중탕", [item(1, "감초", "2", "7.5"), item(2, "황기", "3", "11.25")], {
  badge: "작성 중",
  counts: null,
});
const A_COL = okColumn("가짜탕A", [
  item(1, "황기", "4", "15", "more"),
  item(2, "감초", "2", "7.5"),
  item(3, "당귀", "1", "3.75", "extra"),
]);
const B_COL = okColumn("가짜탕B", [item(1, "감초", "1", "3.75", "less"), item(2, "천궁", "1", "3.75", "diff")]);
const ROWS = [
  { cells: [1, 2, 1], all_same: false },
  { cells: [2, 1, null], all_same: false },
  { cells: [null, 3, 2], all_same: false },
];
const SAME_ROWS = [{ cells: [1, 2, 2], all_same: true }, ...ROWS.slice(1)];

const U1: Pick = { kind: "user", id: 1 };
const U2: Pick = { kind: "user", id: 2 };
const P5: Pick = { kind: "prescription", id: 5 };

const key = (p: Pick) => `${p.kind}-${p.id}`;
let columnsOf: Record<string, unknown>;
let compareBody: (picks: Pick[]) => Record<string, unknown>;
const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let bodies: Array<{ draft: unknown; picks: Pick[] }>;

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

beforeEach(() => {
  bodies = [];
  columnsOf = { [key(U1)]: A_COL, [key(U2)]: B_COL };
  compareBody = (picks) => ({
    draft: DRAFT_COL,
    columns: picks.map((p) => columnsOf[key(p)]),
    rows: ROWS,
    same_rows: 0,
  });
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const url = new URL(request.url);
    if (url.pathname === "/api/prescription/compare") {
      const body = (await request.json()) as { draft: unknown; picks: Pick[] };
      bodies.push(body);
      return json(compareBody(body.picks));
    }
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** 대기 얹기를 꺼내 글자로 내보이는 처방전 화면 대역. */
async function renderCompare(picks: Pick[]) {
  vi.resetModules(); // 줄 놓는 방식(모듈 변수)을 시험마다 기본으로
  const { default: ComparePage } = await import("./ComparePage");
  const { CompareProvider, useCompare } = await import("./state");

  function Seed({ children }: { children: ReactNode }) {
    const { toggle } = useCompare();
    const [ready, setReady] = useState(false);
    useEffect(() => {
      picks.forEach((p) => toggle(p));
      setReady(true);
    }, [toggle]);
    return ready ? children : null;
  }
  function PrescriptionStub() {
    const { takePending } = useCompare();
    const [taken] = useState(() => JSON.stringify(takePending()));
    return <output data-testid="stub">{taken}</output>;
  }
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CompareProvider>
        <MemoryRouter initialEntries={["/compare"]}>
          <Seed>
            <Routes>
              <Route path="/compare" element={<ComparePage />} />
              <Route path="/prescription" element={<PrescriptionStub />} />
            </Routes>
          </Seed>
        </MemoryRouter>
      </CompareProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

/** 칸의 약재 이름 열(빈 줄 제외). */
function herbNames(section: HTMLElement): string[] {
  return Array.from(section.querySelectorAll("tbody tr"))
    .map((tr) => tr.querySelectorAll("td")[2]?.textContent ?? "")
    .filter((text) => text !== "");
}

describe("칸 그리기", () => {
  it("작성 중 칸과 담은 칸이 그려지고 요청 본문의 picks는 담은 순서다", async () => {
    await renderCompare([U2, U1]);
    columnsOf = { [key(U1)]: A_COL, [key(U2)]: B_COL };

    expect(await screen.findByRole("region", { name: "작성중탕 (작성 중)" })).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "가짜탕A" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "가짜탕B" })).toBeInTheDocument();
    expect(bodies.at(-1)?.picks).toEqual([U2, U1]);
    // 서버가 준 순서대로 칸이 놓인다
    const titles = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titles).toEqual(["작성중탕", "가짜탕B", "가짜탕A"]);
  });

  it("표시(＋·▲·▼·동그라미)는 서버 mark대로 담은 칸에만 붙고 작성 중 칸에는 없다", async () => {
    await renderCompare([U1, U2]);
    const a = await screen.findByRole("region", { name: "가짜탕A" });
    const b = screen.getByRole("region", { name: "가짜탕B" });
    const draft = screen.getByRole("region", { name: "작성중탕 (작성 중)" });

    expect(within(a).getByLabelText("작성 중에 없는 약재")).toHaveTextContent("＋");
    expect(within(a).getByLabelText("작성 중보다 많음")).toHaveTextContent("▲");
    expect(within(b).getByLabelText("작성 중보다 적음")).toHaveTextContent("▼");
    // 용량 동그라미: more·less·diff 줄의 돈수에 붙고 extra·무표시 줄에는 없다
    expect(a.querySelectorAll(".cmp-circle")).toHaveLength(1);
    expect(b.querySelectorAll(".cmp-circle")).toHaveLength(2);
    expect(draft.querySelectorAll(".cmp-circle")).toHaveLength(0);
    expect(within(draft).queryByLabelText("작성 중에 없는 약재")).not.toBeInTheDocument();
  });

  it("같은 약재는 같은 줄에 놓이고 없는 칸은 빈 줄이나 「이 처방에는 없음」이다", async () => {
    await renderCompare([U1]);
    const a = await screen.findByRole("region", { name: "가짜탕A" });
    const draft = screen.getByRole("region", { name: "작성중탕 (작성 중)" });

    // 줄 0: 작성 중 감초 ↔ A 감초 ... 서버 rows가 [1,2],[2,1],[null,3]
    const nameAt = (section: HTMLElement, row: number) =>
      section.querySelectorAll("tbody tr")[row]?.querySelectorAll("td")[2]?.textContent;
    expect(nameAt(draft, 0)).toBe("감초");
    expect(nameAt(a, 0)).toBe("감초");
    expect(nameAt(draft, 1)).toBe("황기");
    expect(nameAt(a, 1)).toBe("황기");
    expect(nameAt(a, 2)).toBe("당귀");
    expect(nameAt(draft, 2)).toBe("");
  });

  it("담은 칸에 없는 약재 줄은 「이 처방에는 없음」으로 그린다", async () => {
    compareBody = (picks) => ({
      draft: DRAFT_COL,
      columns: picks.map((p) => columnsOf[key(p)]),
      rows: [
        { cells: [1, 1], all_same: false },
        { cells: [2, null], all_same: false },
      ],
      same_rows: 0,
    });
    await renderCompare([U2]);
    const b = await screen.findByRole("region", { name: "가짜탕B" });

    // 작성 중 황기(줄 1)는 B에 없다
    expect(within(b).getByLabelText("이 처방에는 없음")).toBeInTheDocument();
  });

  it("「원래 순서」로 바꾸면 각 칸의 items 순서대로 그린다", async () => {
    const user = await renderCompare([U1]);
    const a = await screen.findByRole("region", { name: "가짜탕A" });
    expect(herbNames(a)).toEqual(["감초", "황기", "당귀"]);

    await user.click(screen.getByRole("button", { name: "원래 순서" }));

    expect(herbNames(screen.getByRole("region", { name: "가짜탕A" }))).toEqual(["황기", "감초", "당귀"]);
    expect(screen.getByRole("button", { name: "원래 순서" })).toHaveAttribute("aria-pressed", "true");
  });

  it("「차이 나는 줄만」은 all_same 줄을 숨기고 숨긴 줄 수를 알린다", async () => {
    compareBody = (picks) => ({
      draft: DRAFT_COL,
      columns: picks.map((p) => columnsOf[key(p)]),
      rows: SAME_ROWS,
      same_rows: 1,
    });
    const user = await renderCompare([U1]);
    const a = await screen.findByRole("region", { name: "가짜탕A" });
    expect(herbNames(a)).toEqual(["감초", "황기", "당귀"]);
    expect(screen.queryByText(/같은 약재 \d+줄 숨김/)).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "차이 나는 줄만" }));

    expect(herbNames(screen.getByRole("region", { name: "가짜탕A" }))).toEqual(["황기", "당귀"]);
    expect(screen.getByText("같은 약재 1줄 숨김")).toBeInTheDocument();
  });
});

describe("읽지 못한 칸", () => {
  const unreadable = (reason: string, retry: boolean) => ({
    status: "unreadable",
    reason,
    message: retry ? "잠시 뒤 다시 시도해 주세요." : "그 처방은 지워졌습니다.",
    retry,
  });

  it("busy(retry:true)는 [다시 시도]가 있고 [얹기]는 꺼져 있으며 누르면 다시 요청한다", async () => {
    columnsOf[key(U2)] = unreadable("busy", true);
    const user = await renderCompare([U1, U2]);
    const cell = await screen.findByRole("region", { name: "불러오지 못한 칸" });
    expect(within(cell).getByRole("button", { name: "얹기" })).toBeDisabled();
    expect(within(screen.getByRole("region", { name: "가짜탕A" })).getByRole("button", { name: "가짜탕A 얹기" })).toBeEnabled();
    const before = bodies.length;

    await user.click(within(cell).getByRole("button", { name: "다시 시도" }));

    await waitFor(() => expect(bodies.length).toBeGreaterThan(before));
  });

  it("gone(retry:false)은 [다시 시도]가 없고 [비우기]만 있다", async () => {
    columnsOf[key(U2)] = unreadable("gone", false);
    await renderCompare([U1, U2]);

    const cell = await screen.findByRole("region", { name: "불러오지 못한 칸" });

    expect(within(cell).getByText("그 처방은 지워졌습니다.")).toBeInTheDocument();
    expect(within(cell).queryByRole("button", { name: "다시 시도" })).not.toBeInTheDocument();
    expect(within(cell).getAllByRole("button", { name: /비우기/ }).length).toBeGreaterThan(0);
  });
});

describe("빈 상태", () => {
  it("담은 것이 없으면 안내 문구를 보이고 전체 비우기는 꺼져 있다", async () => {
    compareBody = () => ({ draft: null, columns: [], rows: [], same_rows: 0 });
    await renderCompare([]);

    expect(await screen.findByText("담은 처방이 없습니다")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "전체 비우기" })).toBeDisabled();
  });

  it("작성 중 처방이 비어 있으면(draft:null) 안내 문구를 내고 요청에도 draft:null을 싣는다", async () => {
    compareBody = (picks) => ({
      draft: null,
      columns: picks.map((p) => columnsOf[key(p)]),
      rows: ROWS.map((row) => ({ ...row, cells: row.cells.slice(0, 2) })),
      same_rows: 0,
    });
    await renderCompare([U1]);

    expect(await screen.findByText("작성 중 처방이 비어 있어 차이를 표시하지 않습니다")).toBeInTheDocument();
    expect(await screen.findByRole("region", { name: "가짜탕A" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /작성 중\)/ })).not.toBeInTheDocument();
    expect(bodies.at(-1)?.draft).toBeNull();
  });
});

describe("칸 동작", () => {
  it("[비우기]는 그 칸만 빼고 남은 참조로 다시 요청한다", async () => {
    const user = await renderCompare([U1, U2, P5]);
    columnsOf[key(P5)] = okColumn("가짜탕C", [item(1, "감초", "2", "7.5")]);
    await screen.findByRole("region", { name: "가짜탕A" });
    await screen.findByRole("region", { name: "가짜탕B" });

    await user.click(screen.getByRole("button", { name: "가짜탕B 비우기" }));

    await waitFor(() => expect(bodies.at(-1)?.picks).toEqual([U1, P5]));
    await waitFor(() => expect(screen.queryByRole("region", { name: "가짜탕B" })).not.toBeInTheDocument());
    expect(screen.getByRole("region", { name: "가짜탕A" })).toBeInTheDocument();
  });

  it("[얹기]는 그 칸의 참조·얹기 갈래를 맡기고 처방전 화면으로 간다", async () => {
    columnsOf[key(P5)] = okColumn("옛처방", [item(1, "감초", "2", "7.5")], { apply_as: "formula" });
    const user = await renderCompare([U1, P5]);
    await screen.findByRole("region", { name: "옛처방" });

    await user.click(screen.getByRole("button", { name: "옛처방 얹기" }));

    const stub = await screen.findByTestId("stub");
    expect(JSON.parse(stub.textContent ?? "null")).toEqual({ pick: P5, applyAs: "formula" });
  });
});
