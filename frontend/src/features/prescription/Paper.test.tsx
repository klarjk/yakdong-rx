// 지면(Paper) — 30줄 고정, 서버 문자열 그대로 보이는 계산 칸, 등록 전 환자의 이름 칸, 약재 자동완성.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useReducer, type ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PrescriptionDraft } from "@/contracts/formula";

import { reducer, type EditorState, type KindOption } from "./draft";
import { Paper } from "./Paper";
import type { PreviewOut } from "./usePreview";

vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    // 가져온 fetch를 부를 때마다 읽는다 — 시험마다 stubGlobal로 바꾸므로 만들 때 붙잡지 않는다.
    api: createClient({ baseUrl: "http://127.0.0.1", fetch: (request: Request) => globalThis.fetch(request) }),
    onAuthFailure: () => () => undefined,
  };
});

const DRAFT: PrescriptionDraft = {
  pres_date: "2026.10.4",
  formula_name: "가짜탕",
  formula_source: "",
  medicine_kind_slot: null,
  chub_count: "20",
  dose_cc: "120",
  po_count: "3",
  don_to_gram: "3.75",
  items: [],
  liquid_source: "auto",
  liquid_manual: ["", ""],
  caution_tags: [],
  reference_tags: [],
  reference: "",
  etc_caution: "",
  memo: "",
  payment_amount: "",
  payment_date: "",
  payment_method: null,
};

const PREVIEW: PreviewOut = {
  grams: [],
  don_sum: null,
  total_herb_g: "",
  total_liquid_cc_1: "",
  total_liquid_cc_2: "",
  liquid_exact: null,
  warnings: [],
  tidy: { pres_date: null, payment_amount: null },
};

const KINDS: KindOption[] = [
  { slot: 1, name: "가짜약종", chub_count: "10", dose_cc: "100", po_count: "2" },
];

const PATIENT = { id: 1, chart_no: "0001", name: "홍길동" };

type Props = ComponentProps<typeof Paper>;

function props(over: Partial<Props> = {}): Props {
  return {
    draft: DRAFT,
    patient: PATIENT,
    pending: null,
    nameError: null,
    preview: null,
    previewPending: false,
    kinds: KINDS,
    cautionItems: [],
    referenceItems: [],
    liquid2Enabled: true,
    paymentPrint: true,
    monoPrint: false,
    switching: false,
    hint: null,
    unexported: false,
    dispatch: vi.fn(),
    onManual: vi.fn(),
    onLeave: vi.fn(),
    ...over,
  };
}

function withClient(node: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{node}</QueryClientProvider>;
}

function renderPaper(over: Partial<Props> = {}) {
  return render(withClient(<Paper {...props(over)} />));
}

/** 리듀서에 실제로 연결한 지면 — 편집이 화면 값에 반영되는 시험용이다. */
function Host({ draft, ...rest }: { draft: PrescriptionDraft } & Partial<Props>) {
  const initial: EditorState = {
    draft,
    revision: 0,
    baseRevision: 0,
    prescriptionId: null,
    patient: PATIENT,
    pending: null,
    recorded: null,
    deleted: false,
    importedOriginal: false,
    savedAt: null,
    changedAfterSave: false,
    unexported: false,
  };
  const [state, dispatch] = useReducer(reducer, initial);
  return <Paper {...props({ ...rest, draft: state.draft, dispatch })} />;
}

function renderHost(draft: PrescriptionDraft, over: Partial<Props> = {}) {
  return render(withClient(<Host draft={draft} {...over} />));
}

const filled = (names: string[]): PrescriptionDraft => ({
  ...DRAFT,
  items: names.map((herb_name) => ({ herb_name, processing: "", don: "2" })),
});

describe("약재 줄", () => {
  it("30줄 고정이고 줄을 늘리는 단추가 없다", () => {
    renderPaper();

    expect(screen.getByLabelText("약재 30 이름")).toBeInTheDocument();
    expect(screen.queryByLabelText("약재 31 이름")).toBeNull();
    expect(screen.queryByRole("button", { name: "+ 약재 추가" })).toBeNull();
  });

  it("줄 지우기 단추는 채운 줄에만 있고 Tab 순서 밖이다", () => {
    renderPaper({ draft: filled(["가짜약재", "시험약재"]) });

    const buttons = screen.getAllByRole("button", { name: /줄 지우기$/ });

    expect(buttons.map((b) => b.getAttribute("aria-label"))).toEqual(["약재 1 줄 지우기", "약재 2 줄 지우기"]);
    for (const button of buttons) expect(button).toHaveAttribute("tabindex", "-1");
  });

  it("그램 칸은 서버 문자열 그대로이고 null·\"0\"은 빈칸이며 단위나 ≈가 붙지 않는다", () => {
    const { container } = renderPaper({
      draft: filled(["가", "나", "다"]),
      preview: { ...PREVIEW, grams: ["3.75", null, "0"] },
    });

    expect(screen.getByLabelText("약재 1 그램")).toHaveTextContent(/^3\.75$/);
    expect(screen.getByLabelText("약재 2 그램")).toBeEmptyDOMElement();
    expect(screen.getByLabelText("약재 3 그램")).toBeEmptyDOMElement();
    expect(container.textContent).not.toContain("≈");
  });
});

describe("약종 고르기", () => {
  it("고르지 않음을 고르면 약종만 비고 첩수·용량·포수는 그대로다", async () => {
    const user = userEvent.setup();
    renderHost({ ...DRAFT, medicine_kind_slot: 1, chub_count: "15", dose_cc: "90", po_count: "4" });
    const select = screen.getByLabelText("약종");
    expect(select).toHaveValue("1");

    await user.selectOptions(select, "고르지 않음");

    expect(select).toHaveValue("");
    expect(screen.getByLabelText("첩수")).toHaveValue("15");
    expect(screen.getByLabelText("용량 cc")).toHaveValue("90");
    expect(screen.getByLabelText("포수")).toHaveValue("4");
  });

  it("지운 약종으로 저장된 처방은 빈 선택이 아니라 지운 약종으로 보이고 고르지 않음으로 비울 수 있다", async () => {
    const user = userEvent.setup();
    renderHost({ ...DRAFT, medicine_kind_slot: 3 });
    const select = screen.getByLabelText("약종") as HTMLSelectElement;

    expect(select).toHaveValue("3");
    expect(select.selectedOptions[0]).toHaveTextContent("지운 약종");
    expect(select.selectedOptions[0]).toBeDisabled();

    await user.selectOptions(select, "고르지 않음");

    expect(select).toHaveValue("");
    expect(within(select).queryByText(/지운 약종/)).toBeNull();
  });
});

describe("앱 안 인쇄 설정", () => {
  const PAID = { ...DRAFT, payment_date: "2026-10-04", payment_method: "card" as const };

  it("결제 정보 인쇄를 끄면 종이용 결제일은 빈 틀이고 결제수단은 고르지 않은 모양이다", () => {
    const { container } = renderPaper({ draft: PAID, paymentPrint: false });
    const sheet = container.querySelector(".pf-sheet")!;

    expect(sheet).toHaveAttribute("data-print-payment", "off");
    // 화면에는 고른 값이 그대로 보인다 — 인쇄에서만 빈 틀로 바뀐다(paper.css @media print).
    expect(container.querySelector(".pf-paydate-text")).toHaveTextContent("10월 4일");
    expect(container.querySelector(".pf-paydate-blank")).toHaveTextContent(/^월\s+일$/);
  });

  it("결제 정보 인쇄가 켜져 있으면 종이용 빈 틀을 두지 않는다", () => {
    const { container } = renderPaper({ draft: PAID, paymentPrint: true });

    expect(container.querySelector(".pf-sheet")).not.toHaveAttribute("data-print-payment");
    expect(container.querySelector(".pf-paydate-blank")).toBeNull();
  });

  it("흑백 인쇄를 켜면 지면에 흑백 표시가 붙고 끄면 없다", () => {
    const on = renderPaper({ monoPrint: true });
    expect(on.container.querySelector(".pf-sheet")).toHaveAttribute("data-print-mono");
    on.unmount();

    const off = renderPaper({ monoPrint: false });
    expect(off.container.querySelector(".pf-sheet")).not.toHaveAttribute("data-print-mono");
  });
});

describe("총물량 칸", () => {
  it("자동이면 서버 글자만 보이고 입력칸이 아니다", () => {
    renderPaper({ preview: { ...PREVIEW, total_liquid_cc_1: "표시1", total_liquid_cc_2: "표시2" } });

    const first = screen.getByLabelText("총물량 첫 줄 cc");

    expect(first.tagName).toBe("SPAN");
    expect(first).toHaveTextContent("표시1");
    expect(screen.getByLabelText("총물량 둘째 줄 cc")).toHaveTextContent("표시2");
  });

  it("직접 입력이면 입력칸이고 값은 편집 상태의 글자다", () => {
    renderPaper({ draft: { ...DRAFT, liquid_source: "manual", liquid_manual: ["300", "150"] } });

    expect(screen.getByLabelText("총물량 첫 줄 cc")).toHaveValue("300");
    expect(screen.getByLabelText("총물량 둘째 줄 cc")).toHaveValue("150");
  });
});

describe("지면 아래 알림", () => {
  it("미리보기 경고가 계산 경고 자리에 보인다", () => {
    renderPaper({ preview: { ...PREVIEW, warnings: ["첩수가 비었습니다"] } });

    expect(within(screen.getByRole("status", { name: "계산 경고" })).getByText("첩수가 비었습니다")).toBeInTheDocument();
  });

  it("경고가 없으면 계산 경고 자리가 없다", () => {
    renderPaper({ preview: PREVIEW });

    expect(screen.queryByRole("status", { name: "계산 경고" })).toBeNull();
  });

  it("발행 안 된 처방이면 아직 발행 안 됨이 보인다", () => {
    renderPaper({ unexported: true });

    expect(screen.getByText("아직 발행 안 됨")).toBeInTheDocument();
  });

  it("발행된 처방에는 그 표시가 없다", () => {
    renderPaper({ unexported: false });

    expect(screen.queryByText("아직 발행 안 됨")).toBeNull();
  });
});

describe("환자 칸", () => {
  it("등록 전이면 이름 칸만 입력칸이고 차트번호는 글자다", () => {
    renderPaper({ patient: null, pending: { pickId: "p1", chartNo: "0001", name: "홍길동" } });

    expect(screen.getByRole("textbox", { name: "이름" })).toHaveValue("홍길동");
    expect(screen.queryByRole("textbox", { name: "차트번호" })).toBeNull();
    expect(screen.getByText("0001").tagName).toBe("SPAN");
  });

  it("등록된 환자면 이름도 글자다", () => {
    renderPaper();

    expect(screen.queryByRole("textbox", { name: "이름" })).toBeNull();
    expect(screen.getByText("홍길동").tagName).toBe("SPAN");
  });
});

describe("약재 자동완성", () => {
  const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
  const herbCalls = () => fetchMock.mock.calls.filter(([r]) => new URL(r.url).pathname === "/api/prescription/herbs").length;

  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockImplementation(async () =>
      new Response(JSON.stringify({ names: ["가짜감초", "가짜감국"] }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("친 뒤 200ms가 지나야 조회하고, 목록이 뜬다", async () => {
    const user = userEvent.setup();
    renderHost(DRAFT);

    await user.type(screen.getByLabelText("약재 1 이름"), "가");

    expect(herbCalls()).toBe(0);
    expect(await screen.findByRole("listbox")).toBeInTheDocument();
    expect(herbCalls()).toBe(1);
  });

  it("↓ 뒤 Enter는 후보를 고르고 목록이 다시 열리지 않는다", async () => {
    const user = userEvent.setup();
    renderHost(DRAFT);
    const input = screen.getByLabelText("약재 1 이름");
    await user.type(input, "가");
    await screen.findByRole("listbox");

    await user.keyboard("{ArrowDown}{Enter}");

    expect(input).toHaveValue("가짜감초");
    await new Promise((resolve) => setTimeout(resolve, 350));
    expect(screen.queryByRole("listbox")).toBeNull();
    expect(herbCalls()).toBe(1);
  });

  it("화살표 없이 Enter는 후보를 고르지 않는다", async () => {
    const user = userEvent.setup();
    renderHost(DRAFT);
    const input = screen.getByLabelText("약재 1 이름");
    await user.type(input, "가");
    await screen.findByRole("listbox");

    await user.keyboard("{Enter}");

    expect(input).toHaveValue("가");
  });

  it("Esc는 목록만 닫고 값은 그대로다", async () => {
    const user = userEvent.setup();
    renderHost(DRAFT);
    const input = screen.getByLabelText("약재 1 이름");
    await user.type(input, "가");
    await screen.findByRole("listbox");

    await user.keyboard("{Escape}");

    await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
    expect(input).toHaveValue("가");
  });
});
