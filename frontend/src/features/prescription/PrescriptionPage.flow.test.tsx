// 처방전 화면 통합 시험 — 가운데 열(과거 처방·결과 자리·저장·발행 단추)의 흐름.
// 서버는 경로별 가짜 응답으로 두고, 화면이 무엇을 언제 보내는지와 결과 자리에 무엇을 내는지를 본다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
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
const ROW_6 = { id: 6, date: "2026.9.8", formula_name: "새탕", unexported: true };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** 서버가 돌려주는 저장된 처방. 처방일·처방명은 확인 문장에서 쓴다. */
function prescription(id: number, unexported: boolean) {
  return {
    id,
    revision: 1,
    deleted: false,
    patient: PATIENT,
    patient_no: "0001",
    patient_name: "홍길동",
    name_changed: false,
    draft: { ...NEW_DRAFT, pres_date: "2026.10.4", formula_name: "저장탕" },
    imported_original: false,
    unexported,
  };
}

type Call = { method: string; path: string; search: URLSearchParams; body: unknown };
type Handler = (call: Call) => Response | Promise<Response>;

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let calls: Call[];
let routes: Record<string, Handler>;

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
  };
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const url = new URL(request.url);
    const text = await request.clone().text();
    const call: Call = {
      method: request.method,
      path: url.pathname,
      search: url.searchParams,
      body: text ? JSON.parse(text) : undefined,
    };
    calls.push(call);
    const handler = routes[`${call.method} ${call.path}`];
    return handler ? handler(call) : json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** 편집 상태는 모듈 변수에 남는다 — 시험마다 모듈을 새로 읽어 앞 시험의 편집을 버린다. */
async function renderPage(entry: string) {
  vi.resetModules();
  const { default: PrescriptionPage } = await import("./PrescriptionPage");
  const { SessionProvider } = await import("@/app/session");
  const { CompareProvider } = await import("@/features/compare/state");
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CompareProvider>
        <SessionProvider>
          <MemoryRouter initialEntries={[entry]}>
            <PrescriptionPage />
          </MemoryRouter>
        </SessionProvider>
      </CompareProvider>
    </QueryClientProvider>,
  );
  await screen.findByRole("textbox", { name: "처방명" });
  return userEvent.setup();
}

/** 환자 7의 새 처방 화면을 열고 과거 처방 목록이 뜰 때까지 기다린다. */
async function openPatientPage() {
  const user = await renderPage("/prescription?patient=7");
  await screen.findByRole("list", { name: "과거 처방 목록" });
  return user;
}

const resultArea = () => screen.getByTestId("result-area");
const nameBox = () => screen.getByRole("textbox", { name: "처방명" }) as HTMLInputElement;
const dateBox = () => screen.getByRole("textbox", { name: "처방일" }) as HTMLInputElement;

const SAVED = () => json({ prescription: prescription(11, true), saved_at: "2026-10-04T10:00:00" });

describe("과거 처방 줄 — 복사해 새 처방 쓰기", () => {
  it("줄을 누르면 복사 응답이 지면에 들어가고(처방일은 응답의 오늘 값), 저장하면 처방 번호 없는 새 처방으로 보낸다", async () => {
    routes["GET /api/prescription/5/copy"] = () =>
      json({ patient: PATIENT, draft: { ...NEW_DRAFT, pres_date: "2026.11.24", formula_name: "옛탕" } });
    routes["POST /api/prescription"] = SAVED;
    const user = await openPatientPage();

    await user.click(screen.getByRole("button", { name: "2026.9.1 옛탕 복사해 새 처방 쓰기" }));

    await waitFor(() => expect(nameBox()).toHaveValue("옛탕"));
    expect(dateBox()).toHaveValue("2026.11.24");
    expect(callsTo("GET", "/api/prescription/5/copy")).toHaveLength(1);
    expect(callsTo("GET", "/api/prescription/5/copy")[0]?.search.get("patient_id")).toBe("7");

    await user.click(screen.getByRole("button", { name: "저장" }));

    await waitFor(() => expect(callsTo("POST", "/api/prescription")).toHaveLength(1));
    const body = callsTo("POST", "/api/prescription")[0]!.body as Record<string, unknown>;
    expect(body.prescription_id).toBeNull();
    expect(body.patient_id).toBe(7);
    expect((body.draft as { formula_name: string }).formula_name).toBe("옛탕");
  });

  it("저장하지 않은 편집이 있으면 먼저 묻고, 돌아가기를 누르면 복사 요청을 보내지 않는다", async () => {
    const user = await openPatientPage();
    await user.type(nameBox(), "편집탕");

    await user.click(screen.getByRole("button", { name: "2026.9.1 옛탕 복사해 새 처방 쓰기" }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("저장하지 않은 편집이 있습니다")).toBeInTheDocument();
    expect(callsTo("GET", "/api/prescription/5/copy")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "돌아가기" }));

    expect(callsTo("GET", "/api/prescription/5/copy")).toHaveLength(0);
    expect(nameBox()).toHaveValue("편집탕");
  });

  it("복사가 404면 결과 자리에 서버 문구가 뜨고 지면의 편집은 그대로다", async () => {
    routes["GET /api/prescription/5/copy"] = () => json({ message: "그 처방은 이 환자의 것이 아닙니다." }, 404);
    const user = await openPatientPage();
    await user.type(nameBox(), "편집탕");

    await user.click(screen.getByRole("button", { name: "2026.9.1 옛탕 복사해 새 처방 쓰기" }));
    await user.click(await screen.findByRole("button", { name: "버리고 진행" }));

    expect(await within(resultArea()).findByText("그 처방은 이 환자의 것이 아닙니다.")).toBeInTheDocument();
    expect(nameBox()).toHaveValue("편집탕");
  });
});

describe("과거 처방 목록의 표시", () => {
  it("미발행 처방 줄에만 미발행 딱지가 붙는다", async () => {
    routes["GET /api/prescription/patient/7"] = () =>
      json({ entries: [ROW_5, ROW_6], total: 2, latest_date: "2026.9.8" });
    await openPatientPage();

    const published = screen.getByRole("button", { name: "2026.9.1 옛탕 복사해 새 처방 쓰기" });
    const unpublished = screen.getByRole("button", { name: "2026.9.8 새탕 복사해 새 처방 쓰기" });

    expect(within(unpublished).getByText("미발행")).toBeInTheDocument();
    expect(within(published).queryByText("미발행")).toBeNull();
  });

  it("환자가 없으면 이력 안내를 보이고, 삭제한 처방 링크는 그래도 있다", async () => {
    await renderPage("/prescription");

    expect(screen.getByText("환자를 지정하면 이력이 나타납니다")).toBeInTheDocument();
    const link = screen.getByRole("link", { name: "삭제한 처방" });
    expect(link).toHaveAttribute("href", "/prescription/deleted");
    expect(link).toHaveAttribute("tabindex", "-1");
  });

  it("과거 처방이 0건이면 첫 처방이라는 안내를 보인다", async () => {
    routes["GET /api/prescription/patient/7"] = () => json({ entries: [], total: 0, latest_date: null });
    await renderPage("/prescription?patient=7");

    expect(
      await screen.findByText("이 환자의 과거 처방이 없습니다 — 지금 쓰는 것이 첫 처방입니다"),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "삭제한 처방" })).toBeInTheDocument();
  });
});

describe("과거 처방 줄의 삭제", () => {
  it("삭제를 누르면 바로 지우지 않고 결과 자리에 묻고, 삭제합니다를 눌러야 환자 번호와 함께 보낸다", async () => {
    routes["POST /api/prescription/5/delete"] = () => json({ message: "ok" });
    const user = await openPatientPage();

    await user.click(screen.getByRole("button", { name: "2026.9.1 옛탕 삭제" }));

    expect(await within(resultArea()).findByText("이 처방을 삭제할까요? — 아직 지우지 않았습니다")).toBeInTheDocument();
    expect(callsTo("POST", "/api/prescription/5/delete")).toHaveLength(0);
    expect(screen.queryByRole("dialog")).toBeNull();

    await user.click(within(resultArea()).getByRole("button", { name: "삭제합니다" }));

    expect(await within(resultArea()).findByText("삭제했습니다")).toBeInTheDocument();
    expect(callsTo("POST", "/api/prescription/5/delete")).toHaveLength(1);
    expect(callsTo("POST", "/api/prescription/5/delete")[0]?.body).toEqual({ patient_id: 7 });
  });
});

describe("저장", () => {
  it("409면 대화상자 없이 결과 자리에 사유와 확인 단추를 내고, 확인하면 confirm_warnings true로 다시 보낸다", async () => {
    let n = 0;
    routes["POST /api/prescription"] = () => (++n === 1 ? json({ warnings: ["경고 하나"] }, 409) : SAVED());
    const user = await openPatientPage();
    await user.type(nameBox(), "저장탕");

    await user.click(screen.getByRole("button", { name: "저장" }));

    const area = resultArea();
    expect(await within(area).findByText("확인이 필요합니다 — 아직 저장하지 않았습니다")).toBeInTheDocument();
    expect(within(area).getByText("경고 하나")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect((callsTo("POST", "/api/prescription")[0]!.body as { confirm_warnings: boolean }).confirm_warnings).toBe(false);

    await user.click(within(area).getByRole("button", { name: "확인하고 저장" }));

    expect(await within(resultArea()).findByText("저장했습니다")).toBeInTheDocument();
    expect(callsTo("POST", "/api/prescription")).toHaveLength(2);
    expect((callsTo("POST", "/api/prescription")[1]!.body as { confirm_warnings: boolean }).confirm_warnings).toBe(true);
  });

  it("확인을 띄운 뒤 지면을 고치고 확인하고 저장을 누르면 확인 없이 다시 보낸다 — 새로 생긴 경고가 확인 없이 지나가지 않게", async () => {
    routes["POST /api/prescription"] = () => json({ warnings: ["경고 하나"] }, 409);
    const user = await openPatientPage();
    await user.type(nameBox(), "저장탕");
    await user.click(screen.getByRole("button", { name: "저장" }));
    await within(resultArea()).findByText("경고 하나");

    await user.type(nameBox(), "가감");
    await user.click(within(resultArea()).getByRole("button", { name: "확인하고 저장" }));

    await waitFor(() => expect(callsTo("POST", "/api/prescription")).toHaveLength(2));
    const second = callsTo("POST", "/api/prescription")[1]!.body as { confirm_warnings: boolean; draft: { formula_name: string } };
    expect(second.draft.formula_name).toBe("저장탕가감");
    expect(second.confirm_warnings).toBe(false);
  });

  it("422면 대화상자 없이 결과 자리에 저장하지 않았다는 말과 막은 사유를 낸다", async () => {
    routes["POST /api/prescription"] = () => json({ blocking: ["약재가 없습니다."], warnings: [] }, 422);
    const user = await openPatientPage();

    await user.click(screen.getByRole("button", { name: "저장" }));

    const area = resultArea();
    expect(await within(area).findByText("저장하지 않았습니다")).toBeInTheDocument();
    expect(within(area).getByText("약재가 없습니다.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("저장하면 아직 발행 안 됨 표시가 보인다", async () => {
    routes["POST /api/prescription"] = SAVED;
    const user = await openPatientPage();
    expect(screen.queryByText("아직 발행 안 됨")).toBeNull();

    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(await screen.findByText("아직 발행 안 됨")).toBeInTheDocument();
  });
});

describe("Ctrl+S", () => {
  it.each([
    ["Ctrl", { ctrlKey: true }],
    ["Meta", { metaKey: true }],
  ])("%s+S가 환자 있는 화면에서 저장 요청을 보낸다", async (_name, modifier) => {
    routes["POST /api/prescription"] = SAVED;
    await openPatientPage();

    fireEvent.keyDown(window, { code: "KeyS", ...modifier });

    await waitFor(() => expect(callsTo("POST", "/api/prescription")).toHaveLength(1));
  });

  it("환자가 없으면 저장 요청을 보내지 않는다", async () => {
    await renderPage("/prescription");

    fireEvent.keyDown(window, { code: "KeyS", ctrlKey: true });
    await new Promise((resolve) => setTimeout(resolve, 50));

    expect(callsTo("POST", "/api/prescription")).toHaveLength(0);
  });
});

describe("발행", () => {
  const EXPORTED = { file_name: "가짜파일.xlsx", warnings: [], missing_highlights: 0 };

  it("저장 전·편집 중에는 발행이 꺼져 있고 저장한 뒤 발행할 수 있다는 말이 보인다", async () => {
    const user = await openPatientPage();

    expect(screen.getByRole("button", { name: "발행" })).toBeDisabled();
    expect(within(resultArea()).getByText("저장한 뒤 발행할 수 있습니다.")).toBeInTheDocument();

    await user.type(nameBox(), "고침");

    expect(screen.getByRole("button", { name: "발행" })).toBeDisabled();
  });

  it("저장된 처방을 편집하면 발행이 다시 꺼진다", async () => {
    routes["GET /api/prescription/3"] = () => json(prescription(3, true));
    const user = await renderPage("/prescription?id=3");
    await waitFor(() => expect(nameBox()).toHaveValue("저장탕"));
    expect(screen.getByRole("button", { name: "발행" })).toBeEnabled();

    await user.type(nameBox(), "고침");

    expect(screen.getByRole("button", { name: "발행" })).toBeDisabled();
  });

  it("발행을 누르면 바로 보내지 않고 묻고, 발행합니다를 눌러야 보낸다. 미발행 처방은 발행했습니다로 알리고 표시가 사라진다", async () => {
    let unexported = true;
    routes["GET /api/prescription/3"] = () => json(prescription(3, unexported));
    routes["POST /api/prescription/3/export"] = () => {
      unexported = false;
      return json(EXPORTED);
    };
    const user = await renderPage("/prescription?id=3");
    expect(await screen.findByText("아직 발행 안 됨")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "발행" }));

    const area = resultArea();
    expect(await within(area).findByText("이 처방을 발행할까요? — 아직 발행하지 않았습니다")).toBeInTheDocument();
    expect(within(area).getByText("2026.10.4 저장탕")).toBeInTheDocument();
    expect(callsTo("POST", "/api/prescription/3/export")).toHaveLength(0);

    await user.click(within(area).getByRole("button", { name: "발행합니다" }));

    expect(await within(resultArea()).findByText("발행했습니다 — 가짜파일.xlsx")).toBeInTheDocument();
    expect(callsTo("POST", "/api/prescription/3/export")).toHaveLength(1);
    await waitFor(() => expect(screen.queryByText("아직 발행 안 됨")).toBeNull());
  });

  it("이미 발행한 처방은 다시 발행했습니다로 알린다", async () => {
    routes["GET /api/prescription/3"] = () => json(prescription(3, false));
    routes["POST /api/prescription/3/export"] = () => json(EXPORTED);
    const user = await renderPage("/prescription?id=3");
    await waitFor(() => expect(nameBox()).toHaveValue("저장탕"));

    await user.click(screen.getByRole("button", { name: "발행" }));
    await user.click(await within(resultArea()).findByRole("button", { name: "발행합니다" }));

    expect(await within(resultArea()).findByText("다시 발행했습니다 — 가짜파일.xlsx")).toBeInTheDocument();
  });
});

describe("결과 자리의 위치", () => {
  it("DOM 순서에서 저장·발행 단추보다 앞에 있다", async () => {
    await openPatientPage();

    const area = resultArea();
    const save = screen.getByRole("button", { name: "저장" });
    const publish = screen.getByRole("button", { name: "발행" });

    expect(area.compareDocumentPosition(save) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(area.compareDocumentPosition(publish) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("오늘 처방을 복사한 초안 — 처방이 필요한 확장 단추의 대상(ADR-004 결정 17-1)", () => {
  const ROW_TODAY = { id: 5, date: "2026.11.24", formula_name: "오늘탕", unexported: false };
  const TODAY_COPY = () => json({ patient: PATIENT, draft: { ...NEW_DRAFT, pres_date: "2026.11.24", formula_name: "오늘탕" } });
  const WITH_ACTION = {
    ...EMPTY_SLOTS,
    actions: [{ ext_id: "ext-a", action_id: "act-a", label: "단추A", needs: "prescription" }],
  };
  const extButton = () => screen.getByRole("button", { name: "단추A" });

  beforeEach(() => {
    routes["GET /api/ext/slots"] = () => json(WITH_ACTION);
  });

  it("편집 없이 오늘 처방을 복사하면 단추가 서고, 누르면 원본 처방 번호로 확장을 부른다", async () => {
    routes["GET /api/prescription/patient/7"] = () => json({ entries: [ROW_TODAY], total: 1, latest_date: "2026.11.24" });
    routes["GET /api/prescription/5/copy"] = TODAY_COPY;
    const user = await openPatientPage();
    await screen.findByRole("button", { name: "단추A" });
    expect(extButton()).toHaveAttribute("aria-disabled", "true");

    await user.click(screen.getByRole("button", { name: "2026.11.24 오늘탕 복사해 새 처방 쓰기" }));

    await waitFor(() => expect(nameBox()).toHaveValue("오늘탕"));
    await waitFor(() => expect(extButton()).not.toHaveAttribute("aria-disabled"));
    await user.click(extButton());
    const step = "/api/ext/ext-a/actions/act-a/step";
    await waitFor(() => expect(callsTo("POST", step)).toHaveLength(1));
    const body = callsTo("POST", step)[0]!.body as Record<string, unknown>;
    expect(body.prescription_id).toBe(5);
    expect(body.patient_id).toBe(7);
  });

  it("복사한 뒤 한 글자라도 고치면 다시 막힌다", async () => {
    routes["GET /api/prescription/patient/7"] = () => json({ entries: [ROW_TODAY], total: 1, latest_date: "2026.11.24" });
    routes["GET /api/prescription/5/copy"] = TODAY_COPY;
    const user = await openPatientPage();
    await user.click(await screen.findByRole("button", { name: "2026.11.24 오늘탕 복사해 새 처방 쓰기" }));
    await waitFor(() => expect(extButton()).not.toHaveAttribute("aria-disabled"));

    await user.type(nameBox(), "가");

    await waitFor(() => expect(extButton()).toHaveAttribute("aria-disabled", "true"));
    expect(extButton()).toHaveAccessibleDescription("저장한 뒤 쓸 수 있습니다");
  });

  it("오늘이 아닌 처방을 복사하면 편집이 없어도 막힌다", async () => {
    routes["GET /api/prescription/5/copy"] = TODAY_COPY; // 원본 줄은 2026.9.1, 복사 초안은 서버의 오늘
    const user = await openPatientPage();

    await user.click(screen.getByRole("button", { name: "2026.9.1 옛탕 복사해 새 처방 쓰기" }));

    await waitFor(() => expect(nameBox()).toHaveValue("오늘탕"));
    expect(extButton()).toHaveAttribute("aria-disabled", "true");
    expect(extButton()).toHaveAccessibleDescription("저장한 뒤 쓸 수 있습니다");
  });
});
