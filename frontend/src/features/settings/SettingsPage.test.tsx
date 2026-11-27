// 설정 화면 — 친 문자열이 그대로 오가고, 서버의 422 사유가 칸 아래에 붙고, 경로 칸의 null(앱 기본값)과
// 빈 문자열이 구분되며, 늦게 온 옛 파일 이름 예시가 반영되지 않는지를 본다.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { canChooseFolder, chooseFolder } from "@/api/bridge";

// jsdom의 Request는 상대 주소를 풀지 못한다 — 기준 주소를 둔 클라이언트로 바꿔 낀다. 토큰 다리는 뺀다.
vi.mock("@/api/client", async () => {
  const createClient = (await import("openapi-fetch")).default;
  return {
    api: createClient({ baseUrl: "http://127.0.0.1" }),
    onAuthFailure: () => () => undefined,
  };
});
vi.mock("@/api/bridge", () => ({ setDirty: vi.fn(), canChooseFolder: vi.fn(() => false), chooseFolder: vi.fn() }));

const KINDS = [
  { slot: 1, name: "탕약", chub_count: "20", dose_cc: "120", po_count: "40" },
  { slot: 2, name: "환약", chub_count: "10", dose_cc: "0", po_count: "0" },
  { slot: 3, name: "", chub_count: "", dose_cc: "", po_count: "" },
  { slot: 4, name: "", chub_count: "", dose_cc: "", po_count: "" },
  { slot: 5, name: "", chub_count: "", dose_cc: "", po_count: "" },
];

function settingsOut(patch: Record<string, unknown> = {}) {
  return {
    don_to_gram: "3.75",
    liquid1_coef: "1.5",
    liquid1_const: "0",
    liquid2_coef: "0",
    liquid2_const: "0",
    liquid2_enabled: true,
    auto_calc_default: true,
    payment_print: true,
    mono_print: false,
    export_dir: "/home/hong/out",
    default_export_dir: "/home/hong/default-out",
    template_path: null,
    name_format: "{날짜}_{이름}",
    name_example: "20261004_홍길동",
    kinds: KINDS,
    boot: {
      app_dir: "/home/hong/app",
      db_path: "/home/hong/app/rx.db",
      port: null,
      backup_dir: "/home/hong/app/backups",
      backup_dir_is_default: true,
      backup_keep: "10",
      auto_update: true,
      auto_update_invalid: false,
      update_supported: false,
      update_failed: false,
      version: "1.2.3",
    },
    ...patch,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const fetchMock = vi.fn<(request: Request) => Promise<Response>>();

beforeEach(() => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.mocked(canChooseFolder).mockReturnValue(false);
});

/** GET은 `loaded`를 주고, PUT·name-preview는 호출자가 준 응답기로 넘긴다. */
function serve(handlers: {
  put?: (body: Record<string, unknown>) => Promise<Response> | Response;
  preview?: (body: { name_format: string }) => Promise<Response> | Response;
  loaded?: Record<string, unknown>;
  slots?: Record<string, unknown>;
}) {
  fetchMock.mockImplementation(async (request: Request) => {
    const { pathname } = new URL(request.url);
    if (pathname === "/api/ext/slots" && handlers.slots) return json(handlers.slots);
    if (pathname === "/api/settings" && request.method === "GET") return json(handlers.loaded ?? settingsOut());
    if (pathname === "/api/settings" && request.method === "PUT") {
      return handlers.put!((await request.json()) as Record<string, unknown>);
    }
    if (pathname === "/api/settings/name-preview") {
      return handlers.preview!((await request.json()) as { name_format: string });
    }
    return json({ message: "없음" }, 404);
  });
}

async function renderPage() {
  const { default: SettingsPage } = await import("./SettingsPage");
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <SettingsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByLabelText("약종 1");
}

/** 왼쪽 목차에서 묶음을 연다 — 오른쪽에는 고른 묶음 하나만 보인다. */
async function open(user: ReturnType<typeof userEvent.setup>, label: string) {
  await user.click(screen.getByRole("button", { name: label }));
}

describe("설정 화면", () => {
  it("불러온 문자열을 그대로 보이고, 친 문자열을 그대로 저장한다", async () => {
    const sent: Record<string, unknown>[] = [];
    serve({
      put: (body) => {
        sent.push(body);
        return json(settingsOut({ kinds: [{ ...KINDS[0], name: "물약", chub_count: "07.50" }, ...KINDS.slice(1)] }));
      },
    });
    const user = userEvent.setup();
    await renderPage();

    await open(user, "환산과 총물량");
    expect(screen.getByLabelText("환산 1돈 (g)")).toHaveValue("3.75");
    await open(user, "약종");
    expect(screen.getByLabelText("약종 1")).toHaveValue("탕약");

    await user.clear(screen.getByLabelText("약종 1"));
    await user.type(screen.getByLabelText("약종 1"), "물약");
    await user.clear(screen.getByLabelText("약종 1 첩수"));
    await user.type(screen.getByLabelText("약종 1 첩수"), "07.50");
    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    expect(await screen.findByText("설정을 저장했습니다.")).toBeInTheDocument();
    const kind1 = (sent[0]!.kinds as Record<string, unknown>[])[0]!;
    expect(kind1).toMatchObject({ slot: 1, name: "물약", chub_count: "07.50" });
    expect(sent[0]!.don_to_gram).toBe("3.75");
  });

  it("422면 칸별 사유를 그 칸 아래에 붙이고 편집 값을 지키며, 응답 전에는 저장 중이다", async () => {
    let answer!: (r: Response) => void;
    serve({
      put: () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    });
    const user = userEvent.setup();
    await renderPage();

    await open(user, "환산과 총물량");
    await user.clear(screen.getByLabelText("환산 1돈 (g)"));
    await user.type(screen.getByLabelText("환산 1돈 (g)"), "abc");
    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    const saving = await screen.findByRole("button", { name: "저장 중…" });
    expect(saving).toBeDisabled();
    expect(screen.queryByText("설정을 저장했습니다.")).not.toBeInTheDocument();

    answer(
      json(
        {
          errors: [
            { field: "don_to_gram", reason: "not_number", message: "숫자가 아닙니다." },
            { field: "kind_1_po_count", reason: "negative", message: "0 이상이어야 합니다." },
          ],
        },
        422,
      ),
    );

    expect(await screen.findByText("숫자가 아닙니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("환산 1돈 (g)")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByLabelText("환산 1돈 (g)")).toHaveValue("abc");
    // 다른 묶음의 사유는 목차에 표시되고, 그 묶음을 열면 칸 아래에 있다
    await open(user, "약종, 고칠 칸 있음");
    expect(screen.getByText("포수 — 0 이상이어야 합니다.")).toBeInTheDocument();
    expect(screen.getByLabelText("약종 1 포수")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByRole("button", { name: "설정 저장" })).toBeEnabled();
    expect(screen.queryByText("설정을 저장했습니다.")).not.toBeInTheDocument();
  });

  it("「기본값으로」는 null을 보내고, 칸을 비우기만 하면 빈 문자열을 보낸다", async () => {
    const sent: Record<string, unknown>[] = [];
    serve({
      put: (body) => {
        sent.push(body);
        return json(settingsOut());
      },
    });
    const user = userEvent.setup();
    await renderPage();

    await open(user, "인쇄와 발행 파일");
    await user.clear(screen.getByLabelText("발행물 저장 폴더"));
    await user.click(screen.getByRole("button", { name: "설정 저장" }));
    await screen.findByText("설정을 저장했습니다.");
    expect(sent[0]!.export_dir).toBe("");

    await user.click(screen.getByRole("button", { name: "발행물 저장 폴더 앱 기본값으로" }));
    await user.click(screen.getByRole("button", { name: "설정 저장" }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(sent[1]!.export_dir).toBeNull();
  });

  it("파일 이름 예시는 서버 응답을 보이고, 늦게 온 옛 응답은 버린다", async () => {
    const pending: Record<string, (r: Response) => void> = {};
    serve({
      preview: ({ name_format }) =>
        new Promise<Response>((resolve) => {
          pending[name_format] = resolve;
        }),
    });
    const user = userEvent.setup();
    await renderPage();
    await open(user, "인쇄와 발행 파일");
    const input = screen.getByLabelText("파일 이름 형식");

    await user.type(input, "a");
    await waitFor(() => expect(pending["{날짜}_{이름}a"]).toBeDefined());
    await user.type(input, "b");
    await waitFor(() => expect(pending["{날짜}_{이름}ab"]).toBeDefined());

    pending["{날짜}_{이름}ab"]!(json({ example: "새예시-ab", error: null }));
    expect(await screen.findByText("새예시-ab")).toBeInTheDocument();

    pending["{날짜}_{이름}a"]!(json({ example: "옛예시-a", error: null }));
    await new Promise((r) => setTimeout(r, 50));
    expect(screen.queryByText("옛예시-a")).not.toBeInTheDocument();
    expect(screen.getByText("새예시-ab")).toBeInTheDocument();
    expect(screen.getByText(/이렇게 저장됩니다/)).toBeInTheDocument();
  });

  it("폴더 고르기 창을 쓸 수 있으면 고른 경로가 칸에 채워져 저장 요청에 실린다", async () => {
    vi.mocked(canChooseFolder).mockReturnValue(true);
    vi.mocked(chooseFolder).mockResolvedValue("/home/hong/picked");
    const sent: Record<string, unknown>[] = [];
    serve({
      put: (body) => {
        sent.push(body);
        return json(settingsOut());
      },
    });
    const user = userEvent.setup();
    await renderPage();

    await open(user, "인쇄와 발행 파일");
    await user.click(screen.getByRole("button", { name: "발행물 저장 폴더 찾아보기" }));
    await waitFor(() => expect(screen.getByLabelText("발행물 저장 폴더")).toHaveValue("/home/hong/picked"));
    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    await screen.findByText("설정을 저장했습니다.");
    expect(sent[0]!.export_dir).toBe("/home/hong/picked");
    expect(screen.queryByRole("button", { name: "서식 파일 찾아보기" })).not.toBeInTheDocument();
    // 서식 파일 변경은 막혀 있어 칸 자체가 없다(발행은 기본 서식 고정).
    expect(screen.queryByLabelText("처방전 서식 파일")).not.toBeInTheDocument();
  });

  it("폴더 고르기 창을 쓸 수 없으면 찾아보기 단추가 없다", async () => {
    vi.mocked(canChooseFolder).mockReturnValue(false);
    serve({});
    const user = userEvent.setup();
    await renderPage();

    await open(user, "인쇄와 발행 파일");
    expect(screen.getByLabelText("발행물 저장 폴더")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /찾아보기/ })).not.toBeInTheDocument();
    await open(user, "자료 위치와 백업");
    expect(screen.getByLabelText("백업 폴더")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /찾아보기/ })).not.toBeInTheDocument();
  });

  it("약종 지우기는 그 줄 네 칸을 비우고, 저장하면 그 슬롯만 빈 문자열로 간다", async () => {
    const sent: Record<string, unknown>[] = [];
    serve({
      put: (body) => {
        sent.push(body);
        return json(settingsOut());
      },
    });
    const user = userEvent.setup();
    await renderPage();

    await user.click(screen.getByRole("button", { name: "약종 1 지우기" }));

    expect(screen.getByLabelText("약종 1")).toHaveValue("");
    expect(screen.getByLabelText("약종 1 첩수")).toHaveValue("");
    expect(screen.getByLabelText("약종 1 용량 cc")).toHaveValue("");
    expect(screen.getByLabelText("약종 1 포수")).toHaveValue("");
    expect(screen.getByLabelText("약종 2")).toHaveValue("환약");
    expect(sent).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "설정 저장" }));
    await screen.findByText("설정을 저장했습니다.");

    const kinds = sent[0]!.kinds as Record<string, unknown>[];
    expect(kinds.find((k) => k.slot === 1)).toMatchObject({ name: "", chub_count: "", dose_cc: "", po_count: "" });
    expect(kinds.find((k) => k.slot === 2)).toMatchObject({ name: "환약", chub_count: "10", dose_cc: "0", po_count: "0" });
  });

  it("네 칸이 모두 빈 약종 줄의 지우기 단추는 비활성이다", async () => {
    serve({});
    await renderPage();

    expect(screen.getByRole("button", { name: "약종 3 지우기" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "약종 1 지우기" })).toBeEnabled();
  });

  it("DB 파일과 포트는 입력칸이 아니라 글자로만 보이고, 포트가 null이면 「자동」이다", async () => {
    serve({});
    const user = userEvent.setup();
    await renderPage();

    await open(user, "자료 위치와 백업");
    expect(screen.getByText("/home/hong/app/rx.db")).toBeInTheDocument();
    expect(screen.getByText("자동")).toBeInTheDocument();
    expect(screen.queryByLabelText("처방 DB 파일")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("포트")).not.toBeInTheDocument();
  });

  it("목차 아래에 서버가 준 지금 판 번호가 보인다", async () => {
    serve({});
    await renderPage();

    expect(screen.getByText("판 1.2.3")).toBeInTheDocument();
  });

  describe("자동 업데이트(ADR-006 7-1·14-3)", () => {
    const boot = (patch: Record<string, unknown>) => ({ boot: { ...settingsOut().boot, ...patch } });

    it("업데이트를 하지 않는 기계(맥·개발 실행)에는 칸이 없지만 저장 본문에는 지금 값이 실린다", async () => {
      const sent: Record<string, unknown>[] = [];
      serve({ put: (body) => (sent.push(body), json(settingsOut())) });
      const user = userEvent.setup();
      await renderPage();

      expect(screen.queryByRole("button", { name: "자동 업데이트" })).not.toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "설정 저장" }));
      await screen.findByText("설정을 저장했습니다.");
      expect(sent[0]!.auto_update).toBe(true);
    });

    it("윈도우 설치본은 켬으로 보이고, 끄면 false를 보낸다", async () => {
      const sent: Record<string, unknown>[] = [];
      serve({
        loaded: settingsOut(boot({ update_supported: true })),
        put: (body) => (sent.push(body), json(settingsOut(boot({ update_supported: true, auto_update: false })))),
      });
      const user = userEvent.setup();
      await renderPage();

      await open(user, "자동 업데이트");
      const toggle = screen.getByRole("checkbox", { name: /자동 업데이트/ });
      expect(toggle).toBeChecked();
      await user.click(toggle);
      await user.click(screen.getByRole("button", { name: "설정 저장" }));
      await screen.findByText("설정을 저장했습니다.");
      expect(sent[0]!.auto_update).toBe(false);
    });

    it("잘못된 값·설치 실패를 칸 아래 한 줄로 알린다", async () => {
      serve({
        loaded: settingsOut(
          boot({ update_supported: true, auto_update: false, auto_update_invalid: true, update_failed: true }),
        ),
      });
      const user = userEvent.setup();
      await renderPage();

      await open(user, "자동 업데이트");
      expect(screen.getByText("값이 잘못되어 자동 업데이트를 꺼 두었습니다.")).toBeInTheDocument();
      expect(screen.getByText(/최근 업데이트를 설치하지 못했습니다/)).toBeInTheDocument();
    });
  });

  describe("발행 위치 안내(ADR-004 12-4·12-7)", () => {
    const withPlace = {
      list: null,
      actions: [],
      status: [],
      formula_source: null,
      place: { ext_id: "sample", title: "가짜확장" },
    };

    it("확장이 없으면 발행 위치 안내가 없다", async () => {
      serve({ loaded: settingsOut({ export_dir: null }) });
      const user = userEvent.setup();
      await renderPage();
      await open(user, "인쇄와 발행 파일");

      expect(screen.queryByText(/이 형식은 쓰이지 않습니다/)).not.toBeInTheDocument();
      expect(screen.queryByText(/저장 폴더가 지정되지 않아/)).not.toBeInTheDocument();
    });

    it("발행 위치가 있으면 형식 칸 밑에 확장 이름으로 안내하고, 저장 폴더가 지정돼 있으면 경고는 없다", async () => {
      serve({ slots: withPlace });
      const user = userEvent.setup();
      await renderPage();
      await open(user, "인쇄와 발행 파일");

      expect(
        await screen.findByText("발행 위치와 이름은 가짜확장이 정합니다 — 이 형식은 쓰이지 않습니다."),
      ).toBeInTheDocument();
      expect(screen.getByLabelText("파일 이름 형식")).toHaveValue("{날짜}_{이름}");
      expect(screen.queryByText(/저장 폴더가 지정되지 않아/)).not.toBeInTheDocument();
    });

    it("발행 위치가 있고 저장 폴더가 비었으면 지정하라고 경고한다", async () => {
      serve({ slots: withPlace, loaded: settingsOut({ export_dir: null }) });
      const user = userEvent.setup();
      await renderPage();
      await open(user, "인쇄와 발행 파일");

      expect(await screen.findByText(/저장 폴더가 지정되지 않아 앱 기본 자리에 놓습니다/)).toBeInTheDocument();
    });
  });
});

describe("목차", () => {
  it("묶음을 오가도 편집 값이 남고 한 번의 저장에 함께 실린다", async () => {
    const sent: Record<string, unknown>[] = [];
    serve({
      put: (body) => {
        sent.push(body);
        return json(settingsOut());
      },
    });
    const user = userEvent.setup();
    await renderPage();

    await user.clear(screen.getByLabelText("약종 1"));
    await user.type(screen.getByLabelText("약종 1"), "물약");
    await open(user, "환산과 총물량");
    await user.clear(screen.getByLabelText("환산 1돈 (g)"));
    await user.type(screen.getByLabelText("환산 1돈 (g)"), "4");
    await open(user, "약종");
    expect(screen.getByLabelText("약종 1")).toHaveValue("물약");
    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    await screen.findByText("설정을 저장했습니다.");
    expect(sent).toHaveLength(1);
    expect(sent[0]!.don_to_gram).toBe("4");
    expect((sent[0]!.kinds as Record<string, unknown>[])[0]).toMatchObject({ slot: 1, name: "물약" });
  });

  it("422 사유가 보던 묶음에 없으면 사유가 있는 첫 묶음으로 옮겨 그 칸의 사유를 보인다", async () => {
    serve({
      put: () =>
        json({ errors: [{ field: "backup_keep", reason: "negative", message: "0 이상이어야 합니다." }] }, 422),
    });
    const user = userEvent.setup();
    await renderPage();

    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    expect(await screen.findByText(/0 이상이어야 합니다\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "자료 위치와 백업, 고칠 칸 있음" })).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getByRole("button", { name: "약종" })).not.toHaveAttribute("aria-current");
    expect(screen.queryByLabelText("약종 1")).not.toBeInTheDocument();
  });

  it("422 사유가 보던 묶음에도 있으면 옮기지 않고 다른 묶음에 표시하며, 저장에 성공하면 표시가 사라진다", async () => {
    let calls = 0;
    serve({
      put: () => {
        calls += 1;
        return calls === 1
          ? json(
              {
                errors: [
                  { field: "don_to_gram", reason: "not_number", message: "숫자가 아닙니다." },
                  { field: "backup_keep", reason: "negative", message: "0 이상이어야 합니다." },
                ],
              },
              422,
            )
          : json(settingsOut());
      },
    });
    const user = userEvent.setup();
    await renderPage();

    await open(user, "환산과 총물량");
    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    expect(await screen.findByText("숫자가 아닙니다.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "환산과 총물량, 고칠 칸 있음" })).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getByRole("button", { name: "자료 위치와 백업, 고칠 칸 있음" })).not.toHaveAttribute(
      "aria-current",
    );

    await user.click(screen.getByRole("button", { name: "설정 저장" }));

    await screen.findByText("설정을 저장했습니다.");
    expect(screen.getByRole("button", { name: "자료 위치와 백업" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /고칠 칸 있음/ })).not.toBeInTheDocument();
  });

  it("고른 묶음 단추만 현재 표시이고 오른쪽에는 그 묶음 칸만 있다", async () => {
    serve({});
    const user = userEvent.setup();
    await renderPage();

    await open(user, "환산과 총물량");

    expect(screen.getByRole("button", { name: "환산과 총물량" })).toHaveAttribute("aria-current", "true");
    expect(screen.getByRole("button", { name: "약종" })).not.toHaveAttribute("aria-current");
    expect(screen.getByRole("button", { name: "인쇄와 발행 파일" })).not.toHaveAttribute("aria-current");
    expect(screen.getByLabelText("환산 1돈 (g)")).toBeInTheDocument();
    expect(screen.queryByLabelText("약종 1")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("발행물 저장 폴더")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("백업 폴더")).not.toBeInTheDocument();
  });
});
