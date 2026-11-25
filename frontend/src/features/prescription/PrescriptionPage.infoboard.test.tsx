// 정보판 — 목록 자리(ADR-005 결정 5·6, 사양서 6절). 글자·숫자는 전부 가짜 값이다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});
vi.mock("@/api/bridge", () => ({ setDirty: vi.fn() }));

const NEW_DRAFT = {
  pres_date: "2026.10.4",
  formula_name: "",
  formula_source: "",
  medicine_kind_slot: null,
  chub_count: "",
  dose_cc: "",
  po_count: "",
  don_to_gram: "4",
  items: [],
  liquid_source: "auto",
  total_liquid_cc: "",
  total_liquid2_cc: "",
  caution_tags: [],
  reference_tags: [],
  reference: "",
  etc_caution: "",
  memo: "",
  payment_amount: "",
  payment_date: "",
  payment_method: null,
};

const NO_EXT = { list: null, actions: [], status: [], formula_source: null, place: null };
const WITH_EXT = {
  list: { ext_id: "ext-a", title: "목록A", poll_seconds: 1 },
  actions: [],
  status: [],
  formula_source: null,
  place: null,
};

const HERB_NAMES = ["약재가", "약재나", "약재다", "약재라", "약재마", "약재바", "약재사", "약재아"];
const BOARD = {
  patients: "1,234",
  prescriptions: "5,678",
  user_formulas: "12",
  this_month: "0",
  herbs_caption: "최근 1년 · 약재 캡션",
  herbs: HERB_NAMES.map((name, i) => ({ name, count: String(900 - i * 100), bar: 100 - i * 10 })),
  formulas_caption: "최근 1년 · 서식 캡션",
  formulas: [
    { name: "서식가", badge: "내 서식", count: "40" },
    { name: "서식나", badge: "기본 서식", count: "30" },
    { name: "서식다", badge: null, count: "20" },
  ],
};
const EMPTY_BOARD = { ...BOARD, herbs: [], formulas: [] };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let slotsReply: unknown;
let boardReply: () => Response;

const calls = (path: string) => fetchMock.mock.calls.filter(([request]) => new URL(request.url).pathname === path).length;

beforeEach(() => {
  slotsReply = NO_EXT;
  boardReply = () => json(BOARD);
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/common/boot") return json({ notices: [] });
    if (path === "/api/ext/slots") return json(slotsReply);
    if (path === "/api/prescription/info-board") return boardReply();
    if (path === "/api/ext/ext-a/list") {
      return json({
        state: "ok",
        rows: [{ ref: "r1", title: "줄A", subtitle: "", badges: [], group: "" }],
        more: false,
        message: "",
      });
    }
    if (path === "/api/formula/user" && request.method === "POST") {
      return json({ replaced: false, formula_name: "서식가" });
    }
    if (path === "/api/prescription/options") {
      return json({
        new_draft: NEW_DRAFT,
        kinds: [],
        caution_items: [],
        reference_items: [],
        liquid2_enabled: true,
        payment_print: true,
        mono_print: false,
      });
    }
    if (path === "/api/prescription/preview") {
      return json({
        grams: [],
        don_sum: null,
        total_herb_g: "0",
        total_liquid_cc_1: "",
        total_liquid_cc_2: "",
        liquid_exact: null,
        warnings: [],
        tidy: { pres_date: null, payment_amount: null },
      });
    }
    if (path.startsWith("/api/prescription/patient/")) return json({ entries: [], total: 0, latest_date: null });
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function mount({ reset }: { reset: boolean }) {
  if (reset) vi.resetModules();
  const { default: PrescriptionPage } = await import("@/features/prescription/PrescriptionPage");
  const { SessionProvider } = await import("@/app/session");
  const { CompareProvider } = await import("@/features/compare/state");
  const view = render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CompareProvider>
        <SessionProvider>
          <MemoryRouter initialEntries={["/prescription"]}>
            <PrescriptionPage />
          </MemoryRouter>
        </SessionProvider>
      </CompareProvider>
    </QueryClientProvider>,
  );
  await screen.findByRole("button", { name: "총물량 직접 입력" });
  return view;
}

describe("확장이 없을 때 정보판", () => {
  it("제목과 서버가 준 숫자·약재 8줄·서식 딱지를 그대로 그리고 전환 탭과 장식은 없다", async () => {
    await mount({ reset: true });

    const board = await screen.findByText("1,234");
    expect(screen.getByRole("heading", { name: "정보판" })).toBeInTheDocument();
    expect(screen.queryByRole("tablist")).toBeNull();
    expect(screen.queryByTestId("herb-filler")).toBeNull();
    const area = screen.getByRole("heading", { name: "정보판" }).closest("section")!;
    expect(board).toBeInTheDocument();
    expect(within(area).getByText("5,678")).toBeInTheDocument();
    expect(within(area).getByText("12")).toBeInTheDocument();
    // 숫자 0은 그대로 보인다
    expect(within(area).getByText("0")).toBeInTheDocument();

    const herbs = within(screen.getByRole("region", { name: "자주 쓰는 약재" })).getAllByRole("listitem");
    expect(herbs).toHaveLength(8);
    expect(herbs[0]).toHaveTextContent("약재가");
    expect(herbs[0]).toHaveTextContent("900");
    expect(herbs[7]).toHaveTextContent("약재아");

    const formulas = within(screen.getByRole("region", { name: "자주 쓰는 서식" })).getAllByRole("listitem");
    expect(formulas[0]).toHaveTextContent("내 서식");
    expect(formulas[1]).toHaveTextContent("기본 서식");
    expect(formulas[2]).toHaveTextContent("서식다");
    expect(formulas[2]).not.toHaveTextContent("내 서식");
    expect(formulas[2]).not.toHaveTextContent("기본 서식");
  });

  it("약재와 서식이 모두 비면 집계할 처방이 없다는 한 줄을 보이고 숫자 0은 그대로 둔다", async () => {
    boardReply = () => json({ ...EMPTY_BOARD, patients: "0", prescriptions: "0", user_formulas: "0", this_month: "0" });
    await mount({ reset: true });

    expect(await screen.findByText("아직 집계할 처방이 없습니다")).toBeInTheDocument();
    const area = screen.getByRole("heading", { name: "정보판" }).closest("section")!;
    expect(within(area).getAllByText("0")).toHaveLength(4);
    expect(screen.queryByRole("region", { name: "자주 쓰는 약재" })).toBeNull();
  });

  it("정보판 응답이 실패해도 한 줄 안내만 뜨고 처방전 화면은 그대로 쓸 수 있다", async () => {
    boardReply = () => json({ message: "오류" }, 500);
    const user = userEvent.setup();
    await mount({ reset: true });

    expect(await screen.findByText("정보를 불러오지 못했습니다")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "총물량 직접 입력" })).toBeEnabled();
    const name = screen.getByLabelText("처방명", { exact: true });
    await user.type(name, "가짜탕");
    expect(name).toHaveValue("가짜탕");
  });

  it("서식으로 저장에 성공하면 정보판을 다시 받는다", async () => {
    const user = userEvent.setup();
    await mount({ reset: true });
    await screen.findByText("1,234");
    const before = calls("/api/prescription/info-board");

    await user.click(screen.getByRole("button", { name: "서식으로 저장" }));

    await waitFor(() => expect(calls("/api/prescription/info-board")).toBeGreaterThan(before));
  });
});

describe("목록 확장이 있을 때 목록 자리", () => {
  beforeEach(() => {
    slotsReply = WITH_EXT;
  });

  it("처음엔 목록 탭이 골라져 있고 정보판 탭을 누르면 정보판이 보이며 목록 패널은 숨기기만 한다", async () => {
    const user = userEvent.setup();
    await mount({ reset: true });

    const listTab = await screen.findByRole("tab", { name: /목록A/ });
    const infoTab = screen.getByRole("tab", { name: "정보판" });
    expect(listTab).toHaveAttribute("aria-selected", "true");
    expect(infoTab).toHaveAttribute("aria-selected", "false");
    expect(await screen.findByRole("button", { name: "줄A" })).toBeVisible();
    expect(screen.getByText(/갱신$/)).toBeInTheDocument();

    await user.click(infoTab);

    expect(infoTab).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("1,234")).toBeVisible();
    // 목록 패널은 DOM에 남되 보이지 않는다
    const rowButton = screen.getByRole("button", { name: "줄A", hidden: true });
    expect(rowButton).toBeInTheDocument();
    expect(rowButton).not.toBeVisible();
    // 갱신 시각 글자는 목록을 볼 때만
    expect(screen.queryByText(/갱신$/)).toBeNull();
  });

  it("정보판을 보는 동안에도 목록 주기 조회는 계속 돈다", async () => {
    const user = userEvent.setup();
    await mount({ reset: true });
    await screen.findByRole("button", { name: "줄A" });
    await user.click(screen.getByRole("tab", { name: "정보판" }));
    const before = calls("/api/ext/ext-a/list");

    await waitFor(() => expect(calls("/api/ext/ext-a/list")).toBeGreaterThan(before), { timeout: 4000 });
  });

  it("같은 실행에서 화면을 다시 그리면 고른 정보판이 남고 모듈을 새로 읽으면 목록으로 돌아간다", async () => {
    const user = userEvent.setup();
    const first = await mount({ reset: true });
    await user.click(await screen.findByRole("tab", { name: "정보판" }));
    first.unmount();

    await mount({ reset: false });
    expect(await screen.findByRole("tab", { name: "정보판" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: /목록A/ })).toHaveAttribute("aria-selected", "false");

    screen.getByRole("tab", { name: "정보판" }).ownerDocument.body.innerHTML = "";
    await mount({ reset: true });
    expect(await screen.findByRole("tab", { name: /목록A/ })).toHaveAttribute("aria-selected", "true");
  });
});
