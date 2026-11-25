// 처방전 화면 오른쪽 열 — 환자 카드의 찾기·확정·이력 줄, 지면 머리의 환자 표시.
// 서버는 fetch 흉내로 대신한다. 환자는 가짜 값(홍길동·0001)만 쓴다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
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

const HONG_A = { id: 1, chart_no: "0001", name: "홍길동" };
const HONG_B = { id: 2, chart_no: "0002", name: "홍길순" };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let lookupReply: unknown;
let searchReply: unknown;
let historyReply: unknown;

function callsTo(path: string): Request[] {
  return fetchMock.mock.calls.map(([r]) => r).filter((r) => new URL(r.url).pathname === path);
}

beforeEach(() => {
  lookupReply = { status: "not_found", patient: null };
  searchReply = { patients: [], more: false };
  historyReply = { entries: [], total: 0, latest_date: null };
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/common/boot") return json({ notices: [] });
    if (path === "/api/ext/slots") {
      return json({ list: null, actions: [], status: [], formula_source: null, place: null });
    }
    if (path === "/api/prescription/options") {
      return json({ new_draft: NEW_DRAFT, kinds: [], caution_items: [], reference_items: [], liquid2_enabled: true, payment_print: true, mono_print: false });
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
    if (path === "/api/patients/lookup") return json(lookupReply);
    if (path === "/api/patients") return json(searchReply);
    if (path.startsWith("/api/prescription/patient/")) return json(historyReply);
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** 모듈을 새로 읽어 앞 시험의 편집 상태와 세션 문맥을 버린다. */
async function renderPage() {
  vi.resetModules();
  const { default: PrescriptionPage } = await import("./PrescriptionPage");
  const { SessionProvider } = await import("@/app/session");
  const { CompareProvider } = await import("@/features/compare/state");
  render(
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
  await screen.findByText("환자 미지정");
}

async function find(term: string) {
  const user = userEvent.setup();
  await user.type(screen.getByPlaceholderText("차트번호 또는 이름"), term);
  await user.click(screen.getByRole("button", { name: "찾기" }));
  return user;
}

describe("환자 카드 — 찾기", () => {
  it("환자가 없으면 환자 미지정과 찾기 칸과 찾기 단추가 보인다", async () => {
    await renderPage();

    expect(screen.getByText("환자 미지정")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("차트번호 또는 이름")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "찾기" })).toBeInTheDocument();
  });

  it("차트번호가 그대로 맞으면 친 글자 그대로 물어 대화상자 없이 확정한다", async () => {
    lookupReply = { status: "found", patient: HONG_A };
    await renderPage();

    await find(" 0001");

    const card = await screen.findByRole("region", { name: "환자" });
    expect(await within(card).findByText("지금 작성 중")).toBeInTheDocument();
    expect(within(card).getByText("홍길동")).toBeInTheDocument();
    expect(within(card).getByText("0001")).toBeInTheDocument();
    expect(new URL(callsTo("/api/patients/lookup")[0]!.url).searchParams.get("chart_no")).toBe(" 0001");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(callsTo("/api/patients")).toHaveLength(0);
  });

  it("차트번호로는 없고 이름으로 한 명이 걸리면 바로 확정한다", async () => {
    searchReply = { patients: [{ patient: HONG_A, last_date: null }], more: false };
    await renderPage();

    await find("홍길동");

    const card = await screen.findByRole("region", { name: "환자" });
    expect(await within(card).findByText("지금 작성 중")).toBeInTheDocument();
    expect(new URL(callsTo("/api/patients")[0]!.url).searchParams.get("q")).toBe("홍길동");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("번호 일부만 겹쳐 걸린 한 명은 확정하지 않고 후보로만 보인다", async () => {
    // 서버의 찾기는 차트번호 일부만 겹쳐도 걸린다 — 새 환자의 번호 1을 쳤는데 0001번 환자가 열리면 안 된다
    searchReply = { patients: [{ patient: HONG_A, last_date: null }], more: false };
    await renderPage();

    await find("1");

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: /홍길동/ })).toBeInTheDocument();
    expect(screen.getByText("환자 미지정")).toBeInTheDocument();
  });

  it("여럿이 걸리면 첫 사람을 고르지 않고 후보 대화상자를 열며, 하나를 누르면 확정한다", async () => {
    searchReply = {
      patients: [
        { patient: HONG_A, last_date: null },
        { patient: HONG_B, last_date: null },
      ],
      more: false,
    };
    await renderPage();

    const user = await find("홍");

    const dialog = await screen.findByRole("dialog");
    expect(screen.getByText("환자 미지정")).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: /0002/ }));
    const card = await screen.findByRole("region", { name: "환자" });
    expect(await within(card).findByText("홍길순")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("아무도 없으면 못 찾았다는 안내와 함께 대화상자가 열린다", async () => {
    await renderPage();

    await find("없는사람");

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("찾지 못했습니다. 새 환자면 차트번호와 이름을 넣어 주세요.")).toBeInTheDocument();
    expect(screen.getByText("환자 미지정")).toBeInTheDocument();
  });

  it("못 찾은 이름은 대화상자 이름 칸으로, 못 찾은 번호는 차트번호 칸으로 옮겨 간다", async () => {
    await renderPage();

    await find("없는사람");

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByLabelText("이름")).toHaveValue("없는사람");
    expect(within(dialog).getByLabelText("차트번호")).toHaveValue("");
  });

  it("한 명이어도 더 있다고 하면 자동 확정하지 않고 대화상자를 연다", async () => {
    searchReply = { patients: [{ patient: HONG_A, last_date: null }], more: true };
    await renderPage();

    await find("홍");

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: /0001/ })).toBeInTheDocument();
    expect(screen.getByText("환자 미지정")).toBeInTheDocument();
  });

  it("빈 칸으로 찾기를 누르면 요청 없이 대화상자가 열린다", async () => {
    const user = userEvent.setup();
    await renderPage();

    await user.click(screen.getByRole("button", { name: "찾기" }));

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(callsTo("/api/patients/lookup")).toHaveLength(0);
    expect(callsTo("/api/patients")).toHaveLength(0);
  });
});

describe("환자 카드 — 확정된 환자", () => {
  async function settle() {
    lookupReply = { status: "found", patient: HONG_A };
    await renderPage();
    const user = await find("0001");
    const card = await screen.findByRole("region", { name: "환자" });
    await within(card).findByText("지금 작성 중");
    return { user, card };
  }

  it("이력 건수와 최근 날짜, 지면의 처방일을 보인다", async () => {
    historyReply = { entries: [], total: 4, latest_date: "2026.10.2" };

    const { card } = await settle();

    expect(await within(card).findByText("이력 4건 · 최근 2026.10.2")).toBeInTheDocument();
    expect(within(card).getByText("처방일 2026.10.4")).toBeInTheDocument();
  });

  it("최근 날짜가 없으면 이력 0건만 보인다", async () => {
    const { card } = await settle();

    expect(await within(card).findByText("이력 0건")).toBeInTheDocument();
    expect(within(card).queryByText(/최근/)).toBeNull();
  });

  it("환자 바꾸기를 누르면 환자 찾기 대화상자가 열린다", async () => {
    const { user, card } = await settle();

    await user.click(within(card).getByRole("button", { name: "환자 바꾸기" }));

    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("지면 머리에는 차트번호와 이름이 글자로만 보이고 차트번호 입력칸이 없다", async () => {
    await settle();

    const paper = screen.getByRole("form", { name: "처방전 지면" });
    expect(within(paper).getByText("0001")).toBeInTheDocument();
    expect(within(paper).getByText("홍길동")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "차트번호" })).toBeNull();
  });
});
