// 확장 대화상자 — 서버 서술(form → confirm → result)을 그리고, 되돌릴 수 없는 확인은 한 번만 보낸다.
// 글자는 전부 가짜 서술이다(성공 조건 2: 확장 고유 글자를 시험에 적지 않는다).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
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

type Body = {
  intent: string;
  inputs?: Record<string, string>;
  session: string;
  field?: string | null;
  tables?: Record<string, { key: string; cells: Record<string, string>; removed: boolean }[]>;
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const FORM = {
  kind: "form",
  title: "제목A",
  intro: "",
  blocking: [],
  fields: [{ name: "f1", kind: "text", label: "칸A", value: "값A", options: [], lookup: false, live: false }],
  buttons: { next: "", back: false, back_label: "", cancel: "" },
};
const CONFIRM = {
  kind: "confirm",
  title: "확인제목A",
  summary: [{ name: "항목A", value: "내용A" }],
  warning: "",
  confirm_label: "실행A",
};

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
const bodies: Body[] = [];
let confirmReply: () => unknown;
let startForm: unknown = FORM;
let changeReply: (body: Body) => unknown = () => ({ message: "없음" });
const TODAY = { value: "2030-01-02", label: "오늘 1/2(수)" };

beforeEach(() => {
  bodies.length = 0;
  startForm = FORM;
  fetchMock.mockReset();
  confirmReply = () => ({
    session: "",
    revision: 0,
    screen: { kind: "result", tone: "ok", title: "", message: "끝A", locked: false },
  });
  fetchMock.mockImplementation(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path !== "/api/ext/ext-a/actions/act-a/step") return json({ message: "없음" }, 404);
    const body = (await request.json()) as Body;
    bodies.push(body);
    if (body.intent === "start") {
      return json({
        session: "s1",
        revision: 0,
        screen: startForm,
        subject: { name: "홍길동", chart_no: "0001" },
        today: TODAY,
      });
    }
    if (body.intent === "change") return json(changeReply(body));
    if (body.intent === "next") return json({ session: "s1", revision: 0, screen: CONFIRM });
    if (body.intent === "confirm") return json(confirmReply());
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** openapi-fetch는 만들 때의 fetch를 쥔다 — 흉내를 끼운 뒤 모듈을 새로 읽는다. */
async function renderDialog() {
  vi.resetModules();
  const { ExtDialog } = await import("./ExtDialog");
  const { SessionProvider } = await import("@/app/session");
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionProvider>
        <MemoryRouter>
          <ExtDialog
            action={{ ext_id: "ext-a", action_id: "act-a", label: "단추A", needs: "patient" }}
            target={{ patientId: 1, pickId: null, prescriptionId: null, saved: false }}
            onClose={onClose}
          />
        </MemoryRouter>
      </SessionProvider>
    </QueryClientProvider>,
  );
  return onClose;
}

const confirmCalls = () => bodies.filter((b) => b.intent === "confirm").length;

describe("확장 대화상자", () => {
  it("form → 다음 → confirm → 확인 → result ok로 가고, 확인 요청은 한 번만 간다", async () => {
    const user = userEvent.setup();
    await renderDialog();

    // form 서술이 칸으로 그려진다
    expect(await screen.findByLabelText("칸A")).toHaveValue("값A");
    expect(screen.getByText("홍길동 · 차트번호 0001")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "다음" }));

    // 다음 요청은 칸 값을 문자열 그대로 싣는다
    expect(await screen.findByText("항목A")).toBeInTheDocument();
    expect(screen.getByText("내용A")).toBeInTheDocument();
    expect(bodies.find((b) => b.intent === "next")?.inputs).toEqual({ f1: "값A" });

    await user.click(screen.getByRole("button", { name: "실행A" }));

    expect(await screen.findByText("끝A")).toBeInTheDocument();
    expect(confirmCalls()).toBe(1);
  });

  it("confirm 응답이 결과 모름이면 경고를 보이고 확인 단추를 잠근 채 다시 보내지 않는다", async () => {
    confirmReply = () => ({
      session: "",
      revision: 0,
      screen: { kind: "result", tone: "unknown", title: "결과를 알 수 없습니다", message: "", locked: true },
    });
    const user = userEvent.setup();
    await renderDialog();
    await screen.findByLabelText("칸A");
    await user.click(screen.getByRole("button", { name: "다음" }));
    await user.click(await screen.findByRole("button", { name: "실행A" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("결과를 알 수 없습니다");
    const locked = screen.getByRole("button", { name: "실행A" });
    expect(locked).toHaveAttribute("aria-disabled", "true");
    // 머리 제목은 앞 단계 제목을 잇는다 — 결과 상자 제목을 머리에 겹쳐 쓰지 않는다(사양서 5·시안 공통 ①)
    expect(screen.getByRole("dialog", { name: "확인제목A" })).toBeInTheDocument();

    await user.click(locked);

    await waitFor(() => expect(confirmCalls()).toBe(1));
    expect(screen.getByRole("alert")).toBeInTheDocument();
  });
});

const DATE_FORM = {
  ...FORM,
  fields: [{ name: "d1", kind: "date", label: "날짜A", value: "2030-01-01", options: [], lookup: false, live: true }],
};

describe("확장 대화상자 날짜 칸(P1)", () => {
  it("날짜 칸은 브라우저 날짜 칸이고, 바꾸면 완성된 yyyy-mm-dd로 다시 조립을 묻는다", async () => {
    startForm = DATE_FORM;
    changeReply = (body) => ({
      session: "s1",
      revision: (body as unknown as { revision: number }).revision,
      screen: { ...DATE_FORM, intro: "갱신됨A" },
      today: TODAY,
    });
    await renderDialog();
    const input = await screen.findByLabelText("날짜A");

    // 글자 칸이면 "2030.1.5" 같은 표기가 그대로 나가 확장이 날짜로 읽지 못한다 — 날짜 칸이어야 한다
    expect(input).toHaveAttribute("type", "date");
    fireEvent.change(input, { target: { value: "2030-01-05" } });

    expect(await screen.findByText("갱신됨A")).toBeInTheDocument();
    const change = bodies.find((b) => b.intent === "change");
    expect(change?.inputs).toEqual({ d1: "2030-01-05" });
  });
});

const live = { options: [], lookup: false, live: true };
const plain = { options: [], lookup: false, live: false };

describe("확장 대화상자 새 부품(005-N9)", () => {
  it("today:true 날짜 칸은 오늘 단추가 칸 값을 채우고 live면 change에 그 값이 실린다", async () => {
    startForm = {
      ...FORM,
      fields: [{ name: "d1", kind: "date", label: "날짜A", value: "2030-01-01", today: true, ...live }],
    };
    changeReply = () => ({ session: "s1", revision: 0, screen: { ...(startForm as object), intro: "갱신됨A" }, today: TODAY });
    const user = userEvent.setup();
    await renderDialog();
    const input = await screen.findByLabelText("날짜A");

    await user.click(screen.getByRole("button", { name: TODAY.label }));

    await waitFor(() => expect(input).toHaveValue(TODAY.value));
    await waitFor(() => expect(bodies.some((b) => b.intent === "change")).toBe(true));
    expect(bodies.find((b) => b.intent === "change")?.inputs).toEqual({ d1: TODAY.value });
  });

  it("today:false 날짜 칸에는 오늘 단추가 없다", async () => {
    startForm = {
      ...FORM,
      fields: [{ name: "d1", kind: "date", label: "날짜A", value: "2030-01-01", today: false, ...live }],
    };
    await renderDialog();
    await screen.findByLabelText("날짜A");

    expect(screen.queryByRole("button", { name: TODAY.label })).toBeNull();
  });

  const BUTTON_FORM = (confirm_text?: string) => ({
    ...FORM,
    fields: [
      { name: "f1", kind: "text", label: "칸A", value: "값A", ...plain },
      { name: "b1", kind: "button", label: "단추B", value: "", confirm_text, ...plain },
    ],
  });

  it("폼 안 단추는 확인 창을 거치고 그만두기면 change 요청이 없다(빈 문구는 기본 문구)", async () => {
    startForm = BUTTON_FORM("");
    const user = userEvent.setup();
    await renderDialog();
    await user.click(await screen.findByRole("button", { name: "단추B" }));

    expect(await screen.findByText("이 단추는 여러 칸의 내용을 바꿉니다. 계속할까요?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "그만두기" }));

    await waitFor(() => expect(screen.queryByText("이 단추는 여러 칸의 내용을 바꿉니다. 계속할까요?")).toBeNull());
    expect(bodies.filter((b) => b.intent === "change")).toHaveLength(0);
  });

  it("폼 안 단추 계속이면 change 1건(field=단추 이름, inputs에 단추 없음)이고 응답 전엔 칸이 막힌다", async () => {
    startForm = BUTTON_FORM("문구A");
    let release: () => void = () => undefined;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    changeReply = () => ({ session: "s1", revision: 0, screen: BUTTON_FORM("문구A"), today: TODAY });
    const user = userEvent.setup();
    await renderDialog();
    const orig = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request: Request) => {
      const body = (await request.clone().json()) as Body;
      if (body.intent === "change") await gate;
      return orig(request);
    });
    await user.click(await screen.findByRole("button", { name: "단추B" }));
    expect(await screen.findByText("문구A")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "계속" }));

    expect(await screen.findByRole("button", { name: "불러오는 중…" })).toBeInTheDocument();
    expect(screen.getByLabelText("칸A")).toBeDisabled();

    release();
    await waitFor(() => expect(screen.getByLabelText("칸A")).toBeEnabled());
    const changes = bodies.filter((b) => b.intent === "change");
    expect(changes).toHaveLength(1);
    expect(changes[0]?.field).toBe("b1");
    expect(changes[0]?.inputs).toEqual({ f1: "값A" });
  });

  it("표는 열·줄대로 그려지고 고친 셀과 빼기 표시가 tables로 실리며 inputs에는 표가 없다", async () => {
    startForm = {
      ...FORM,
      fields: [
        { name: "f1", kind: "text", label: "칸A", value: "값A", ...plain },
        {
          name: "t1",
          kind: "table",
          label: "표A",
          value: "",
          columns: [
            { name: "c1", label: "열A", readonly: false },
            { name: "c2", label: "열B", readonly: true },
          ],
          rows: [
            { key: "k1", cells: ["가", "고정1"], removed: false },
            { key: "k2", cells: ["나", "고정2"], removed: false },
          ],
          ...plain,
        },
      ],
    };
    const user = userEvent.setup();
    await renderDialog();
    const first = await screen.findByLabelText("열A 1");
    expect(screen.getByLabelText("열A 2")).toHaveValue("나");
    expect(screen.queryByLabelText("열B 1")).toBeNull();
    expect(screen.getByText("고정2")).toBeInTheDocument();

    await user.clear(first);
    await user.type(first, "다");
    await user.click(screen.getByRole("checkbox", { name: "2번째 줄 빼기" }));
    await user.click(screen.getByRole("button", { name: "다음" }));

    await screen.findByText("항목A");
    const next = bodies.find((b) => b.intent === "next");
    expect(next?.inputs).toEqual({ f1: "값A" });
    expect(next?.tables).toEqual({
      t1: [
        { key: "k1", cells: { c1: "다", c2: "고정1" }, removed: false },
        { key: "k2", cells: { c1: "나", c2: "고정2" }, removed: true },
      ],
    });
  });

  it("여러 줄 칸은 12줄로 그려진다", async () => {
    startForm = { ...FORM, fields: [{ name: "m1", kind: "textarea", label: "메모A", value: "", ...plain }] };
    await renderDialog();

    expect(await screen.findByLabelText("메모A")).toHaveAttribute("rows", "12");
  });
});
