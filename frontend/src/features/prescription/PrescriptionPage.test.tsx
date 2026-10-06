// 처방전 화면 — ADR-002 3-4의 화면 테스트 둘. 자동 → 직접 입력 전환에서
// ① 입력칸 값 = 현재 판 미리보기 응답의 폼 복귀 문자열(표시 문자열이 아니다)
// ② 입력 직후 전환해도 옛 판 응답이 들어가지 않는다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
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
function previewFor(chub: string) {
  return {
    grams: [],
    don_sum: null,
    total_herb_g: "0",
    total_liquid_cc_1: `표시${chub}`,
    total_liquid_cc_2: `표시2-${chub}`,
    liquid_exact: [`정확${chub}.375`, `정확2-${chub}.125`],
    warnings: [],
  };
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let liquid2Enabled = true;

beforeEach(() => {
  liquid2Enabled = true;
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
      const body = (await request.json()) as { chub_count?: string };
      return json(previewFor(body.chub_count ?? ""));
    }
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function renderPage(entry = "/") {
  // 편집 상태는 모듈 변수에 보관된다 — 테스트마다 모듈을 새로 읽어 앞 테스트의 편집을 버린다.
  // 세션 문맥도 같은 모듈 판에서 가져와야 화면이 그 문맥을 찾는다.
  vi.resetModules();
  const { default: PrescriptionPage } = await import("./PrescriptionPage");
  const { SessionProvider } = await import("@/app/session");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <SessionProvider>
        <MemoryRouter initialEntries={[entry]}>
          <PrescriptionPage />
        </MemoryRouter>
      </SessionProvider>
    </QueryClientProvider>,
  );
  return screen.findByRole("button", { name: "직접 입력" });
}

function previewCalls(): number {
  return fetchMock.mock.calls.filter(([r]) => new URL(r.url).pathname === "/api/prescription/preview")
    .length;
}

describe("총물량 자동 → 직접 입력", () => {
  it("입력칸 값은 현재 판 미리보기 응답의 폼 복귀 문자열이다", async () => {
    const user = userEvent.setup();
    const manualButton = await renderPage();
    await user.type(screen.getByLabelText("첩수"), "2");
    await screen.findByText("≈ 표시2 cc");

    await user.click(manualButton);

    expect(await screen.findByLabelText("총물량 첫 줄 cc")).toHaveValue("정확2.375");
    expect(screen.getByLabelText("총물량 둘째 줄 cc")).toHaveValue("정확2-2.125");
  });

  it("입력 직후 전환해도 옛 판 응답이 들어가지 않는다", async () => {
    const user = userEvent.setup();
    const manualButton = await renderPage();
    await user.type(screen.getByLabelText("첩수"), "2");
    await screen.findByText("≈ 표시2 cc");
    const before = previewCalls();

    // 기다림 시간(300ms) 안에 바로 누른다 — 화면에는 아직 옛 판(첩수 2)의 응답만 있다.
    await user.type(screen.getByLabelText("첩수"), "5");
    await user.click(manualButton);

    expect(await screen.findByLabelText("총물량 첫 줄 cc")).toHaveValue("정확25.375");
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

    // 처방이 열린 뒤(환자 줄이 채워진 뒤)의 띠다.
    expect(await screen.findByText("차트번호 0001")).toBeInTheDocument();
    expect(screen.getByText(/엑셀에서 가져온 처방입니다/)).toBeInTheDocument();
  });

  it("false면 띠가 없다", async () => {
    serveOpened(false);

    await renderPage("/?id=5");

    expect(await screen.findByText("차트번호 0001")).toBeInTheDocument();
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
    await screen.findByText("≈ 표시2 cc");

    // Assert — 자동
    expect(screen.queryByText(/표시2-2/)).toBeNull();

    // Act — 직접 입력
    await user.click(manualButton);

    // Assert — 직접 입력
    expect(await screen.findByLabelText("총물량 첫 줄 cc")).toHaveValue("정확2.375");
    expect(screen.queryByLabelText("총물량 둘째 줄 cc")).toBeNull();
    expect(screen.queryByText(/표시2-2/)).toBeNull();
  });
});
