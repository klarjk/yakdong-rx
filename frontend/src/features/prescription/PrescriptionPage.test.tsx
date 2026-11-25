// 처방전 화면 — ADR-002 3-4의 화면 테스트 둘. 자동 → 직접 입력 전환에서
// ① 입력칸 값 = 현재 판 미리보기 응답의 폼 복귀 문자열(표시 문자열이 아니다)
// ② 입력 직후 전환해도 옛 판 응답이 들어가지 않는다.
// 그리고 ADR-004 결정 17-3 — 처방일·금액은 칸을 벗어나면 서버의 정리 문자열로 바뀌되, 편집으로 세지 않는다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/** 미리보기 응답은 보낸 첩수에 따라 달라진다 — 어느 판의 응답이 들어갔는지 값으로 가린다. */
function previewFor(chub: string, tidy: { pres_date: string | null; payment_amount: string | null }) {
  return {
    grams: [],
    don_sum: null,
    total_herb_g: "0",
    total_liquid_cc_1: `표시${chub}`,
    total_liquid_cc_2: `표시2-${chub}`,
    liquid_exact: [`정확${chub}.375`, `정확2-${chub}.125`],
    warnings: [],
    tidy,
  };
}

/** 서버의 정리 흉내 — 이 두 입력만 정리하고 나머지는 null(바꾸지 않음). */
function tidyFor(body: { pres_date?: string; payment_amount?: string }) {
  return {
    pres_date: body.pres_date === "260820" ? "2026.8.20" : null,
    payment_amount: body.payment_amount === "550000" ? "550,000" : null,
  };
}

/** 손으로 풀어 주는 응답 대기 — 응답 도착 순서를 시험이 정한다. */
function gate() {
  let open!: () => void;
  const promise = new Promise<void>((resolve) => {
    open = resolve;
  });
  return { promise, open };
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let liquid2Enabled = true;
let previewGate: ReturnType<typeof gate> | null = null;
let saveGate: ReturnType<typeof gate> | null = null;
let previewAnswered = 0;

/** 저장 응답 — 서버가 정리해 돌려주는 처방일을 싣는다(저장한 뒤 열면 돌아올 값). */
const SAVED = {
  prescription: {
    id: 11,
    revision: 1,
    deleted: false,
    patient: { id: 7, chart_no: "0001", name: "홍길동" },
    patient_no: "0001",
    patient_name: "홍길동",
    name_changed: false,
    draft: { ...NEW_DRAFT, pres_date: "2026.8.20" },
    imported_original: false,
    unexported: true,
  },
  saved_at: "10:30",
};

beforeEach(() => {
  liquid2Enabled = true;
  previewGate = null;
  saveGate = null;
  previewAnswered = 0;
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/common/boot") return json({ notices: [] });
    if (path === "/api/prescription/options") {
      return json({
        new_draft: NEW_DRAFT,
        kinds: [],
        caution_items: [],
        reference_items: [],
        liquid2_enabled: liquid2Enabled,
      });
    }
    if (path === "/api/prescription/preview") {
      const body = (await request.json()) as { chub_count?: string; pres_date?: string; payment_amount?: string };
      if (previewGate) await previewGate.promise;
      previewAnswered += 1;
      return json(previewFor(body.chub_count ?? "", tidyFor(body)));
    }
    if (path === "/api/patients/7") return json({ id: 7, chart_no: "0001", name: "홍길동" });
    if (path === "/api/prescription/patient/7") return json({ entries: [], total: 0, latest_date: null });
    if (path === "/api/prescription" && request.method === "POST") {
      if (saveGate) await saveGate.promise;
      return json(SAVED);
    }
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** 상단 편집 상태 띠가 보게 될 값을 글자로 내보인다. */
function statusProbe(useEditStatus: () => { status: { kind: string } }) {
  return function StatusProbe() {
    return <output data-testid="edit-status">{useEditStatus().status.kind}</output>;
  };
}

async function renderPage(entry = "/") {
  // 편집 상태는 모듈 변수에 보관된다 — 테스트마다 모듈을 새로 읽어 앞 테스트의 편집을 버린다.
  // 세션 문맥도 같은 모듈 판에서 가져와야 화면이 그 문맥을 찾는다.
  vi.resetModules();
  const { default: PrescriptionPage } = await import("./PrescriptionPage");
  const { SessionProvider, useEditStatus } = await import("@/app/session");
  const { CompareProvider } = await import("@/features/compare/state");
  const StatusProbe = statusProbe(useEditStatus);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <CompareProvider>
        <SessionProvider>
          <MemoryRouter initialEntries={[entry]}>
            <StatusProbe />
            <PrescriptionPage />
          </MemoryRouter>
        </SessionProvider>
      </CompareProvider>
    </QueryClientProvider>,
  );
  return screen.findByRole("button", { name: "총물량 직접 입력" });
}

const liquid1 = () => screen.getByLabelText("총물량 첫 줄 cc");

function previewCalls(): number {
  return fetchMock.mock.calls.filter(([r]) => new URL(r.url).pathname === "/api/prescription/preview")
    .length;
}

describe("총물량 자동 → 직접 입력", () => {
  it("입력칸 값은 현재 판 미리보기 응답의 폼 복귀 문자열이다", async () => {
    const user = userEvent.setup();
    const manualButton = await renderPage();
    await user.type(screen.getByLabelText("첩수"), "2");
    await waitFor(() => expect(liquid1()).toHaveTextContent(/^표시2$/));

    await user.click(manualButton);

    await waitFor(() => expect(screen.getByLabelText("총물량 첫 줄 cc")).toHaveValue("정확2.375"));
    expect(screen.getByLabelText("총물량 둘째 줄 cc")).toHaveValue("정확2-2.125");
  });

  it("입력 직후 전환해도 옛 판 응답이 들어가지 않는다", async () => {
    const user = userEvent.setup();
    const manualButton = await renderPage();
    await user.type(screen.getByLabelText("첩수"), "2");
    await waitFor(() => expect(liquid1()).toHaveTextContent(/^표시2$/));
    const before = previewCalls();

    // 기다림 시간(300ms) 안에 바로 누른다 — 화면에는 아직 옛 판(첩수 2)의 응답만 있다.
    await user.type(screen.getByLabelText("첩수"), "5");
    await user.click(manualButton);

    await waitFor(() => expect(screen.getByLabelText("총물량 첫 줄 cc")).toHaveValue("정확25.375"));
    expect(screen.getByLabelText("총물량 둘째 줄 cc")).toHaveValue("정확2-25.125");
    await waitFor(() => expect(previewCalls()).toBeGreaterThan(before));
  });
});

describe("엑셀에서 가져온 처방 경고 띠", () => {
  /** `?id=5`로 저장된 처방을 연다 — 열기 응답의 imported_original만 시험마다 다르다. */
  function serveOpened(importedOriginal: boolean) {
    const base = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request: Request) => {
      if (new URL(request.url).pathname === "/api/prescription/5") {
        return json({
          id: 5,
          revision: 1,
          deleted: false,
          patient: { id: 1, chart_no: "0001", name: "홍길동" },
          patient_no: "0001",
          patient_name: "홍길동",
          name_changed: false,
          draft: { ...NEW_DRAFT, formula_name: "가미소요산" },
          imported_original: importedOriginal,
        });
      }
      return base(request);
    });
  }

  it("열기 응답의 imported_original이 true면 띠를 보인다", async () => {
    serveOpened(true);

    await renderPage("/?id=5");

    expect(await screen.findByText(/엑셀에서 가져온 처방입니다/)).toBeInTheDocument();
  });

  it("false면 띠가 없다", async () => {
    serveOpened(false);

    await renderPage("/?id=5");

    // 처방이 열린 뒤(처방명이 채워진 뒤)에도 띠가 없다.
    await waitFor(() => expect(screen.getByLabelText("처방명")).toHaveValue("가미소요산"));
    expect(screen.queryByText(/엑셀에서 가져온 처방입니다/)).not.toBeInTheDocument();
  });

  it("새 처방에는 띠가 없다", async () => {
    await renderPage();

    expect(screen.queryByText(/엑셀에서 가져온 처방입니다/)).not.toBeInTheDocument();
  });
});

describe("총물량 둘째 식을 끈 설정", () => {
  it("자동·직접 입력 어느 쪽에서도 둘째 줄을 값·단위째 숨긴다", async () => {
    // Arrange
    liquid2Enabled = false;
    const user = userEvent.setup();
    const manualButton = await renderPage();

    // Act — 자동
    await user.type(screen.getByLabelText("첩수"), "2");
    await waitFor(() => expect(liquid1()).toHaveTextContent(/^표시2$/));

    // Assert — 자동
    expect(screen.queryByLabelText("총물량 둘째 줄 cc")).toBeNull();
    expect(screen.queryByText(/표시2-2/)).toBeNull();

    // Act — 직접 입력
    await user.click(manualButton);

    // Assert — 직접 입력
    await waitFor(() => expect(screen.getByLabelText("총물량 첫 줄 cc")).toHaveValue("정확2.375"));
    expect(screen.queryByLabelText("총물량 둘째 줄 cc")).toBeNull();
    expect(screen.queryByText(/표시2-2/)).toBeNull();
  });
});

describe("처방일·금액 정리(ADR-004 결정 17-3)", () => {
  /** 환자 7번의 새 처방을 열고 [저장]이 풀릴 때까지 기다린다. */
  async function openWithPatient() {
    const user = userEvent.setup();
    await renderPage("/?patient=7");
    await waitFor(() => expect(screen.getByRole("button", { name: "저장" })).toBeEnabled());
    return user;
  }
  const settle = () => new Promise((resolve) => setTimeout(resolve, 60));
  const status = () => screen.getByTestId("edit-status");

  it("처방일을 치고 칸을 벗어나면 서버의 정리 문자열로 바뀐다", async () => {
    const user = userEvent.setup();
    await renderPage();
    const date = screen.getByLabelText("처방일");
    await user.clear(date);
    await user.type(date, "260820");

    await user.tab();

    await waitFor(() => expect(date).toHaveValue("2026.8.20"));
  });

  it("치는 동안(포커스가 칸에 있는 동안)에는 정리 응답이 와도 바뀌지 않는다", async () => {
    const user = userEvent.setup();
    await renderPage();
    const date = screen.getByLabelText("처방일");
    await user.clear(date);
    await user.type(date, "260820");

    await waitFor(() => expect(previewAnswered).toBeGreaterThan(0));
    await settle();

    expect(date).toHaveFocus();
    expect(date).toHaveValue("260820");
  });

  it("벗어난 뒤 응답이 오기 전에 칸에 다시 들어와 치면 응답이 덮지 않는다", async () => {
    const user = userEvent.setup();
    await renderPage();
    const date = screen.getByLabelText("처방일");
    previewGate = gate();
    await user.clear(date);
    await user.type(date, "260820");
    await user.tab();

    await user.click(date);
    previewGate.open();
    await waitFor(() => expect(previewAnswered).toBeGreaterThan(0));
    await settle();

    expect(date).toHaveValue("260820");
  });

  it("정리 응답이 오기 전에 그 칸을 다시 고쳤으면 옛 정리가 덮지 않는다", async () => {
    const user = userEvent.setup();
    await renderPage();
    const date = screen.getByLabelText("처방일");
    previewGate = gate();
    await user.clear(date);
    await user.type(date, "260820");
    await user.tab();

    fireEvent.change(date, { target: { value: "260821" } });
    previewGate.open();
    await waitFor(() => expect(previewAnswered).toBeGreaterThan(0));
    await settle();

    expect(date).toHaveValue("260821");
  });

  it("금액 550000은 550,000으로 정리된다", async () => {
    const user = userEvent.setup();
    await renderPage();
    const amount = screen.getByLabelText("금액");
    await user.type(amount, "550000");

    await user.tab();

    await waitFor(() => expect(amount).toHaveValue("550,000"));
  });

  it("정리 문자열이 null이면 친 그대로 둔다", async () => {
    const user = userEvent.setup();
    await renderPage();
    const amount = screen.getByLabelText("금액");
    await user.type(amount, "12");
    const before = previewAnswered;

    await user.tab();
    await waitFor(() => expect(previewAnswered).toBeGreaterThan(before));
    await settle();

    expect(amount).toHaveValue("12");
  });

  describe.each([
    ["미리보기 응답이 먼저", "preview-first"],
    ["저장 응답이 먼저", "save-first"],
  ] as const)("칸 벗어나기와 [저장]이 겹칠 때 — %s", (_label, order) => {
    it("저장 후 바뀐 내용이 있다는 안내가 없고 편집 상태가 저장됨으로 남는다", async () => {
      // Arrange — 환자를 정하고 처방일을 쳤다. 응답은 둘 다 붙잡아 둔다.
      const user = await openWithPatient();
      const date = screen.getByLabelText("처방일");
      await user.clear(date);
      previewGate = gate();
      saveGate = gate();
      const previews = previewGate;
      const saves = saveGate;
      await user.type(date, "260820");

      // Act — 저장 단추를 누르면 칸 벗어나기(정리 요청)와 저장 요청이 연달아 나간다.
      await user.click(screen.getByRole("button", { name: "저장" }));
      const first = order === "preview-first" ? previews : saves;
      const second = order === "preview-first" ? saves : previews;
      first.open();
      await settle();
      second.open();

      // Assert
      expect(await screen.findByText("저장했습니다")).toBeInTheDocument();
      await settle();
      expect(screen.queryByText("저장 후 바뀐 내용이 있습니다.")).toBeNull();
      expect(status()).toHaveTextContent("saved");
      expect(date).toHaveValue("2026.8.20");
    });
  });
});

describe("인쇄", () => {
  const FAIL_TEXT = "계산 값을 받지 못해 인쇄하지 않았습니다. 잠시 뒤 다시 해 주세요.";
  const printMock = vi.fn();
  const originalPrint = window.print;
  beforeEach(() => {
    printMock.mockReset();
    window.print = printMock;
  });
  afterEach(() => {
    window.print = originalPrint;
  });

  async function openReady() {
    const user = userEvent.setup();
    await renderPage("/?patient=7");
    await waitFor(() => expect(screen.getByRole("button", { name: "저장" })).toBeEnabled());
    return user;
  }
  const settle = () => new Promise((resolve) => setTimeout(resolve, 60));

  it("[인쇄]를 누르면 미리보기가 닿은 뒤 window.print를 한 번 부른다", async () => {
    const user = await openReady();

    await user.click(screen.getByRole("button", { name: "인쇄" }));

    await waitFor(() => expect(printMock).toHaveBeenCalledTimes(1));
  });

  it("미리보기 응답 전에는 부르지 않고 단추가 꺼지며, 응답 뒤에 한 번 부른다", async () => {
    const user = await openReady();
    previewGate = gate();
    await user.type(screen.getByLabelText("첩수"), "2");

    await user.click(screen.getByRole("button", { name: "인쇄" }));
    await settle();

    expect(printMock).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "인쇄 준비 중…" })).toBeDisabled();

    previewGate.open();

    await waitFor(() => expect(printMock).toHaveBeenCalledTimes(1));
    await settle();
    expect(printMock).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "인쇄" })).toBeEnabled();
  });

  it("미리보기가 실패하면 인쇄하지 않고 안내 문구를 보인다", async () => {
    const user = await openReady();
    const base = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request: Request) => {
      if (new URL(request.url).pathname === "/api/prescription/preview") {
        return json({ message: "실패" }, 500);
      }
      return base(request);
    });
    await user.type(screen.getByLabelText("첩수"), "2");

    await user.click(screen.getByRole("button", { name: "인쇄" }));

    expect(await screen.findByText(FAIL_TEXT)).toBeInTheDocument();
    expect(printMock).not.toHaveBeenCalled();
  });

  it("Ctrl+P가 [인쇄]를 대신 누르고, 대화상자가 떠 있으면 받지 않는다", async () => {
    await openReady();

    fireEvent.keyDown(window, { key: "p", code: "KeyP", ctrlKey: true });
    await waitFor(() => expect(printMock).toHaveBeenCalledTimes(1));

    const dialog = document.createElement("div");
    dialog.setAttribute("role", "dialog");
    document.body.appendChild(dialog);
    try {
      fireEvent.keyDown(window, { key: "p", code: "KeyP", ctrlKey: true });
      await settle();
      expect(printMock).toHaveBeenCalledTimes(1);
    } finally {
      dialog.remove();
    }
  });
});
