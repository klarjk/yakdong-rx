// 확장 대화상자 — 서버 서술(form → confirm → result)을 그리고, 되돌릴 수 없는 확인은 한 번만 보낸다.
// 글자는 전부 가짜 서술이다(성공 조건 2: 확장 고유 글자를 시험에 적지 않는다).
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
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

type Body = { intent: string; inputs?: Record<string, string>; session: string };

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

beforeEach(() => {
  bodies.length = 0;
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
      return json({ session: "s1", revision: 0, screen: FORM, subject: { name: "홍길동", chart_no: "0001" } });
    }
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
