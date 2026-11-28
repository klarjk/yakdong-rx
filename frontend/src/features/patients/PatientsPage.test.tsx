// 환자 화면 — 목록·찾기·처방 쓰기 이동·등록·고치기. 서버는 fetch 흉내로 대신한다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";


// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});

type Row = { patient: { id: number; chart_no: string; name: string }; last_date: string | null };

const ROW_A: Row = { patient: { id: 1, chart_no: "0001", name: "홍길동" }, last_date: "2026.9.30" };
const ROW_B: Row = { patient: { id: 2, chart_no: "0002", name: "홍길동" }, last_date: null };

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

/** 찾기 요청에서 서버에 간 q 값들(받은 순서). */
function queries(): string[] {
  return fetchMock.mock.calls
    .map(([r]) => new URL(r.url))
    .filter((u) => u.pathname === "/api/patients")
    .map((u) => u.searchParams.get("q") ?? "<없음>");
}

function listCalls(): Request[] {
  return fetchMock.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === "GET" && new URL(r.url).pathname === "/api/patients");
}

function callsTo(method: string, path: string): Request[] {
  return fetchMock.mock.calls
    .map(([r]) => r)
    .filter((r) => r.method === method && new URL(r.url).pathname === path);
}

function listResponse(patients: Row[], more = false) {
  return json({ patients, more });
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    if (request.method === "GET" && new URL(request.url).pathname === "/api/patients") {
      return listResponse([ROW_A, ROW_B]);
    }
    return json({ message: "없음" }, 404);
  });
  // 차트번호 충돌 띠의 조회는 따로 답한다 — 개별 시험의 흉내·호출 횟수 단언에 섞이지 않게.
  vi.stubGlobal("fetch", (request: Request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/patients/chart-no-conflicts") return Promise.resolve(conflicts());
    // 처방 묶음의 찾기는 따로 답한다 — 환자 묶음 시험의 흉내·호출 횟수 단언에 섞이지 않게.
    if (path === "/api/prescription/find") return Promise.resolve(json({ rows: [], more: false, period: { start: null, end: null } }));
    return fetchMock(request);
  });
});

/** 충돌 띠 조회의 응답. 기본은 묶음 없음. */
let conflicts: () => Response = () => json({ groups: [] });
afterEach(() => {
  conflicts = () => json({ groups: [] });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function Where() {
  const location = useLocation();
  return <p data-testid="where">{`${location.pathname}${location.search}`}</p>;
}

async function renderPage() {
  // openapi-fetch는 클라이언트를 만들 때의 fetch를 붙든다 — 흉내 낸 fetch를 건 뒤에 모듈을 새로 읽는다.
  vi.resetModules();
  const { default: PatientsPage } = await import("./PatientsPage");
  const { CompareProvider } = await import("@/features/compare/state");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <CompareProvider>
        <MemoryRouter initialEntries={["/patients"]}>
          <Routes>
            <Route path="/patients" element={<PatientsPage />} />
            <Route path="/prescription" element={<Where />} />
          </Routes>
        </MemoryRouter>
      </CompareProvider>
    </QueryClientProvider>,
  );
}

describe("환자 목록", () => {
  it("첫 화면은 빈 질의로 목록을 불러 차트번호·이름·마지막 처방일을 보이고 없으면 처방 없음을 보인다", async () => {
    await renderPage();

    expect(await screen.findByText("0001")).toBeInTheDocument();
    expect(screen.getByText("2026.9.30")).toBeInTheDocument();
    expect(screen.getByText("0002")).toBeInTheDocument();
    expect(screen.getByText("처방 없음")).toBeInTheDocument();
    expect(queries()[0]).toBe("");
  });

  it("같은 이름이 둘이면 둘 다 보인다", async () => {
    await renderPage();

    await screen.findByText("0001");

    expect(screen.getAllByText("홍길동")).toHaveLength(2);
  });

  it("찾기 칸에 친 글자는 다듬지 않고 기다림 뒤에 q로 서버에 간다", async () => {
    const user = userEvent.setup();
    await renderPage();
    await screen.findByText("0001");

    await user.type(screen.getByRole("searchbox", { name: "찾기" }), " 0012");

    await waitFor(() => expect(queries()).toContain(" 0012"));
    // 치는 도중의 글자마다 요청을 보내지 않는다.
    expect(queries().filter((q) => q !== "" && q !== " 0012")).toEqual([]);
  });

  it("질의가 있는데 결과가 없으면 찾는 환자가 없다고 알린다", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (request: Request) => {
      const q = new URL(request.url).searchParams.get("q");
      return listResponse(q ? [] : [ROW_A]);
    });
    await renderPage();
    await screen.findByText("0001");

    await user.type(screen.getByRole("searchbox", { name: "찾기" }), "없는사람");

    expect(await screen.findByText("찾는 환자가 없습니다")).toBeInTheDocument();
  });

  it("빈 질의에 결과가 없으면 등록된 환자가 없다고 알린다", async () => {
    fetchMock.mockImplementation(async () => listResponse([]));
    await renderPage();

    expect(await screen.findByText("등록된 환자가 없습니다.")).toBeInTheDocument();
  });

  it("더 있다고 하면 앞의 N명만 보인다는 문장을 보인다", async () => {
    fetchMock.mockImplementation(async () => listResponse([ROW_A, ROW_B], true));
    await renderPage();

    expect(await screen.findByText(/앞의 2명만 보입니다/)).toBeInTheDocument();
  });

  it("더 없으면 앞의 N명만 보인다는 문장을 보이지 않는다", async () => {
    await renderPage();
    await screen.findByText("0001");

    expect(screen.queryByText(/명만 보입니다/)).not.toBeInTheDocument();
  });

  it("처방 쓰기를 누르면 그 환자 번호를 달고 처방전 화면으로 간다", async () => {
    const user = userEvent.setup();
    await renderPage();
    await screen.findByText("0001");

    await user.click(screen.getByRole("button", { name: "0002 홍길동 처방 쓰기" }));

    expect(await screen.findByTestId("where")).toHaveTextContent("/prescription?patient=2");
  });
});

describe("환자 등록", () => {
  async function openRegister(user: ReturnType<typeof userEvent.setup>) {
    await renderPage();
    await screen.findByText("0001");
    await user.click(screen.getByRole("button", { name: "새 환자 등록" }));
    return screen.findByRole("button", { name: "등록" });
  }

  it("차트번호를 문자열 그대로 보내고 성공하면 대화상자가 닫히며 등록 알림을 보인다", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (request: Request) => {
      if (request.method === "POST") return json({ id: 7, chart_no: "0123", name: "김철수" }, 201);
      return listResponse([ROW_A]);
    });
    const confirm = await openRegister(user);

    await user.type(screen.getByLabelText("차트번호"), "0123");
    await user.type(screen.getByLabelText("이름"), "김철수");
    await user.click(confirm);

    expect(await screen.findByText("등록했습니다 — 0123 김철수")).toBeInTheDocument();
    const posts = callsTo("POST", "/api/patients");
    expect(posts).toHaveLength(1);
    expect(await posts.at(0)?.json()).toEqual({ chart_no: "0123", name: "김철수" });
    expect(screen.queryByRole("button", { name: "등록" })).not.toBeInTheDocument();
  });

  it("차트번호 때문에 거절되면 대화상자가 열린 채 차트번호 칸에 문장을 단다", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (request: Request) => {
      if (request.method === "POST") {
        return json({ message: "이미 있는 차트번호입니다.", field: "chart_no" }, 422);
      }
      return listResponse([ROW_A]);
    });
    const confirm = await openRegister(user);

    await user.type(screen.getByLabelText("차트번호"), "0001");
    await user.type(screen.getByLabelText("이름"), "김철수");
    await user.click(confirm);

    expect(await screen.findByText("이미 있는 차트번호입니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("차트번호")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("이름")).not.toHaveAttribute("aria-invalid");
    expect(screen.getByRole("button", { name: "등록" })).toBeInTheDocument();
  });

  it("이름 때문에 거절되면 이름 칸에 문장을 단다", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (request: Request) => {
      if (request.method === "POST") return json({ message: "이름을 넣어 주세요.", field: "name" }, 422);
      return listResponse([ROW_A]);
    });
    const confirm = await openRegister(user);

    await user.type(screen.getByLabelText("차트번호"), "0123");
    await user.click(confirm);

    expect(await screen.findByText("이름을 넣어 주세요.")).toBeInTheDocument();
    expect(screen.getByLabelText("이름")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("차트번호")).not.toHaveAttribute("aria-invalid");
  });

  it("요청 중에는 확인 단추가 막히고 응답이 오기 전에는 대화상자가 닫히지 않는다", async () => {
    const user = userEvent.setup();
    let release: (r: Response) => void = () => undefined;
    const pending = new Promise<Response>((resolve) => {
      release = resolve;
    });
    fetchMock.mockImplementation(async (request: Request) => {
      if (request.method === "POST") return pending;
      return listResponse([ROW_A]);
    });
    const confirm = await openRegister(user);
    await user.type(screen.getByLabelText("차트번호"), "0123");
    await user.type(screen.getByLabelText("이름"), "김철수");

    await user.click(confirm);

    await waitFor(() => expect(screen.getByRole("button", { name: "등록" })).toBeDisabled());
    expect(screen.getByLabelText("이름")).toBeInTheDocument();
    expect(screen.queryByText(/등록했습니다/)).not.toBeInTheDocument();

    release(json({ id: 7, chart_no: "0123", name: "김철수" }, 201));
    expect(await screen.findByText("등록했습니다 — 0123 김철수")).toBeInTheDocument();
    expect(callsTo("POST", "/api/patients")).toHaveLength(1);
  });
});

describe("환자별 처방 목록", () => {
  const ENTRIES = [
    { id: 11, date: "2026.9.30", formula_name: "가미소요산" },
    { id: 10, date: "2026.9.1", formula_name: "보중익기탕" },
  ];

  function serve(prescriptions: () => Response) {
    fetchMock.mockImplementation(async (request: Request) => {
      const { pathname } = new URL(request.url);
      if (pathname === "/api/prescription/patient/1") return prescriptions();
      return listResponse([ROW_A, ROW_B]);
    });
  }

  async function openList(user: ReturnType<typeof userEvent.setup>) {
    await renderPage();
    await screen.findByText("0001");
    await user.click(screen.getByRole("button", { name: "0001 홍길동 처방 목록" }));
  }

  it("처방 목록을 처방일·처방명으로 보이고 열기를 누르면 그 처방 번호로 처방전 화면에 간다", async () => {
    const user = userEvent.setup();
    serve(() => json({ entries: ENTRIES, total: 2 }));
    await openList(user);

    expect(await screen.findByText("가미소요산")).toBeInTheDocument();
    expect(screen.getByText("보중익기탕")).toBeInTheDocument();
    expect(screen.queryByText(/건만 보입니다/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "2026.9.1 보중익기탕 처방 열기" }));

    expect(await screen.findByTestId("where")).toHaveTextContent("/prescription?id=10");
  });

  it("전체 건수가 보인 건수보다 많으면 최근 N건만 보인다는 문장을 보인다", async () => {
    const user = userEvent.setup();
    serve(() => json({ entries: ENTRIES, total: 5 }));
    await openList(user);

    expect(await screen.findByText("최근 2건만 보입니다(모두 5건).")).toBeInTheDocument();
  });

  it("새 처방 쓰기를 누르면 그 환자 번호를 달고 처방전 화면으로 간다", async () => {
    const user = userEvent.setup();
    serve(() => json({ entries: ENTRIES, total: 2 }));
    await openList(user);
    await screen.findByText("가미소요산");

    await user.click(screen.getByRole("button", { name: "새 처방 쓰기" }));

    expect(await screen.findByTestId("where")).toHaveTextContent("/prescription?patient=1");
  });

  it("닫기를 누르면 대화상자가 닫힌다", async () => {
    const user = userEvent.setup();
    serve(() => json({ entries: ENTRIES, total: 2 }));
    await openList(user);
    await screen.findByText("가미소요산");

    await user.click(screen.getByRole("button", { name: "닫기" }));

    await waitFor(() => expect(screen.queryByText("가미소요산")).not.toBeInTheDocument());
  });

  it("목록이 비면 저장한 처방이 없다고 알린다", async () => {
    const user = userEvent.setup();
    serve(() => json({ entries: [], total: 0 }));
    await openList(user);

    expect(await screen.findByText("저장한 처방이 없습니다.")).toBeInTheDocument();
  });

  it("서버가 오류를 주면 처방 목록을 읽지 못했다고 알린다", async () => {
    const user = userEvent.setup();
    serve(() => json({ message: "없음" }, 404));
    await openList(user);

    expect(await screen.findByText("처방 목록을 읽지 못했습니다.")).toBeInTheDocument();
    expect(screen.queryByText("저장한 처방이 없습니다.")).not.toBeInTheDocument();
  });
});

describe("차트번호 정리 띠", () => {
  // 앞의 0을 정리하면 같은 번호가 되는 두 환자 — 서버가 묶음으로 알려 준다.
  const GROUP = [
    { id: 1, chart_no: "0001", name: "홍길동" },
    { id: 3, chart_no: "001", name: "홍길순" },
  ];

  it("묶음이 있으면 띠와 환자마다의 고치기 단추를 보이고, 누르면 그 환자의 고치기 대화상자가 열린다", async () => {
    const user = userEvent.setup();
    conflicts = () => json({ groups: [GROUP] });
    await renderPage();
    await screen.findByText("0002");

    expect(await screen.findByText(/같은 번호가 된 환자 1묶음/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "차트번호 정리 — 0001 홍길동 고치기" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "차트번호 정리 — 001 홍길순 고치기" }));

    expect(await screen.findByLabelText("이름")).toHaveValue("홍길순");
    expect(screen.getByLabelText("차트번호")).toHaveValue("001");
    expect(screen.getByRole("button", { name: "고치기" })).toBeInTheDocument();
  });

  it("묶음이 둘이면 묶음 수를 보인다", async () => {
    conflicts = () =>
      json({
        groups: [
          GROUP,
          [
            { id: 4, chart_no: "0007", name: "김철수" },
            { id: 5, chart_no: "07", name: "김영희" },
          ],
        ],
      });
    await renderPage();

    expect(await screen.findByText(/같은 번호가 된 환자 2묶음/)).toBeInTheDocument();
  });

  it("묶음이 0이면 띠를 보이지 않는다", async () => {
    const asked = vi.fn(() => json({ groups: [] }));
    conflicts = asked;
    await renderPage();
    await screen.findByText("0001");

    // 조회가 끝나고 응답이 반영될 때까지 기다린 뒤에 없음을 본다.
    await waitFor(() => expect(asked).toHaveBeenCalled());
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 30));
    });

    expect(screen.queryByText(/같은 번호가 된 환자/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /차트번호 정리/ })).not.toBeInTheDocument();
  });
});

describe("환자 고치기", () => {
  it("기존 값이 채워진 대화상자에서 이름을 바꿔 고치면 그 환자 번호로 PUT을 보낸다", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (request: Request) => {
      if (request.method === "PUT") return json({ id: 1, chart_no: "0001", name: "홍길순" });
      return listResponse([ROW_A]);
    });
    await renderPage();
    await screen.findByText("0001");

    await user.click(screen.getByRole("button", { name: "0001 홍길동 고치기" }));
    const nameField = await screen.findByLabelText("이름");
    expect(screen.getByLabelText("차트번호")).toHaveValue("0001");
    expect(nameField).toHaveValue("홍길동");
    await user.clear(nameField);
    await user.type(nameField, "홍길순");
    await user.click(screen.getByRole("button", { name: "고치기" }));

    expect(await screen.findByText("고쳤습니다 — 0001 홍길순")).toBeInTheDocument();
    const puts = callsTo("PUT", "/api/patients/1");
    expect(puts).toHaveLength(1);
    expect(await puts.at(0)?.json()).toEqual({ chart_no: "0001", name: "홍길순" });
    expect(listCalls().length).toBeGreaterThan(0);
  });
});
