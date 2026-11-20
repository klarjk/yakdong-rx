// 처방 서식 패널 — 찾기·얹기(서버 응답 그대로 전달)·저장(409 덮어쓰기·422 막힘)·내 서식 지우기.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AppliedFormula, PrescriptionDraft } from "@/contracts/formula";

import FormulaPanel from "./FormulaPanel";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다.
vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    // 클라이언트는 만들 때의 fetch를 붙잡는다 — 테스트마다 갈아 끼우는 가짜 fetch를 부르도록 늦춰 부른다.
    api: createClient({
      baseUrl: "http://127.0.0.1",
      fetch: (request: Request) => globalThis.fetch(request),
    }),
    onAuthFailure: () => () => undefined,
  };
});

const DRAFT: PrescriptionDraft = {
  pres_date: "2026.10.4",
  formula_name: "가짜탕",
  formula_source: "가상출전",
  medicine_kind_slot: null,
  chub_count: "20",
  dose_cc: "120",
  po_count: "3",
  don_to_gram: "3.75",
  items: [
    { herb_name: "가짜약재", processing: "", don: "2" },
    { herb_name: "시험약재", processing: "초", don: "1.5" },
  ],
  liquid_source: "auto",
  liquid_manual: ["", ""],
  caution_tags: ["tag-a"],
  reference_tags: [],
  reference: "",
  etc_caution: "",
  memo: "",
  payment_amount: "",
  payment_date: "",
  payment_method: null,
};

const APPLIED: AppliedFormula = {
  formula_name: "가짜탕",
  formula_source: null,
  chub_count: "20",
  dose_cc: "120",
  po_count: "3",
  don_to_gram: "3.75",
  caution_tags: [],
  items: [
    { herb_name: "가짜약재", processing: "", don: "2.50" },
    { herb_name: "시험약재", processing: "초", don: null },
  ],
};

const CANDIDATES = [
  { origin: "user", id: 7, formula_name: "가짜탕", formula_source: null },
  { origin: "template", id: 3, formula_name: "가짜탕", formula_source: "가상출전" },
];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

type Sent = { path: string; method: string; search: URLSearchParams; body: unknown };

/** 보낸 요청 중 경로가 같은 것들을 시간순으로 모은다. */
async function sentTo(path: string): Promise<Sent[]> {
  const sent: Sent[] = [];
  for (const [request] of fetchMock.mock.calls) {
    const url = new URL(request.url);
    if (url.pathname !== path) continue;
    const text = await request.clone().text();
    sent.push({
      path,
      method: request.method,
      search: url.searchParams,
      body: text ? JSON.parse(text) : undefined,
    });
  }
  return sent;
}

/** 경로별 응답을 정하고, 정하지 않은 경로는 404로 둔다. */
function respond(routes: Record<string, (request: Request) => Response>) {
  fetchMock.mockImplementation(async (request: Request) => {
    const handler = routes[new URL(request.url).pathname];
    return handler ? handler(request) : json({ message: "없음" }, 404);
  });
}

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPanel() {
  const onApply = vi.fn<(formula: AppliedFormula) => void>();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <FormulaPanel draft={DRAFT} onApply={onApply} />
    </QueryClientProvider>,
  );
  return { onApply, user: userEvent.setup() };
}

const SEARCH_FOUND = { "/api/formula/search": () => json({ candidates: CANDIDATES }) };

describe("서식 찾기와 얹기", () => {
  it("후보를 누르면 서버 응답을 고친 데 없이 onApply에 넘기고, 출처별 주소를 부른다", async () => {
    respond({
      ...SEARCH_FOUND,
      "/api/formula/template/3": () => json(APPLIED),
      "/api/formula/user/7": () => json({ ...APPLIED, don_to_gram: "4" }),
    });
    const { onApply, user } = renderPanel();

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    const buttons = await screen.findAllByRole("button", { name: "가짜탕 얹기" });
    const [mine, base] = buttons as [HTMLElement, HTMLElement];
    expect(mine).toHaveTextContent("내 서식");
    expect(base).toHaveTextContent("기본 서식");

    await user.click(base);

    expect(onApply).toHaveBeenCalledTimes(1);
    expect(onApply).toHaveBeenLastCalledWith(APPLIED);
    expect(onApply.mock.calls[0]?.[0].don_to_gram).toBe("3.75");
    expect(await sentTo("/api/formula/template/3")).toHaveLength(1);
    expect(await sentTo("/api/formula/user/7")).toHaveLength(0);

    await user.click(mine);

    expect(onApply).toHaveBeenCalledTimes(2);
    expect(onApply).toHaveBeenLastCalledWith({ ...APPLIED, don_to_gram: "4" });
    expect(await sentTo("/api/formula/user/7")).toHaveLength(1);
  });

  it("질의어를 다듬지 않고 앞뒤 공백까지 그대로 q로 보낸다", async () => {
    respond(SEARCH_FOUND);
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방명으로 찾기"), " 가짜 탕 ");
    await screen.findAllByRole("button", { name: "가짜탕 얹기" });

    const searches = await sentTo("/api/formula/search");
    expect(searches.at(-1)?.search.get("q")).toBe(" 가짜 탕 ");
  });

  it("결과가 비면 맞는 서식이 없다고 알린다", async () => {
    respond({ "/api/formula/search": () => json({ candidates: [] }) });
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방명으로 찾기"), "없는탕");

    expect(await screen.findByText("맞는 서식이 없습니다.")).toBeInTheDocument();
  });
});

describe("현재 처방을 서식으로 저장", () => {
  const SAVE_BODY = (overwrite: boolean) => ({
    overwrite,
    formula: {
      formula_name: DRAFT.formula_name,
      formula_source: DRAFT.formula_source,
      chub_count: DRAFT.chub_count,
      dose_cc: DRAFT.dose_cc,
      po_count: DRAFT.po_count,
      don_to_gram: DRAFT.don_to_gram,
      items: DRAFT.items,
      caution_tags: DRAFT.caution_tags,
    },
  });

  it("서식 칸만 그대로 보내고 성공하면 성공 알림을 띄운다", async () => {
    respond({
      "/api/formula/user": () => json({ id: 9, formula_name: "가짜탕", replaced: false }),
    });
    const { user } = renderPanel();

    await user.click(screen.getByRole("button", { name: "현재 처방을 서식으로 저장" }));

    expect(await screen.findByText(/서식으로 저장했습니다 — 가짜탕/)).toBeInTheDocument();
    const [sent] = await sentTo("/api/formula/user");
    expect(sent?.method).toBe("POST");
    expect(sent?.body).toEqual(SAVE_BODY(false));
  });

  it("같은 이름이면 대화상자로 묻고 덮어쓰기를 누르면 같은 본문에 overwrite true로 다시 보낸다", async () => {
    let calls = 0;
    respond({
      "/api/formula/user": () =>
        ++calls === 1
          ? json({ message: "같은 이름의 서식이 이미 있습니다." }, 409)
          : json({ id: 7, formula_name: "가짜탕", replaced: true }),
    });
    const { user } = renderPanel();

    await user.click(screen.getByRole("button", { name: "현재 처방을 서식으로 저장" }));
    await screen.findByText("같은 이름의 서식이 있습니다");
    await user.click(screen.getByRole("button", { name: "덮어쓰기" }));

    expect(await screen.findByText(/덮어썼습니다 — 가짜탕/)).toBeInTheDocument();
    const sent = await sentTo("/api/formula/user");
    expect(sent.map((s) => s.body)).toEqual([SAVE_BODY(false), SAVE_BODY(true)]);
  });

  it("덮어쓰기를 그만두면 다시 보내지 않는다", async () => {
    respond({
      "/api/formula/user": () => json({ message: "같은 이름의 서식이 이미 있습니다." }, 409),
    });
    const { user } = renderPanel();

    await user.click(screen.getByRole("button", { name: "현재 처방을 서식으로 저장" }));
    await screen.findByText("같은 이름의 서식이 있습니다");
    await user.click(screen.getByRole("button", { name: "그만두기" }));

    expect(screen.queryByText("같은 이름의 서식이 있습니다")).not.toBeInTheDocument();
    expect(await sentTo("/api/formula/user")).toHaveLength(1);
  });

  it("422로 막히면 막은 사유 문장들을 알림에 모두 보여 준다", async () => {
    respond({
      "/api/formula/user": () =>
        json({ blocking: ["약재가 하나도 없습니다.", "처방명이 비었습니다."] }, 422),
    });
    const { user } = renderPanel();

    await user.click(screen.getByRole("button", { name: "현재 처방을 서식으로 저장" }));

    expect(await screen.findByText("서식으로 저장할 수 없습니다")).toBeInTheDocument();
    expect(screen.getByText("약재가 하나도 없습니다.")).toBeInTheDocument();
    expect(screen.getByText("처방명이 비었습니다.")).toBeInTheDocument();
  });
});

describe("내 서식 지우기", () => {
  it("확인 대화상자에서 지우기를 누르면 삭제 주소를 부르고, 기본 서식 행에는 지우기 단추가 없다", async () => {
    respond({
      ...SEARCH_FOUND,
      "/api/formula/user/7/delete": () => json({ message: "지웠습니다." }),
    });
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    expect(await screen.findAllByRole("button", { name: "가짜탕 얹기" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "가짜탕 서식 지우기" })).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "가짜탕 서식 지우기" }));
    await screen.findByText("이 서식을 지울까요?");
    expect(await sentTo("/api/formula/user/7/delete")).toHaveLength(0);
    await user.click(screen.getByRole("button", { name: "지우기" }));

    expect(await screen.findByText(/지웠습니다\. — 가짜탕/)).toBeInTheDocument();
    const [sent] = await sentTo("/api/formula/user/7/delete");
    expect(sent?.method).toBe("POST");
  });
});

// ── 확장 서식 줄(ADR-004 11-5·11-6) ──
describe("확장 서식 줄", () => {
  const EXT_PATH = "/api/ext/sample/formula/apply";
  const EXT_A = {
    origin: "ext",
    id: 0,
    formula_name: "가짜탕",
    formula_source: null,
    ext_id: "sample",
    ref: "ref-a",
    badge: "예시출처",
  };
  const EXT_B = { ...EXT_A, id: 1, formula_name: "가짜탕2", ref: "ref-b" };
  const EXT_APPLIED: AppliedFormula = { ...APPLIED, formula_name: "확장가짜탕" };

  function renderExt(_unused: null, draft: PrescriptionDraft = DRAFT) {
    const onApply = vi.fn<(formula: AppliedFormula, memo?: string) => void>();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const tree = (d: PrescriptionDraft) => (
      <QueryClientProvider client={client}>
        <FormulaPanel draft={d} onApply={onApply} />
      </QueryClientProvider>
    );
    const view = render(tree(draft));
    return {
      onApply,
      user: userEvent.setup(),
      rerenderWith: (d: PrescriptionDraft) => view.rerender(tree(d)),
      unmount: view.unmount,
    };
  }

  /** 얹기 요청마다 ref별로 응답을 쥐고 있다가 풀어 주는 흉내. */
  function holdApply() {
    const gates = new Map<string, (r: Response) => void>();
    fetchMock.mockImplementation(async (request: Request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/formula/search") {
        return json({ candidates: [EXT_A, EXT_B], unavailable: [] });
      }
      if (path === EXT_PATH) {
        const { ref } = JSON.parse(await request.clone().text()) as { ref: string };
        return new Promise<Response>((resolve) => gates.set(ref, resolve));
      }
      return json({ message: "없음" }, 404);
    });
    return gates;
  }

  it("확장 줄은 서버가 준 badge 글자를 그리고 지우기 단추는 없으며, 내 서식·기본 서식 표시는 그대로다", async () => {
    respond({
      "/api/formula/search": () =>
        json({ candidates: [...CANDIDATES, EXT_A], unavailable: [] }),
    });
    const { user } = renderExt(null);

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");

    const buttons = await screen.findAllByRole("button", { name: "가짜탕 얹기" });
    expect(buttons).toHaveLength(3);
    expect(buttons[0]).toHaveTextContent("내 서식");
    expect(buttons[1]).toHaveTextContent("기본 서식");
    expect(buttons[2]).toHaveTextContent("예시출처");
    expect(screen.getAllByRole("button", { name: "가짜탕 서식 지우기" })).toHaveLength(1);
  });

  it("unavailable에 이름이 있으면 결과 밑에 못 찾았다는 줄을 보이고 목록은 그대로 둔다", async () => {
    respond({
      "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: ["예시출처"] }),
    });
    const { user } = renderExt(null);

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");

    expect(await screen.findByText("예시출처 서식을 지금 찾지 못했습니다")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "가짜탕 얹기" })).toBeInTheDocument();
  });

  it("unavailable이 비면 못 찾았다는 줄이 없다", async () => {
    respond({ "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }) });
    const { user } = renderExt(null);

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await screen.findByRole("button", { name: "가짜탕 얹기" });

    expect(screen.queryByText(/서식을 지금 찾지 못했습니다/)).not.toBeInTheDocument();
  });

  it("확장 줄을 누르면 ref와 그 순간의 메모를 보내고, 메모가 그대로면 합친 메모를 onApply에 넘긴다", async () => {
    respond({
      "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }),
      [EXT_PATH]: () => json({ formula: EXT_APPLIED, memo: "원래 메모\n덧붙임" }),
    });
    const { user, onApply } = renderExt(null, { ...DRAFT, memo: "원래 메모" });

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    expect(onApply).toHaveBeenCalledWith(EXT_APPLIED, "원래 메모\n덧붙임");
    const [sent] = await sentTo(EXT_PATH);
    expect(sent?.method).toBe("POST");
    expect(sent?.body).toEqual({ ref: "ref-a", memo: "원래 메모" });
  });

  it("응답 전에 메모를 고치면 메모 없이 얹고 덧붙이지 않았다는 안내를 보인다", async () => {
    const gates = holdApply();
    const { user, onApply, rerenderWith } = renderExt(null, { ...DRAFT, memo: "처음" });

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(gates.has("ref-a")).toBe(true));
    rerenderWith({ ...DRAFT, memo: "처음 + 고침" });
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: "처음\n덧붙임" }));

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    expect(onApply).toHaveBeenCalledWith(EXT_APPLIED);
    expect(onApply.mock.calls[0]).toHaveLength(1);
    expect(await screen.findByText("메모가 바뀌어 덧붙이지 않았습니다")).toBeInTheDocument();
  });

  it("응답 전에 패널을 닫으면 늦게 온 응답을 얹지 않는다", async () => {
    const gates = holdApply();
    const { user, onApply, unmount } = renderExt(null);

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(gates.has("ref-a")).toBe(true));
    unmount();
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: null }));
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(onApply).not.toHaveBeenCalled();
  });

  it("응답 전에 처방일만 고치면 메모는 그대로이므로 합친 메모를 넘긴다", async () => {
    const gates = holdApply();
    const { user, onApply, rerenderWith } = renderExt(null, { ...DRAFT, memo: "처음" });

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(gates.has("ref-a")).toBe(true));
    rerenderWith({ ...DRAFT, memo: "처음", pres_date: "2026.10.5" });
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: "처음\n덧붙임" }));

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    expect(onApply).toHaveBeenCalledWith(EXT_APPLIED, "처음\n덧붙임");
    expect(screen.queryByText("메모가 바뀌어 덧붙이지 않았습니다")).not.toBeInTheDocument();
  });

  it("연달아 두 확장 줄을 누르면 마지막 요청의 응답만 반영하고 늦게 온 첫 응답은 버린다", async () => {
    const gates = holdApply();
    const { user, onApply } = renderExt(null);
    const second: AppliedFormula = { ...APPLIED, formula_name: "둘째가짜탕" };

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await user.click(screen.getByRole("button", { name: "가짜탕2 얹기" }));
    await waitFor(() => expect(gates.size).toBe(2));
    gates.get("ref-b")?.(json({ formula: second, memo: null }));
    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: null }));
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(onApply).toHaveBeenCalledTimes(1);
    expect(onApply).toHaveBeenCalledWith(second);
  });

  it("내 서식·기본 서식을 얹을 때 onApply는 인자 하나로만 불린다", async () => {
    respond({
      ...SEARCH_FOUND,
      "/api/formula/template/3": () => json(APPLIED),
      "/api/formula/user/7": () => json(APPLIED),
    });
    const { user, onApply } = renderExt(null);

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    const [mine, base] = (await screen.findAllByRole("button", { name: "가짜탕 얹기" })) as [
      HTMLElement,
      HTMLElement,
    ];
    await user.click(mine);
    await user.click(base);

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(2));
    expect(onApply.mock.calls.map((call) => call.length)).toEqual([1, 1]);
  });

  it.each([404, 503])("얹기가 %i로 실패하면 서버 message를 안내로 보이고 onApply는 부르지 않는다", async (status) => {
    respond({
      "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }),
      [EXT_PATH]: () => json({ message: "예시출처 서식을 열지 못했습니다" }, status),
    });
    const { user, onApply } = renderExt(null);

    await user.type(screen.getByLabelText("처방명으로 찾기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));

    expect(await screen.findByText("예시출처 서식을 열지 못했습니다")).toBeInTheDocument();
    expect(onApply).not.toHaveBeenCalled();
  });
});
