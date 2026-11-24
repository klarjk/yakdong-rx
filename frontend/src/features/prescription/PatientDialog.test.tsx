// 환자 찾기 대화상자 — 차트번호 없이 이름만 넣으면 이름으로 먼저 찾는다. 서버는 fetch 흉내로 대신한다.
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});

const HONG_A = { id: 1, chart_no: "0001", name: "홍길동" };
const HONG_B = { id: 2, chart_no: "0002", name: "홍길동" };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
let searchRows: Array<typeof HONG_A> = [];

function callsTo(method: string, path: string): Request[] {
  return fetchMock.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === method && new URL(r.url).pathname === path);
}

beforeEach(() => {
  searchRows = [HONG_A, HONG_B];
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const path = new URL(request.url).pathname;
    if (request.method === "GET" && path === "/api/patients") {
      return json({ patients: searchRows.map((patient) => ({ patient, last_date: null })), more: false });
    }
    if (request.method === "GET" && path === "/api/patients/lookup") {
      return json({ status: "not_found", patient: null });
    }
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function renderPreset(preset: import("./PatientDialog").PatientPreset) {
  vi.resetModules();
  const { PatientDialog } = await import("./PatientDialog");
  const onPick = vi.fn();
  render(<PatientDialog open preset={preset} onCancel={() => undefined} onPick={onPick} />);
  return { onPick };
}

async function renderDialog() {
  // openapi-fetch는 클라이언트를 만들 때의 fetch를 붙든다 — 흉내 낸 fetch를 건 뒤에 모듈을 새로 읽는다.
  vi.resetModules();
  const { PatientDialog } = await import("./PatientDialog");
  const onPick = vi.fn();
  render(<PatientDialog open onCancel={() => undefined} onPick={onPick} />);
  return { onPick };
}

describe("환자 찾기 대화상자", () => {
  it("차트번호 없이 이름만 넣고 찾으면 이름으로 찾아 후보를 보이고 새 등록을 묻지 않는다", async () => {
    const user = userEvent.setup();
    const { onPick } = await renderDialog();

    await user.type(screen.getByLabelText("이름"), "홍길동");
    await user.click(screen.getByRole("button", { name: "찾기" }));

    const pickB = await screen.findByRole("button", { name: /0002/ });
    expect(screen.getByRole("button", { name: /0001/ })).toBeInTheDocument();
    expect(callsTo("GET", "/api/patients").map((r) => new URL(r.url).searchParams.get("q"))).toEqual(["홍길동"]);
    expect(callsTo("GET", "/api/patients/lookup")).toHaveLength(0);
    expect(screen.queryByRole("button", { name: "새로 등록" })).not.toBeInTheDocument();

    await user.click(pickB);
    expect(onPick).toHaveBeenCalledWith(HONG_B);
  });

  it("후보를 띄운 뒤 입력을 고치면 후보를 거둔다", async () => {
    const user = userEvent.setup();
    await renderDialog();

    await user.type(screen.getByLabelText("이름"), "홍길동");
    await user.click(screen.getByRole("button", { name: "찾기" }));
    await screen.findByRole("button", { name: /0001/ });

    await user.type(screen.getByLabelText("이름"), "이");
    expect(screen.queryByRole("button", { name: /0001/ })).not.toBeInTheDocument();
  });

  it("이름으로 찾은 환자가 없으면 차트번호를 넣으라고 알리고 새 등록 단계로 가지 않는다", async () => {
    searchRows = [];
    const user = userEvent.setup();
    await renderDialog();

    await user.type(screen.getByLabelText("이름"), "홍길동");
    await user.click(screen.getByRole("button", { name: "찾기" }));

    expect(await screen.findByText(/차트번호를 넣어/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "새로 등록" })).not.toBeInTheDocument();
  });

  it("차트번호를 넣으면 차트번호로 찾고, 없으면 새로 등록할지 묻는다", async () => {
    const user = userEvent.setup();
    await renderDialog();

    await user.type(screen.getByLabelText("차트번호"), "0009");
    await user.type(screen.getByLabelText("이름"), "홍길동");
    await user.click(screen.getByRole("button", { name: "찾기" }));

    expect(await screen.findByRole("button", { name: "새로 등록" })).toBeInTheDocument();
    await waitFor(() => expect(callsTo("GET", "/api/patients/lookup")).toHaveLength(1));
    expect(callsTo("GET", "/api/patients")).toHaveLength(0);
  });

  it("후보를 미리 받아 열면 찾기 없이 후보가 보이고 누르면 그 환자를 고른다", async () => {
    const user = userEvent.setup();
    const { onPick } = await renderPreset({ kind: "choose", patients: [HONG_A, HONG_B], more: false });

    const pickB = await screen.findByRole("button", { name: /0002/ });
    expect(screen.queryByText(/차트번호나 이름으로 찾습니다/)).not.toBeInTheDocument();

    await user.click(pickB);

    expect(onPick).toHaveBeenCalledWith(HONG_B);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("후보가 더 있으면 차트번호로 찾으라는 안내가 함께 보인다", async () => {
    await renderPreset({ kind: "choose", patients: [HONG_A, HONG_B], more: true });

    expect(await screen.findByText(/더 있습니다/)).toBeInTheDocument();
  });

  it("못 찾았다는 뜻으로 열면 안내가 보이고 새 등록 단계가 아니다", async () => {
    const { NOT_FOUND } = await import("./PatientDialog");
    await renderPreset({ kind: "none", term: "" });

    expect(await screen.findByText(NOT_FOUND)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "새로 등록" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "찾기" })).toBeInTheDocument();
  });

  it("못 찾은 검색어가 숫자면 차트번호 칸에, 아니면 이름 칸에 채워 연다", async () => {
    await renderPreset({ kind: "none", term: "0009" });
    expect(await screen.findByLabelText("차트번호")).toHaveValue("0009");
    expect(screen.getByLabelText("이름")).toHaveValue("");
  });

  it("못 찾은 검색어가 이름이면 이름 칸에 채워 연다", async () => {
    await renderPreset({ kind: "none", term: "홍길순" });
    expect(await screen.findByLabelText("이름")).toHaveValue("홍길순");
    expect(screen.getByLabelText("차트번호")).toHaveValue("");
  });
});
