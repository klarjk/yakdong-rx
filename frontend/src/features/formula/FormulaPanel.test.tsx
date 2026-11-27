// 처방 서식 패널 — 찾기·얹기(서버 응답 그대로 전달)·저장(409 덮어쓰기·422 막힘)·내 서식 지우기.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CompareProvider } from "@/features/compare/state";

import type { AppliedFormula, PrescriptionDraft } from "@/contracts/formula";

import FormulaPanel, { NO_UNDO, type PanelResult } from "./FormulaPanel";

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

function renderPanel(draft: PrescriptionDraft = DRAFT) {
  const onApply = vi.fn<(formula: AppliedFormula) => void>();
  const onResult = vi.fn<(result: PanelResult | null) => void>();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (d: PrescriptionDraft) => (
    <QueryClientProvider client={client}>
      <CompareProvider>
        <FormulaPanel draft={d} onApply={onApply} onResult={onResult} />
      </CompareProvider>
    </QueryClientProvider>
  );
  const view = render(tree(draft));
  return { onApply, onResult, user: userEvent.setup(), rerenderWith: (d: PrescriptionDraft) => view.rerender(tree(d)) };
}

/** 마지막으로 결과 자리에 낸 줄글(null로 비운 호출은 건너뛴다). */
function lastResult(onResult: { mock: { calls: Array<[PanelResult | null]> } }): PanelResult | undefined {
  return onResult.mock.calls.map(([r]) => r).filter((r) => r !== null).at(-1) ?? undefined;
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

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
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

    // 고르면 후보가 비므로 찾기 칸을 고쳐 후보를 다시 불러온다
    await user.type(screen.getByLabelText("처방 불러오기"), "탕");
    await user.click((await screen.findAllByRole("button", { name: "가짜탕 얹기" }))[0]!);

    expect(onApply).toHaveBeenCalledTimes(2);
    expect(onApply).toHaveBeenLastCalledWith({ ...APPLIED, don_to_gram: "4" });
    expect(await sentTo("/api/formula/user/7")).toHaveLength(1);
  });

  it("질의어를 다듬지 않고 앞뒤 공백까지 그대로 q로 보낸다", async () => {
    respond(SEARCH_FOUND);
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), " 가짜 탕 ");
    await screen.findAllByRole("button", { name: "가짜탕 얹기" });

    const searches = await sentTo("/api/formula/search");
    expect(searches.at(-1)?.search.get("q")).toBe(" 가짜 탕 ");
  });

  it("결과가 비면 맞는 서식이 없다고 알린다", async () => {
    respond({ "/api/formula/search": () => json({ candidates: [] }) });
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "없는탕");

    expect(await screen.findByText("맞는 서식이 없습니다.")).toBeInTheDocument();
  });
});

describe("서식으로 저장", () => {
  const SAVE_BODY = (overwrite: boolean, formulaName = DRAFT.formula_name) => ({
    overwrite,
    formula: {
      formula_name: formulaName,
      formula_source: DRAFT.formula_source,
      chub_count: DRAFT.chub_count,
      dose_cc: DRAFT.dose_cc,
      po_count: DRAFT.po_count,
      don_to_gram: DRAFT.don_to_gram,
      items: DRAFT.items,
      caution_tags: DRAFT.caution_tags,
    },
  });
  const CONFLICT = () => json({ message: "같은 이름의 서식이 이미 있습니다." }, 409);

  it("서식 칸만 그대로 보내고 성공하면 결과 자리에 성공 줄글을 낸다", async () => {
    respond({ "/api/formula/user": () => json({ id: 9, formula_name: "가짜탕", replaced: false }) });
    const { user, onResult } = renderPanel();

    await user.click(screen.getByRole("button", { name: "서식으로 저장" }));

    await waitFor(() => expect(lastResult(onResult)?.title).toBe("서식으로 저장했습니다 — 가짜탕"));
    expect(lastResult(onResult)?.tone).toBe("success");
    const [sent] = await sentTo("/api/formula/user");
    expect(sent?.method).toBe("POST");
    expect(sent?.body).toEqual(SAVE_BODY(false));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("같은 이름이면 대화상자 없이 결과 자리에 덮어쓰기 확인을 내고, 확인을 눌러야 overwrite true로 다시 보낸다", async () => {
    let calls = 0;
    respond({
      "/api/formula/user": () =>
        ++calls === 1 ? CONFLICT() : json({ id: 7, formula_name: "가짜탕", replaced: true }),
    });
    const { user, onResult } = renderPanel();

    await user.click(screen.getByRole("button", { name: "서식으로 저장" }));
    await waitFor(() => expect(lastResult(onResult)?.action?.label).toBe("덮어씁니다"));
    const ask = lastResult(onResult)!;

    expect(ask.title).toBe("같은 이름의 서식이 있습니다 — 덮어쓸까요?");
    expect(ask.items).toContain(NO_UNDO);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await sentTo("/api/formula/user")).toHaveLength(1);

    ask.action!.run();

    await waitFor(() => expect(lastResult(onResult)?.title).toBe("덮어썼습니다 — 가짜탕"));
    const sent = await sentTo("/api/formula/user");
    expect(sent.map((s) => s.body)).toEqual([SAVE_BODY(false), SAVE_BODY(true)]);
  });

  it("확인을 띄운 뒤 처방명을 고치고 덮어씁니다를 누르면 고친 이름은 덮어쓰기 없이 다시 묻는다 — 확인한 적 없는 서식을 덮지 않게", async () => {
    let calls = 0;
    respond({
      "/api/formula/user": () =>
        ++calls === 1 ? CONFLICT() : json({ id: 7, formula_name: "고친탕", replaced: false }),
    });
    const { user, onResult, rerenderWith } = renderPanel();

    await user.click(screen.getByRole("button", { name: "서식으로 저장" }));
    await waitFor(() => expect(lastResult(onResult)?.action).toBeDefined());
    const ask = lastResult(onResult)!;
    rerenderWith({ ...DRAFT, formula_name: "고친탕" });
    ask.action!.run();

    await waitFor(() => expect(lastResult(onResult)?.title).toBe("서식으로 저장했습니다 — 고친탕"));
    const sent = await sentTo("/api/formula/user");
    expect(sent[1]?.body).toEqual(SAVE_BODY(false, "고친탕"));
  });

  it("확인을 띄우기만 하고 누르지 않으면 다시 보내지 않는다", async () => {
    respond({ "/api/formula/user": CONFLICT });
    const { user, onResult } = renderPanel();

    await user.click(screen.getByRole("button", { name: "서식으로 저장" }));
    await waitFor(() => expect(lastResult(onResult)?.action).toBeDefined());

    expect(await sentTo("/api/formula/user")).toHaveLength(1);
  });

  it("422로 막히면 막은 사유 문장들을 결과 자리 items로 낸다", async () => {
    respond({
      "/api/formula/user": () =>
        json({ blocking: ["약재가 하나도 없습니다.", "처방명이 비었습니다."] }, 422),
    });
    const { user, onResult } = renderPanel();

    await user.click(screen.getByRole("button", { name: "서식으로 저장" }));

    await waitFor(() => expect(lastResult(onResult)?.title).toBe("서식으로 저장할 수 없습니다"));
    expect(lastResult(onResult)?.tone).toBe("error");
    expect(lastResult(onResult)?.items).toEqual(["약재가 하나도 없습니다.", "처방명이 비었습니다."]);
  });
});

describe("내 서식 지우기", () => {
  it("지움을 누르면 바로 지우지 않고 확인을 내며, 확인을 눌러야 삭제 주소를 부른다. 기본 서식 행에는 지움이 없다", async () => {
    respond({
      ...SEARCH_FOUND,
      "/api/formula/user/7/delete": () => json({ message: "지웠습니다." }),
    });
    const { user, onResult } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    expect(await screen.findAllByRole("button", { name: "가짜탕 얹기" })).toHaveLength(2);
    const remove = screen.getByRole("button", { name: "가짜탕 서식 지우기" });
    expect(screen.getAllByRole("button", { name: "가짜탕 서식 지우기" })).toHaveLength(1);
    expect(remove).toHaveTextContent("지움");
    expect(remove).toHaveAttribute("tabindex", "-1");

    await user.click(remove);

    const ask = lastResult(onResult)!;
    expect(ask.title).toBe("이 서식을 지울까요? — 아직 지우지 않았습니다");
    expect(ask.items).toContain(NO_UNDO);
    expect(ask.action?.label).toBe("지웁니다");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(await sentTo("/api/formula/user/7/delete")).toHaveLength(0);

    ask.action!.run();

    await waitFor(() => expect(lastResult(onResult)?.title).toBe("지웠습니다. — 가짜탕"));
    const [sent] = await sentTo("/api/formula/user/7/delete");
    expect(sent?.method).toBe("POST");
  });

  it("지우기가 실패하면 성공 줄글을 내지 않고 실패를 알린다", async () => {
    respond({
      ...SEARCH_FOUND,
      "/api/formula/user/7/delete": () => json({ message: "없음" }, 404),
    });
    const { user, onResult } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 서식 지우기" }));
    lastResult(onResult)!.action!.run();

    await waitFor(() => expect(lastResult(onResult)?.title).toBe("서식을 지우지 못했습니다."));
    expect(lastResult(onResult)?.tone).toBe("error");
  });
});

describe("찾기 칸의 동작", () => {
  it("고르면 후보만 비우고 찾기 칸 글자는 남으며, 칸을 다시 고치면 후보가 돌아온다", async () => {
    respond({ ...SEARCH_FOUND, "/api/formula/template/3": () => json(APPLIED), "/api/formula/user/7": () => json(APPLIED) });
    const { user } = renderPanel();
    const box = screen.getByLabelText("처방 불러오기");

    await user.type(box, "가짜");
    const [mine] = await screen.findAllByRole("button", { name: "가짜탕 얹기" });
    await user.click(mine!);

    await waitFor(() => expect(screen.queryByRole("button", { name: "가짜탕 얹기" })).not.toBeInTheDocument());
    expect(box).toHaveValue("가짜");

    await user.type(box, "탕");

    expect(await screen.findAllByRole("button", { name: "가짜탕 얹기" })).toHaveLength(2);
  });

  it("글자를 칠 때마다 보내지 않고 200ms 멎은 뒤 마지막 글자로 한 번만 보낸다", async () => {
    respond(SEARCH_FOUND);
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜탕");
    await screen.findAllByRole("button", { name: "가짜탕 얹기" });

    const searches = await sentTo("/api/formula/search");
    expect(searches.map((s) => s.search.get("q"))).toEqual(["가짜탕"]);
  });

  it("찾기 칸이 비어 있으면 아무것도 보내지 않는다", async () => {
    respond(SEARCH_FOUND);
    renderPanel();
    await new Promise((resolve) => setTimeout(resolve, 300));

    expect(await sentTo("/api/formula/search")).toHaveLength(0);
  });

  it("출처 딱지와 출전이 같은 글자면 한 번만 그리고, 다르면 출전도 그린다", async () => {
    respond({
      "/api/formula/search": () =>
        json({
          candidates: [
            { origin: "template", id: 3, formula_name: "같은탕", formula_source: "기본 서식" },
            { origin: "template", id: 4, formula_name: "다른탕", formula_source: "가상출전" },
          ],
          unavailable: [],
        }),
    });
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "탕");

    const same = await screen.findByRole("button", { name: "같은탕 얹기" });
    const other = screen.getByRole("button", { name: "다른탕 얹기" });
    expect(within(same).getAllByText("기본 서식")).toHaveLength(1);
    expect(within(other).getByText("기본 서식")).toBeInTheDocument();
    expect(within(other).getByText("가상출전")).toBeInTheDocument();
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
    const { onApply, user, rerenderWith } = renderPanel(draft);
    return { onApply: onApply as unknown as ReturnType<typeof vi.fn<(formula: AppliedFormula, memo?: string) => void>>, user, rerenderWith, unmount: () => cleanup() };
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

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");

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

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");

    expect(await screen.findByText("예시출처 서식을 지금 찾지 못했습니다")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "가짜탕 얹기" })).toBeInTheDocument();
  });

  it("unavailable이 비면 못 찾았다는 줄이 없다", async () => {
    respond({ "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }) });
    const { user } = renderExt(null);

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await screen.findByRole("button", { name: "가짜탕 얹기" });

    expect(screen.queryByText(/서식을 지금 찾지 못했습니다/)).not.toBeInTheDocument();
  });

  it("확장 줄을 누르면 ref와 그 순간의 메모를 보내고, 메모가 그대로면 합친 메모를 onApply에 넘긴다", async () => {
    respond({
      "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }),
      [EXT_PATH]: () => json({ formula: EXT_APPLIED, memo: "원래 메모\n덧붙임", unfamiliar: [] }),
    });
    const { user, onApply } = renderExt(null, { ...DRAFT, memo: "원래 메모" });

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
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

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(gates.has("ref-a")).toBe(true));
    rerenderWith({ ...DRAFT, memo: "처음 + 고침" });
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: "처음\n덧붙임", unfamiliar: [] }));

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    expect(onApply).toHaveBeenCalledWith(EXT_APPLIED);
    expect(onApply.mock.calls[0]).toHaveLength(1);
    expect(await screen.findByText("메모가 바뀌어 덧붙이지 않았습니다")).toBeInTheDocument();
  });

  it("응답 전에 패널을 닫으면 늦게 온 응답을 얹지 않는다", async () => {
    const gates = holdApply();
    const { user, onApply, unmount } = renderExt(null);

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(gates.has("ref-a")).toBe(true));
    unmount();
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: null, unfamiliar: [] }));
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(onApply).not.toHaveBeenCalled();
  });

  it("응답 전에 처방일만 고치면 메모는 그대로이므로 합친 메모를 넘긴다", async () => {
    const gates = holdApply();
    const { user, onApply, rerenderWith } = renderExt(null, { ...DRAFT, memo: "처음" });

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(gates.has("ref-a")).toBe(true));
    rerenderWith({ ...DRAFT, memo: "처음", pres_date: "2026.10.5" });
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: "처음\n덧붙임", unfamiliar: [] }));

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    expect(onApply).toHaveBeenCalledWith(EXT_APPLIED, "처음\n덧붙임");
    expect(screen.queryByText("메모가 바뀌어 덧붙이지 않았습니다")).not.toBeInTheDocument();
  });

  it("연달아 두 확장 줄을 누르면 마지막 요청의 응답만 반영하고 늦게 온 첫 응답은 버린다", async () => {
    const gates = holdApply();
    const { user, onApply } = renderExt(null);
    const second: AppliedFormula = { ...APPLIED, formula_name: "둘째가짜탕" };

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await user.click(screen.getByRole("button", { name: "가짜탕2 얹기" }));
    await waitFor(() => expect(gates.size).toBe(2));
    gates.get("ref-b")?.(json({ formula: second, memo: null, unfamiliar: [] }));
    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    gates.get("ref-a")?.(json({ formula: EXT_APPLIED, memo: null, unfamiliar: [] }));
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

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    const [mine] = await screen.findAllByRole("button", { name: "가짜탕 얹기" });
    await user.click(mine!);
    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(1));
    await user.type(screen.getByLabelText("처방 불러오기"), "탕");
    await user.click((await screen.findAllByRole("button", { name: "가짜탕 얹기" }))[1]!);

    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(2));
    expect(onApply.mock.calls.map((call) => call.length)).toEqual([1, 1]);
  });

  it("낯선 약재가 있으면 얹은 뒤 후보 자리에 처방명과 약재 이름을 알리고, 없으면 알림이 없다", async () => {
    let unfamiliar: string[] = ["가약재", "나약재"];
    respond({
      "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }),
      [EXT_PATH]: () => json({ formula: EXT_APPLIED, memo: null, unfamiliar }),
    });
    const { user, onApply } = renderExt(null);
    const box = screen.getByLabelText("처방 불러오기");

    await user.type(box, "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));

    expect(await screen.findByText("확장가짜탕 처방을 얹었습니다 — 평소 쓰지 않는 약재: 가약재·나약재")).toBeInTheDocument();
    expect(onApply).toHaveBeenCalledWith(EXT_APPLIED);

    unfamiliar = [];
    await user.type(box, "탕");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));
    await waitFor(() => expect(onApply).toHaveBeenCalledTimes(2));

    expect(screen.queryByText(/평소 쓰지 않는 약재/)).not.toBeInTheDocument();
  });

  it.each([404, 503])("얹기가 %i로 실패하면 서버 message를 안내로 보이고 onApply는 부르지 않는다", async (status) => {
    respond({
      "/api/formula/search": () => json({ candidates: [EXT_A], unavailable: [] }),
      [EXT_PATH]: () => json({ message: "예시출처 서식을 열지 못했습니다" }, status),
    });
    const { user, onApply } = renderExt(null);

    await user.type(screen.getByLabelText("처방 불러오기"), "가짜");
    await user.click(await screen.findByRole("button", { name: "가짜탕 얹기" }));

    expect(await screen.findByText("예시출처 서식을 열지 못했습니다")).toBeInTheDocument();
    expect(onApply).not.toHaveBeenCalled();
  });
});


// ── 복용주의 그대로 딱지(ADR-007) ──
describe("복용주의 그대로 딱지", () => {
  it("내 서식 후보에 caution_kept가 참이면 그 줄에 딱지가 보이고, 거짓이거나 기본 서식 줄이면 없다", async () => {
    respond({
      "/api/formula/search": () =>
        json({
          candidates: [
            { origin: "user", id: 7, formula_name: "가짜탕", formula_source: null, caution_kept: true },
            { origin: "user", id: 8, formula_name: "시험탕", formula_source: null, caution_kept: false },
            { origin: "template", id: 3, formula_name: "기본탕", formula_source: "가상출전" },
          ],
          unavailable: [],
        }),
    });
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "탕");

    const kept = await screen.findByRole("button", { name: "가짜탕 얹기" });
    expect(within(kept).getByText("복용주의 그대로")).toBeInTheDocument();
    expect(within(screen.getByRole("button", { name: "시험탕 얹기" })).queryByText("복용주의 그대로")).not.toBeInTheDocument();
    expect(within(screen.getByRole("button", { name: "기본탕 얹기" })).queryByText("복용주의 그대로")).not.toBeInTheDocument();
  });

  it("caution_kept가 참이어도 기본 서식(template) 후보에는 딱지를 달지 않는다", async () => {
    respond({
      "/api/formula/search": () =>
        json({
          candidates: [{ origin: "template", id: 3, formula_name: "기본탕", formula_source: null, caution_kept: true }],
          unavailable: [],
        }),
    });
    const { user } = renderPanel();

    await user.type(screen.getByLabelText("처방 불러오기"), "탕");

    const row = await screen.findByRole("button", { name: "기본탕 얹기" });
    expect(within(row).queryByText("복용주의 그대로")).not.toBeInTheDocument();
  });
});
