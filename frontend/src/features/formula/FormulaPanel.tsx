// 처방 서식 패널 — 계약은 `@/contracts/formula`(ADR-002 2-6 #13). 본문은 001-N10만 채운다.
//
// - 처방명으로 찾아 고르면 서버가 준 `AppliedFormula`를 그대로 `onApply`에 넘긴다. 숫자는 서버가
//   format_exact로 만든 문자열이고, 화면은 다듬거나 바꾸지 않는다(ADR-002 3-4).
// - 질의어·처방명도 친 그대로 보낸다 — 정규화는 서버 한 곳이다(3-5).
// - 「현재 처방을 서식으로 저장」은 편집 상태의 서식 칸만 보낸다. 그램은 서버가 다시 계산한다.
//   같은 이름이 있으면 서버가 409로 묻고, 확인하면 덮어쓰기를 붙여 다시 보낸다.
// - 저장·지우기는 서버 응답이 온 뒤에만 목록에 보인다(낙관적 갱신 없음, 3-7).
// - 확장 서식 줄(ADR-004 11-5·11-6)은 출처 표시를 서버가 준 글자로 그리고, 얹기는 지금 메모를 실어 보낸다.
//   응답이 올 때 메모 칸이 보낸 값과 글자 그대로 같을 때만 합친 메모를 넘긴다. 연달아 누르면 마지막 응답만 반영한다.
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { Button, ConfirmDialog, Notice, TextField, type NoticeTone } from "@/components/ui";
import type { FormulaPanelProps } from "@/contracts/formula";

type Candidate = components["schemas"]["SearchOut"]["candidates"][number];

/** 응답 전에 메모가 바뀌었을 때의 안내(ADR-004 11-6). */
export const MEMO_CHANGED = "메모가 바뀌어 덧붙이지 않았습니다";

/** 찾기 지연 — 처방전 미리보기와 같은 값. */
export const SEARCH_DELAY_MS = 300;

const UNREACHABLE = "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.";

type Shown = { tone: NoticeTone; title: string; items?: ReadonlyArray<string> };

function useDebounced(value: string): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [value]);
  return settled;
}

export default function FormulaPanel({ draft, onApply }: FormulaPanelProps) {
  const [query, setQuery] = useState("");
  const asked = useDebounced(query);
  const queryClient = useQueryClient();
  const [notice, setNotice] = useState<Shown | null>(null);
  const [busy, setBusy] = useState(false);
  const [overwriteOpen, setOverwriteOpen] = useState(false);
  const [removing, setRemoving] = useState<Candidate | null>(null);
  // 응답 순간의 메모 칸 값과 마지막 얹기 요청 번호 — 렌더마다 최신으로 둔다.
  const memoNow = useRef(draft.memo);
  memoNow.current = draft.memo;
  const lastApply = useRef(0);
  // 패널이 닫히면 응답을 기다리던 확장 얹기를 버린다 — 닫은 뒤 처방전이 바뀌지 않게.
  useEffect(
    () => () => {
      lastApply.current++;
    },
    [],
  );

  const search = useQuery({
    queryKey: ["formula", "search", asked],
    enabled: asked !== "",
    // 질의어가 바뀌는 동안 직전 결과를 보여 목록이 깜빡이지 않게 한다.
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const { data } = await api.GET("/api/formula/search", { params: { query: { q: asked } } });
      if (!data) throw new Error("search");
      return data;
    },
  });

  const applyExt = async (candidate: Extract<Candidate, { origin: "ext" }>) => {
    const ticket = ++lastApply.current;
    const sent = draft.memo;
    setNotice(null);
    try {
      const { data, error } = await api.POST("/api/ext/{ext_id}/formula/apply", {
        params: { path: { ext_id: candidate.ext_id } },
        body: { ref: candidate.ref, memo: sent },
      });
      if (ticket !== lastApply.current) return; // 뒤에 누른 얹기가 있다
      if (!data) {
        const message = error && "message" in error ? error.message : null;
        setNotice({ tone: "error", title: message ?? "확장 서식을 얹지 못했습니다" });
        return;
      }
      if (data.memo !== null && memoNow.current === sent) {
        onApply(data.formula, data.memo);
      } else {
        if (data.memo !== null) setNotice({ tone: "info", title: MEMO_CHANGED });
        onApply(data.formula);
      }
    } catch {
      if (ticket === lastApply.current) setNotice({ tone: "error", title: UNREACHABLE });
    }
  };

  const apply = async (candidate: Candidate) => {
    if (candidate.origin === "ext") {
      await applyExt(candidate);
      return;
    }
    lastApply.current++; // 앞서 보낸 확장 얹기 응답을 버린다
    setBusy(true);
    setNotice(null);
    try {
      const { data } =
        candidate.origin === "user"
          ? await api.GET("/api/formula/user/{formula_id}", {
              params: { path: { formula_id: candidate.id } },
            })
          : await api.GET("/api/formula/template/{template_id}", {
              params: { path: { template_id: candidate.id } },
            });
      if (data) onApply(data);
      else setNotice({ tone: "error", title: "서식을 찾지 못했습니다. 다시 찾아 주세요." });
    } catch {
      setNotice({ tone: "error", title: UNREACHABLE });
    } finally {
      setBusy(false);
    }
  };

  const save = async (overwrite: boolean) => {
    setBusy(true);
    setNotice(null);
    try {
      const { data, error, response } = await api.POST("/api/formula/user", {
        body: {
          overwrite,
          formula: {
            formula_name: draft.formula_name,
            formula_source: draft.formula_source,
            chub_count: draft.chub_count,
            dose_cc: draft.dose_cc,
            po_count: draft.po_count,
            don_to_gram: draft.don_to_gram,
            items: [...draft.items],
            caution_tags: [...draft.caution_tags],
          },
        },
      });
      setOverwriteOpen(false);
      if (data) {
        setNotice({
          tone: "success",
          title: `${data.replaced ? "덮어썼습니다" : "서식으로 저장했습니다"} — ${data.formula_name}`,
        });
        void queryClient.invalidateQueries({ queryKey: ["formula"] });
      } else if (response.status === 409) {
        setOverwriteOpen(true);
      } else if (response.status === 422 && error && "blocking" in error) {
        setNotice({ tone: "error", title: "서식으로 저장할 수 없습니다", items: error.blocking });
      } else {
        setNotice({ tone: "error", title: "서식으로 저장하지 못했습니다." });
      }
    } catch {
      setOverwriteOpen(false);
      setNotice({ tone: "error", title: "서식으로 저장하지 못했습니다.", items: [UNREACHABLE] });
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (removing === null) return;
    setBusy(true);
    setNotice(null);
    try {
      const { data } = await api.POST("/api/formula/user/{formula_id}/delete", {
        params: { path: { formula_id: removing.id } },
      });
      setNotice(
        data
          ? { tone: "success", title: `${data.message} — ${removing.formula_name}` }
          : { tone: "error", title: "서식을 지우지 못했습니다." },
      );
      void queryClient.invalidateQueries({ queryKey: ["formula"] });
    } catch {
      setNotice({ tone: "error", title: "서식을 지우지 못했습니다.", items: [UNREACHABLE] });
    } finally {
      setRemoving(null);
      setBusy(false);
    }
  };

  const candidates = search.data?.candidates ?? [];
  const unavailable = search.data?.unavailable ?? [];
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3">
      <TextField
        label="처방명으로 찾기"
        value={query}
        onChange={setQuery}
        autoFocus
        inputClassName="text-data"
      />

      <div className="min-h-0 flex-1 overflow-auto">
        {asked === "" ? (
          <p className="m-0 py-3 text-small text-muted">
            처방명을 치면 저장된 서식이 나옵니다. 고르면 지금 약재가 서식의 약재로 바뀝니다.
          </p>
        ) : search.isError ? (
          <Notice tone="error" title="서식을 찾지 못했습니다." items={[UNREACHABLE]} />
        ) : search.isSuccess && candidates.length === 0 ? (
          <p className="m-0 py-3 text-small text-muted">맞는 서식이 없습니다.</p>
        ) : (
          <ul aria-label="찾은 서식" className="m-0 list-none p-0">
            {candidates.map((candidate) => (
              <li
                key={`${candidate.origin}-${candidate.id}`}
                className="flex min-h-11.5 items-center gap-2 border-b border-line"
              >
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void apply(candidate)}
                  aria-label={`${candidate.formula_name} 얹기`}
                  className="flex min-h-11.5 min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-field px-2 text-left enabled:active:bg-surface-soft disabled:cursor-default disabled:opacity-45"
                >
                  <span className="truncate text-data font-bold text-ink">{candidate.formula_name}</span>
                  {candidate.formula_source ? (
                    <span className="truncate text-small text-muted">{candidate.formula_source}</span>
                  ) : null}
                  <span className="ml-auto shrink-0 text-caption text-muted">
                    {candidate.origin === "user"
                      ? "내 서식"
                      : candidate.origin === "ext"
                        ? candidate.badge
                        : "기본 서식"}
                  </span>
                </button>
                {candidate.origin === "user" ? (
                  <Button
                    variant="icon"
                    disabled={busy}
                    aria-label={`${candidate.formula_name} 서식 지우기`}
                    onClick={() => setRemoving(candidate)}
                  >
                    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
                      <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="1.75" fill="none" />
                    </svg>
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {asked !== "" && search.isSuccess
          ? unavailable.map((label) => (
              <p key={label} className="m-0 py-2 text-small text-muted">
                {label} 서식을 지금 찾지 못했습니다
              </p>
            ))
          : null}
      </div>

      <div className="flex flex-col gap-2 border-t-2 border-ink pt-3">
        {notice ? <Notice tone={notice.tone} title={notice.title} items={notice.items} /> : null}
        <div className="flex items-center gap-3">
          <span className="min-w-0 flex-1 truncate text-small text-muted">
            지금 처방전을 처방명 「{draft.formula_name}」으로 저장합니다.
          </span>
          <Button variant="soft" disabled={busy} onClick={() => void save(false)}>
            현재 처방을 서식으로 저장
          </Button>
        </div>
      </div>

      <ConfirmDialog
        open={overwriteOpen}
        title="같은 이름의 서식이 있습니다"
        cancelLabel="그만두기"
        confirmLabel="덮어쓰기"
        onCancel={() => setOverwriteOpen(false)}
        onConfirm={() => void save(true)}
        busy={busy}
      >
        「{draft.formula_name}」 서식을 지금 처방전으로 덮어씁니다.
      </ConfirmDialog>
      <ConfirmDialog
        open={removing !== null}
        title="이 서식을 지울까요?"
        cancelLabel="그만두기"
        confirmLabel="지우기"
        onCancel={() => setRemoving(null)}
        onConfirm={() => void remove()}
        busy={busy}
      >
        「{removing?.formula_name}」 서식을 지웁니다. 지운 서식은 되살릴 수 없습니다. 이미 쓴 처방은 그대로 남습니다.
      </ConfirmDialog>
    </div>
  );
}
