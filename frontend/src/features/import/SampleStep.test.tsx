// 샘플 단계 — 다리 없는 개발 실행 경로(파일 올리기). 서버는 fetch 흉내로 대신한다.
import { act, render, screen, waitFor, within } from "@testing-library/react";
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

import { FIELDS } from "./fields";

const GUESS = {
  fields: { date: "B1", chart_no: "B2", name: "B3", formula_name: "B4" },
  items: { start_row: 5, end_row: 6, herb_name: "A", processing: null, don: "B", gram: null },
};

function cell(r: number, c: number, text: string) {
  return { r, c, text };
}

const SAMPLE = {
  display: "sample-1.xlsx",
  grid: {
    rows: 6,
    cols: 3,
    col_widths_px: [80, 80, 80],
    row_heights_px: [24, 24, 24, 24, 24, 24],
    merges: [],
    cells: [
      cell(1, 1, "날짜"),
      cell(1, 2, "2026.10.4"),
      cell(2, 1, "차트번호"),
      cell(2, 2, "0001"),
      cell(3, 1, "이름"),
      cell(3, 2, "홍길동"),
      cell(3, 3, "다른칸"),
      cell(4, 1, "처방명"),
      cell(4, 2, "가미소요산"),
      cell(5, 1, "감초"),
      cell(5, 2, "2"),
      cell(6, 1, "당귀"),
      cell(6, 2, "3"),
    ],
    truncated: false,
  },
  guess: GUESS,
  guess_source: "labels",
  problem: null,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

type ResolveBody = { mapping: { fields: Record<string, string>; items: unknown }; revision: number };

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();
/** 샘플 해석 요청에 답하는 쪽. 시험이 바꿔 낄 수 있다. */
let onResolve: (body: ResolveBody) => Promise<Response>;
let onTemplate: () => Response;

const echoResolve = async (body: ResolveBody) => json({ revision: body.revision, fields: [], labels: [] });

beforeEach(() => {
  onResolve = echoResolve;
  onTemplate = () => json({ mapping: GUESS, labels: [], saved_at: "10:00" });
  fetchMock.mockReset();
  fetchMock.mockImplementation(async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/import/sample/upload") return json({});
    if (pathname === "/api/import/sample") return json(SAMPLE);
    if (pathname === "/api/import/sample/resolve") return onResolve((await request.json()) as ResolveBody);
    if (pathname === "/api/import/template") return onTemplate();
    return json({ message: "없음" }, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

async function renderStep(onSaved: (template: unknown) => void = () => undefined) {
  // openapi-fetch는 클라이언트를 만들 때의 fetch를 붙든다 — 흉내 낸 fetch를 건 뒤에 모듈을 새로 읽는다.
  vi.resetModules();
  const { SampleStep } = await import("./SampleStep");
  render(<SampleStep onSaved={onSaved} />);
}

async function uploadSample(user: ReturnType<typeof userEvent.setup>) {
  const file = new File(["x"], "sample-1.xlsx", {
    type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  });
  await user.upload(screen.getByLabelText("샘플 파일"), file);
  await screen.findByRole("group", { name: "샘플 칸" });
}

const fieldList = () => screen.getByRole("list", { name: "항목" });
const fieldRow = (label: RegExp) => within(fieldList()).getByRole("button", { name: label });
const gridCell = (name: string) => screen.getByRole("button", { name });

describe("샘플 올리기", () => {
  it("올린 샘플의 칸을 그리고 짐작한 칸을 항목 색으로 칠하며 항목 목록에 칸 주소와 글자를 보인다", async () => {
    const user = userEvent.setup();
    await renderStep();

    await uploadSample(user);

    expect(screen.getByText("sample-1.xlsx")).toBeInTheDocument();
    expect(gridCell("B2")).toHaveTextContent("0001");
    const color = (key: string) => FIELDS.find((f) => f.key === key)!.color;
    expect(gridCell("B1")).toHaveStyle({ background: color("date") });
    expect(gridCell("B2")).toHaveStyle({ background: color("chart_no") });
    expect(gridCell("B3")).toHaveStyle({ background: color("name") });
    // 짐작하지 않은 칸은 항목 색이 아니다.
    expect(gridCell("C3")).not.toHaveStyle({ background: color("name") });
    // 항목 목록 — 칸 주소와 그 칸의 글자.
    expect(fieldRow(/^이름 \*/)).toHaveTextContent("B3 홍길동");
    expect(fieldRow(/^차트번호 \*/)).toHaveTextContent("B2 0001");
    expect(fieldRow(/^약재 이름 열\s*A5/)).toHaveTextContent("A5~A6 감초");
    expect(fieldRow(/^약재 표 끝 줄/)).toHaveTextContent("6행");
    // 짐작하지 못한 항목은 「칸 없음」이다.
    expect(fieldRow(/^출전/)).toHaveTextContent("칸 없음");
  });

  it("서버가 샘플에 문제가 있다고 하면 그 문장을 보이고 칸 맞추기 화면은 열지 않는다", async () => {
    const user = userEvent.setup();
    fetchMock.mockImplementation(async (request: Request) => {
      const { pathname } = new URL(request.url);
      if (pathname === "/api/import/sample/upload") return json({});
      if (pathname === "/api/import/sample") return json({ ...SAMPLE, problem: "값이 있는 시트가 둘 이상입니다." });
      return json({ message: "없음" }, 404);
    });
    await renderStep();

    await user.upload(screen.getByLabelText("샘플 파일"), new File(["x"], "sample-1.xlsx"));

    expect(await screen.findByText("값이 있는 시트가 둘 이상입니다.")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "샘플 칸" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "샘플 템플릿 저장" })).not.toBeInTheDocument();
  });
});

describe("칸 옮기기", () => {
  it("항목을 고르고 다른 칸을 누르면 목록의 칸 주소·글자가 바로 바뀌고 해석 요청에 새 칸이 실린다", async () => {
    const user = userEvent.setup();
    const bodies: ResolveBody[] = [];
    onResolve = async (body) => {
      bodies.push(body);
      return echoResolve(body);
    };
    await renderStep();
    await uploadSample(user);
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]?.mapping.fields.name).toBe("B3");

    await user.click(fieldRow(/^이름 \*/));
    await user.click(gridCell("C3"));

    // 서버 응답을 기다리지 않고 곧바로 바뀐다 — 응답은 echo라 해석 값이 없다.
    expect(fieldRow(/^이름 \*/)).toHaveTextContent("C3 다른칸");
    expect(fieldRow(/^이름 \*/)).not.toHaveTextContent("B3");
    expect(gridCell("C3")).toHaveStyle({ background: FIELDS.find((f) => f.key === "name")!.color });
    expect(gridCell("B3")).not.toHaveStyle({ background: FIELDS.find((f) => f.key === "name")!.color });
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]?.mapping.fields.name).toBe("C3");
    expect(bodies[1]?.mapping.fields.chart_no).toBe("B2");
    expect(bodies[1]!.revision).toBeGreaterThan(bodies[0]!.revision);
  });

  it("다른 항목이 있던 칸에 놓으면 앞의 항목은 칸 없음이 된다", async () => {
    const user = userEvent.setup();
    await renderStep();
    await uploadSample(user);

    await user.click(fieldRow(/^이름 \*/));
    await user.click(gridCell("B2")); // 차트번호 칸

    expect(fieldRow(/^이름 \*/)).toHaveTextContent("B2 0001");
    expect(fieldRow(/^차트번호 \*/)).toHaveTextContent("칸 없음");
  });

  it("항목을 고르지 않고 칸을 누르면 아무것도 바뀌지 않는다", async () => {
    const user = userEvent.setup();
    await renderStep();
    await uploadSample(user);

    await user.click(gridCell("C3"));

    expect(fieldRow(/^이름 \*/)).toHaveTextContent("B3 홍길동");
  });

  it("늦게 온 옛 판 해석 응답은 반영하지 않는다", async () => {
    const user = userEvent.setup();
    const pending: Array<(r: Response) => void> = [];
    const bodies: ResolveBody[] = [];
    // 첫 요청(판 1)은 붙들어 두고, 둘째 요청(판 2)만 곧바로 답한다.
    onResolve = (body) => {
      bodies.push(body);
      if (bodies.length === 1) return new Promise<Response>((resolve) => pending.push(resolve));
      return Promise.resolve(
        json({
          revision: body.revision,
          fields: [{ key: "name", cell: "C3", text: "다른칸", value: "새값", problem: null }],
          labels: [],
        }),
      );
    };
    await renderStep();
    await uploadSample(user);
    await waitFor(() => expect(bodies).toHaveLength(1));
    await user.click(fieldRow(/^이름 \*/));
    await user.click(gridCell("C3"));
    expect(await screen.findByText("→ 새값")).toBeInTheDocument();

    // 옛 판(1)의 응답이 이제야 온다. 지금 칸(C3)에 대한 해석처럼 생겼지만 판 번호가 옛것이다.
    await act(async () => {
      pending[0]?.(
        json({
          revision: bodies[0]!.revision,
          fields: [{ key: "name", cell: "C3", text: "다른칸", value: "옛값", problem: null }],
          labels: [{ for: "name", cell: "A3", text: "옛 이름표" }],
        }),
      );
      await new Promise((resolve) => setTimeout(resolve, 30));
    });

    expect(screen.queryByText("→ 옛값")).not.toBeInTheDocument();
    expect(screen.queryByText(/옛 이름표/)).not.toBeInTheDocument();
    expect(screen.getByText("→ 새값")).toBeInTheDocument();
  });
});

describe("샘플 템플릿 저장", () => {
  it("서버가 422로 거절하면 사유 목록을 보이고 저장 알림은 부르지 않는다", async () => {
    const user = userEvent.setup();
    const onSaved = vi.fn();
    onTemplate = () => json({ message: "저장할 수 없습니다.", problems: ["날짜 칸이 비었습니다.", "이름 칸이 비었습니다."] }, 422);
    await renderStep(onSaved);
    await uploadSample(user);

    await user.click(screen.getByRole("button", { name: "샘플 템플릿 저장" }));

    expect(await screen.findByText("저장할 수 없습니다.")).toBeInTheDocument();
    expect(screen.getByText("날짜 칸이 비었습니다.")).toBeInTheDocument();
    expect(screen.getByText("이름 칸이 비었습니다.")).toBeInTheDocument();
    expect(onSaved).not.toHaveBeenCalled();
  });

  it("저장되면 서버가 돌려준 템플릿을 onSaved로 넘기고 현재 대응을 본문에 싣는다", async () => {
    const user = userEvent.setup();
    const onSaved = vi.fn();
    const saved = { mapping: GUESS, labels: [], saved_at: "10:00" };
    onTemplate = () => json(saved);
    await renderStep(onSaved);
    await uploadSample(user);
    await user.click(fieldRow(/^이름 \*/));
    await user.click(gridCell("C3"));

    await user.click(screen.getByRole("button", { name: "샘플 템플릿 저장" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalledWith(saved));
    expect(await screen.findByText(/샘플 템플릿을 저장했습니다/)).toBeInTheDocument();
    const put = fetchMock.mock.calls.map(([r]) => r).find((r) => r.method === "PUT");
    const body = (await put?.json()) as { mapping: { fields: Record<string, string> } };
    expect(body.mapping.fields.name).toBe("C3");
  });
});
