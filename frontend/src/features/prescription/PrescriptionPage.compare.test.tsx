// 비교 탭에서 온 얹기를 처방전 화면이 받는 길(ADR-005 결정 4)과, 목록 줄의 [비교] 단추(결정 1).
// 비교 탭 자리는 대역이다 — 대기 얹기를 맡기고 처방전 화면으로 돌아오는 단추만 둔다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Link, Route, Routes, useNavigate } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ComparePick, PendingApply } from "@/features/compare/state";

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
const PATIENT = { id: 7, chart_no: "0001", name: "홍길동" };
const EMPTY_SLOTS = { list: null, actions: [], status: [], formula_source: null, place: null };
const ROW_5 = { id: 5, date: "2026.9.1", formula_name: "옛탕", unexported: false };

const APPLIED_USER = {
  formula_name: "내서식탕",
  formula_source: null,
  chub_count: "10",
  dose_cc: null,
  po_count: null,
  don_to_gram: null,
  caution_tags: null,
  items: [{ herb_name: "감초", processing: "", don: "2" }],
};
// 과거 처방 읽기 경로 — 첩수·용량 같은 칸은 싣지 않는다(결정 4-4)
const APPLIED_PAST = {
  formula_name: "옛탕",
  formula_source: "가상출전",
  chub_count: null,
  dose_cc: null,
  po_count: null,
  don_to_gram: null,
  caution_tags: null,
  items: [
    { herb_name: "황기", processing: "", don: "3" },
    { herb_name: "당귀", processing: "", don: "1.5" },
  ],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

type Call = { method: string; path: string; search: URLSearchParams };
const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let calls: Call[];
let routes: Record<string, () => Response>;
const callsTo = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path);

beforeEach(() => {
  calls = [];
  routes = {
    "GET /api/common/boot": () => json({ notices: [] }),
    "GET /api/ext/slots": () => json(EMPTY_SLOTS),
    "GET /api/prescription/options": () =>
      json({ new_draft: NEW_DRAFT, kinds: [], caution_items: [], reference_items: [], liquid2_enabled: true, payment_print: true, mono_print: false }),
    "POST /api/prescription/preview": () =>
      json({
        grams: [],
        don_sum: null,
        total_herb_g: "0",
        total_liquid_cc_1: "",
        total_liquid_cc_2: "",
        liquid_exact: null,
        warnings: [],
        tidy: { pres_date: null, payment_amount: null },
      }),
    "GET /api/patients/7": () => json(PATIENT),
    "GET /api/prescription/patient/7": () => json({ entries: [ROW_5], total: 1, latest_date: "2026.9.1" }),
    "GET /api/formula/search": () => json({ candidates: [], unavailable: [] }),
    "GET /api/formula/user/3": () => json(APPLIED_USER),
    "GET /api/prescription/5/applied": () => json(APPLIED_PAST),
    "GET /api/prescription/5/copy": () =>
      json({ patient: PATIENT, draft: { ...NEW_DRAFT, pres_date: "2026.11.24", formula_name: "옛탕" } }),
  };
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const url = new URL(request.url);
    const call = { method: request.method, path: url.pathname, search: url.searchParams };
    calls.push(call);
    const handler = routes[`${call.method} ${call.path}`];
    return handler ? handler() : json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/**
 * 처방전 화면과 비교 탭 대역을 한 모듈 판 안에 둔다 — 처방전 화면을 떠났다 돌아와도 편집 상태가 이어진다.
 * 화면 안 링크 「다른 화면」으로 떠나고, 대역의 단추가 대기 얹기를 맡기고 돌아온다.
 */
async function renderApp(entry: string, pending: PendingApply) {
  vi.resetModules();
  const { default: PrescriptionPage } = await import("./PrescriptionPage");
  const { SessionProvider } = await import("@/app/session");
  const { CompareProvider, useCompare } = await import("@/features/compare/state");

  function CompareStub() {
    const { requestApply } = useCompare();
    const navigate = useNavigate();
    return (
      <button
        onClick={() => {
          requestApply(pending);
          void navigate("/prescription");
        }}
      >
        대역 얹기
      </button>
    );
  }
  function PicksProbe() {
    const { picks } = useCompare();
    return <output data-testid="picks">{picks.map((p: ComparePick) => `${p.kind}-${"id" in p ? p.id : p.ref}`).join(",")}</output>;
  }
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CompareProvider>
        <SessionProvider>
          <MemoryRouter initialEntries={[entry]}>
            <PicksProbe />
            <Link to="/other">다른 화면</Link>
            <Routes>
              <Route path="/prescription" element={<PrescriptionPage />} />
              <Route path="/other" element={<CompareStub />} />
            </Routes>
          </MemoryRouter>
        </SessionProvider>
      </CompareProvider>
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

const nameBox = () => screen.getByRole("textbox", { name: "처방명" }) as HTMLInputElement;
const chubBox = () => screen.getByLabelText("첩수") as HTMLInputElement;
const settle = () => new Promise((resolve) => setTimeout(resolve, 150));

describe("비교 탭에서 온 얹기", () => {
  it("내 서식은 화면이 열릴 때 한 번 얹히고 다시 그려도 되풀이하지 않는다", async () => {
    const user = await renderApp("/other", { pick: { kind: "user", id: 3 }, applyAs: null });

    await user.click(screen.getByRole("button", { name: "대역 얹기" }));

    await waitFor(() => expect(nameBox()).toHaveValue("내서식탕"));
    expect(screen.getByLabelText("약재 1 이름")).toHaveValue("감초");
    expect(chubBox()).toHaveValue("10");
    await settle();
    expect(callsTo("GET", "/api/formula/user/3")).toHaveLength(1);
  });

  it("과거 처방 apply_as formula는 처방명·약재만 얹고 지금 첩수와 메모는 그대로 둔다", async () => {
    const user = await renderApp("/prescription", { pick: { kind: "prescription", id: 5 }, applyAs: "formula" });
    await screen.findByRole("textbox", { name: "처방명" });
    await user.type(chubBox(), "7");
    await user.type(screen.getByLabelText("메모"), "지금 메모");
    await user.click(screen.getByRole("link", { name: "다른 화면" }));
    await user.click(screen.getByRole("button", { name: "대역 얹기" }));
    await user.click(await screen.findByRole("button", { name: "버리고 진행" }));

    await waitFor(() => expect(nameBox()).toHaveValue("옛탕"));
    expect(screen.getByLabelText("약재 1 이름")).toHaveValue("황기");
    expect(screen.getByLabelText("약재 2 이름")).toHaveValue("당귀");
    expect(chubBox()).toHaveValue("7");
    expect(screen.getByLabelText("메모")).toHaveValue("지금 메모");
    expect(callsTo("GET", "/api/prescription/5/applied")).toHaveLength(1);
    expect(callsTo("GET", "/api/prescription/5/copy")).toHaveLength(0);
  });

  it("과거 처방 apply_as copy는 복사 경로로 같은 환자의 새 처방을 쓴다", async () => {
    const user = await renderApp("/prescription?patient=7", { pick: { kind: "prescription", id: 5 }, applyAs: "copy" });
    await screen.findByRole("list", { name: "과거 처방 목록" });
    await user.click(screen.getByRole("link", { name: "다른 화면" }));

    await user.click(screen.getByRole("button", { name: "대역 얹기" }));

    await waitFor(() => expect(nameBox()).toHaveValue("옛탕"));
    expect(callsTo("GET", "/api/prescription/5/copy")).toHaveLength(1);
    expect(callsTo("GET", "/api/prescription/5/copy")[0]?.search.get("patient_id")).toBe("7");
    expect(callsTo("GET", "/api/prescription/5/applied")).toHaveLength(0);
  });

  it("저장 안 한 편집이 있으면 묻고, 돌아가기면 편집 그대로이며 요청도 다시 묻기도 없다", async () => {
    const user = await renderApp("/prescription", { pick: { kind: "user", id: 3 }, applyAs: null });
    await screen.findByRole("textbox", { name: "처방명" });
    await user.type(nameBox(), "편집탕");
    await user.click(screen.getByRole("link", { name: "다른 화면" }));

    await user.click(screen.getByRole("button", { name: "대역 얹기" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("저장하지 않은 편집이 있습니다")).toBeInTheDocument();
    expect(callsTo("GET", "/api/formula/user/3")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "돌아가기" }));
    await settle();

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(nameBox()).toHaveValue("편집탕");
    expect(callsTo("GET", "/api/formula/user/3")).toHaveLength(0);
  });

  it("저장 안 한 편집이 있어도 [버리고 진행]을 누르면 그 서식이 얹힌다", async () => {
    const user = await renderApp("/prescription", { pick: { kind: "user", id: 3 }, applyAs: null });
    await screen.findByRole("textbox", { name: "처방명" });
    await user.type(nameBox(), "편집탕");
    await user.click(screen.getByRole("link", { name: "다른 화면" }));
    await user.click(screen.getByRole("button", { name: "대역 얹기" }));

    await user.click(await screen.findByRole("button", { name: "버리고 진행" }));

    await waitFor(() => expect(nameBox()).toHaveValue("내서식탕"));
  });

  it("얹기 요청이 실패하면 결과 자리에 알리고 편집은 그대로다", async () => {
    routes["GET /api/formula/user/3"] = () => json({ message: "없음" }, 404);
    const user = await renderApp("/other", { pick: { kind: "user", id: 3 }, applyAs: null });

    await user.click(screen.getByRole("button", { name: "대역 얹기" }));

    expect(await screen.findByText("서식을 찾지 못했습니다. 다시 찾아 주세요.")).toBeInTheDocument();
    expect(nameBox()).toHaveValue("");
  });
});

describe("목록 줄의 [비교] 단추", () => {
  it("과거 처방 줄에서 담으면 눌린 상태가 되고, 줄의 복사는 일어나지 않는다", async () => {
    const user = await renderApp("/prescription?patient=7", { pick: { kind: "user", id: 3 }, applyAs: null });
    await screen.findByRole("list", { name: "과거 처방 목록" });

    await user.click(await screen.findByRole("button", { name: "2026.9.1 옛탕 비교에 담기" }));

    const pressed = await screen.findByRole("button", { name: "2026.9.1 옛탕 비교에서 빼기" });
    expect(pressed).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("picks")).toHaveTextContent("prescription-5");
    expect(callsTo("GET", "/api/prescription/5/copy")).toHaveLength(0);
    expect(nameBox()).toHaveValue("");
  });

  it("서식 찾기 줄에서 담으면 같은 목록에 쌓이고, 줄의 얹기는 일어나지 않는다", async () => {
    routes["GET /api/formula/search"] = () =>
      json({ candidates: [{ origin: "user", id: 3, formula_name: "가짜탕", formula_source: null }], unavailable: [] });
    const user = await renderApp("/prescription?patient=7", { pick: { kind: "user", id: 3 }, applyAs: null });
    await screen.findByRole("list", { name: "과거 처방 목록" });
    await user.click(await screen.findByRole("button", { name: "2026.9.1 옛탕 비교에 담기" }));
    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");

    await user.click(await screen.findByRole("button", { name: "가짜탕 비교에 담기" }));

    expect(screen.getByRole("button", { name: "가짜탕 비교에서 빼기" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByTestId("picks")).toHaveTextContent("prescription-5,user-3");
    expect(callsTo("GET", "/api/formula/user/3")).toHaveLength(0);
    expect(nameBox()).toHaveValue("");

    await user.click(screen.getByRole("button", { name: "가짜탕 비교에서 빼기" }));

    expect(screen.getByTestId("picks")).toHaveTextContent(/^prescription-5$/);
  });
});
