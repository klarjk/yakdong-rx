// 확장 자리 — 처방전 화면의 목록 판·등록 전 상태·빈 자리 장식, 상단 커스텀 단추의 막힘.
// 글자는 전부 가짜 서술이다(성공 조건 2: 확장 고유 글자를 시험에 적지 않는다).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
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
  list: { ext_id: "ext-a", title: "목록A", poll_seconds: 5 },
  actions: [{ ext_id: "ext-a", action_id: "act-a", label: "단추A", needs: "prescription" }],
  status: [],
  formula_source: null,
  place: null,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let slotsReply: unknown;
let saveBody: Record<string, unknown> | null;

beforeEach(() => {
  slotsReply = NO_EXT;
  saveBody = null;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/common/boot") return json({ notices: [] });
    if (path === "/api/ext/slots") return json(slotsReply);
    if (path === "/api/ext/ext-a/list") {
      return json({
        state: "ok",
        rows: [{ ref: "r1", title: "줄A", subtitle: "", badges: [], group: "" }],
        more: false,
        message: "",
      });
    }
    if (path === "/api/ext/ext-a/list/pick") {
      return json({ status: "new", chart_no: "0001", name: "홍길동", pick_id: "pick1", message: "" });
    }
    if (path === "/api/prescription/options") {
      return json({
        new_draft: NEW_DRAFT,
        kinds: [],
        caution_items: [],
        reference_items: [],
        liquid2_enabled: true,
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
    if (path.startsWith("/api/prescription/patient/")) {
      return json({ entries: [], total: 0, latest_date: null });
    }
    if (path === "/api/prescription" && request.method === "POST") {
      saveBody = (await request.json()) as Record<string, unknown>;
      return json({ blocking: ["막힘A"] }, 422);
    }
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
  const { default: PrescriptionPage } = await import("@/features/prescription/PrescriptionPage");
  const { ExtActions } = await import("./ExtActions");
  const { SessionProvider } = await import("@/app/session");
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <SessionProvider>
        <MemoryRouter initialEntries={["/prescription"]}>
          <ExtActions divider={false} />
          <PrescriptionPage />
        </MemoryRouter>
      </SessionProvider>
    </QueryClientProvider>,
  );
  await screen.findByRole("button", { name: "총물량 직접 입력" });
}

describe("확장이 없을 때", () => {
  it("목록 단추·커스텀 단추가 없고 빈 자리 장식이 있다", async () => {
    await renderPage();

    expect(screen.getByTestId("herb-filler")).toHaveAttribute("aria-hidden", "true");
    expect(screen.queryByText("목록A")).toBeNull();
    expect(screen.queryByRole("button", { name: "단추A" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "누구의 처방을 쓸까요?" })).toBeNull();
  });
});

describe("확장이 있을 때", () => {
  it("새 처방에서 목록 판이 열려 있고, 줄을 고르면 등록 전 상태로 저장 본문이 new_patient가 된다", async () => {
    slotsReply = WITH_EXT;
    const user = userEvent.setup();
    await renderPage();

    // 환자 없는 새 처방 — 목록 판이 보이고 장식은 없다
    expect(await screen.findByRole("heading", { name: "누구의 처방을 쓸까요?" })).toBeInTheDocument();
    expect(screen.queryByTestId("herb-filler")).toBeNull();

    await user.click(await screen.findByRole("button", { name: "줄A" }));

    // 목록 판은 늘 보이는 목록이라 줄을 골라도 닫히지 않는다. 등록 전 띠가 뜨고,
    // 차트번호는 입력칸이 아니라 글자, 이름만 입력칸이다.
    const band = (await screen.findAllByText(/등록 전/)).map((node) => node.closest('[role="status"]')).find(Boolean);
    expect(band).toBeTruthy();
    expect(screen.getByRole("heading", { name: "누구의 처방을 쓸까요?" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "차트번호" })).toBeNull();
    expect(screen.getAllByText("0001").length).toBeGreaterThan(0);
    expect(screen.getByRole("textbox", { name: "이름" })).toHaveValue("홍길동");

    await user.click(screen.getByRole("button", { name: "저장" }));

    await screen.findByText("막힘A");
    expect(saveBody).not.toBeNull();
    expect(saveBody!.new_patient).toEqual({ pick_id: "pick1", name: "홍길동" });
    expect(saveBody).not.toHaveProperty("patient_id");
  });

  it("환자가 없으면 저장 필요 단추가 막히고 이유가 보인다", async () => {
    slotsReply = WITH_EXT;
    await renderPage();

    const button = await screen.findByRole("button", { name: "단추A" });

    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(screen.getByText("환자를 고른 뒤 쓸 수 있습니다")).toBeInTheDocument();
  });
});
