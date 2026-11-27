// 서식 찾기 판 — 계약은 `@/contracts/formula`(ADR-002 2-6 #13). 가운데 열 맨 위에 늘 있다(console-look 사양서 3-3).
//
// - 처방명으로 찾아 고르면 서버가 준 `AppliedFormula`를 그대로 `onApply`에 넘긴다. 숫자는 서버가
//   format_exact로 만든 문자열이고, 화면은 다듬거나 바꾸지 않는다(ADR-002 3-4).
// - 질의어·처방명도 친 그대로 보낸다 — 정규화는 서버 한 곳이다(3-5).
// - 고르면 후보만 비우고 찾기 칸은 남는다(P22). 출전이 출처 딱지와 같은 글자면 적지 않는다(P23).
// - 「서식으로 저장」은 편집 상태의 서식 칸만 보낸다. 그램은 서버가 다시 계산한다.
//   같은 이름이 있으면 서버가 409로 묻고, 확인하면 덮어쓰기를 붙여 다시 보낸다.
// - 서식 저장·지우기의 확인과 결과는 대화상자가 아니라 `onResult`로 결과 자리(단추 위 줄글)에 낸다(P19·P25·P26).
//   저장·지우기는 서버 응답이 온 뒤에만 목록에 보인다(낙관적 갱신 없음, 3-7).
// - 확장 서식 줄(ADR-004 11-5·11-6)은 출처 표시를 서버가 준 글자로 그리고, 얹기는 지금 메모를 실어 보낸다.
//   응답이 올 때 메모 칸이 보낸 값과 글자 그대로 같을 때만 합친 메모를 넘긴다. 연달아 누르면 마지막 응답만 반영한다.
//   이력에 없는 약재(서버가 가린 `unfamiliar`, 결정 17-4)는 이름을 바꾸지 않고 후보 자리에 알리기만 한다(P24).
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { Badge, Button, ListRow, Notice, RowAction, TextField, type NoticeTone } from "@/components/ui";
import type { FormulaPanelProps } from "@/contracts/formula";
import { CompareToggle } from "@/features/compare/CompareToggle";
import { INFO_BOARD_KEY } from "@/features/prescription/InfoBoard";
import { requestApplied, UNREACHABLE } from "./applyRequest";
import type { ComparePick } from "@/features/compare/state";

type Candidate = components["schemas"]["SearchOut"]["candidates"][number];

/** 응답 전에 메모가 바뀌었을 때의 안내(ADR-004 11-6). */
export const MEMO_CHANGED = "메모가 바뀌어 덧붙이지 않았습니다";

/** 찾기 지연 — 원본 콘솔과 같은 값(P22). */
export const SEARCH_DELAY_MS = 200;

/** 덮어쓰기·지우기 확인에 싣는 문장(P25). */
export const NO_UNDO = "되돌릴 수 없습니다 — 옛 내용이 사라지고 다시 불러올 수 없습니다.";


/** 결과 자리에 낼 줄글. `action`이 있으면 그 단추를 눌러야 실행한다(확인). */
export type PanelResult = {
  tone: NoticeTone;
  title: string;
  items?: ReadonlyArray<string>;
  action?: { label: string; run: () => void };
};

type Shown = { tone: NoticeTone; title: string };

function useDebounced(value: string): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [value]);
  return settled;
}

/** 비교에 담는 참조(ADR-005 결정 1-2) — 확장 서식은 서버가 준 값 그대로. */
function pickOf(candidate: Candidate): ComparePick {
  return candidate.origin === "ext"
    ? { kind: "ext", ext_id: candidate.ext_id, ref: candidate.ref }
    : { kind: candidate.origin, id: candidate.id };
}

function originOf(candidate: Candidate): string {
  return candidate.origin === "user" ? "내 서식" : candidate.origin === "ext" ? candidate.badge : "기본 서식";
}

export default function FormulaPanel({
  draft,
  onApply,
  onResult,
}: FormulaPanelProps & { onResult: (result: PanelResult | null) => void }) {
  const [query, setQuery] = useState("");
  const asked = useDebounced(query);
  const queryClient = useQueryClient();
  /** 후보 자리에 남기는 얹기 안내(낯선 약재·메모·얹기 실패). */
  const [notice, setNotice] = useState<Shown | null>(null);
  /** 고르거나 지운 뒤에는 후보를 비운다 — 찾기 칸을 다시 고치면 돌아온다. */
  const [listed, setListed] = useState(false);
  const [busy, setBusy] = useState(false);
  // 응답 순간의 편집 상태와 마지막 얹기 요청 번호 — 렌더마다 최신으로 둔다.
  const draftNow = useRef(draft);
  draftNow.current = draft;
  const lastApply = useRef(0);
  // 화면을 떠나면 응답을 기다리던 확장 얹기를 버린다 — 떠난 뒤 처방전이 바뀌지 않게.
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
    const result = await requestApplied(candidate, sent);
    if (ticket !== lastApply.current) return; // 뒤에 누른 얹기가 있다
    if (!result.ok) {
      setNotice({ tone: "error", title: result.title });
      return;
    }
    const memoKept = result.memo !== null && draftNow.current.memo === sent;
    if (memoKept) onApply(result.formula, result.memo ?? undefined);
    else onApply(result.formula);
    setListed(false);
    const notes = [
      result.unfamiliar.length > 0
        ? `${result.formula.formula_name} 처방을 얹었습니다 — 평소 쓰지 않는 약재: ${result.unfamiliar.join("·")}`
        : null,
      result.memo !== null && !memoKept ? MEMO_CHANGED : null,
    ].filter((note) => note !== null);
    if (notes.length > 0)
      setNotice({ tone: result.unfamiliar.length > 0 ? "manual" : "info", title: notes.join(" · ") });
  };

  const apply = async (candidate: Candidate) => {
    if (candidate.origin === "ext") {
      await applyExt(candidate);
      return;
    }
    lastApply.current++; // 앞서 보낸 확장 얹기 응답을 버린다
    setBusy(true);
    setNotice(null);
    const result = await requestApplied(candidate, draft.memo);
    if (result.ok) {
      onApply(result.formula);
      setListed(false);
    } else setNotice({ tone: "error", title: result.title });
    setBusy(false);
  };

  const save = async (overwrite: boolean) => {
    // 확인 단추는 나중에 눌린다 — 그때의 편집 상태를 보낸다.
    const now = draftNow.current;
    setBusy(true);
    onResult(null);
    try {
      const { data, error, response } = await api.POST("/api/formula/user", {
        body: {
          overwrite,
          formula: {
            formula_name: now.formula_name,
            formula_source: now.formula_source,
            chub_count: now.chub_count,
            dose_cc: now.dose_cc,
            po_count: now.po_count,
            don_to_gram: now.don_to_gram,
            items: [...now.items],
            caution_tags: [...now.caution_tags],
          },
        },
      });
      if (data) {
        onResult({
          tone: "success",
          title: `${data.replaced ? "덮어썼습니다" : "서식으로 저장했습니다"} — ${data.formula_name}`,
        });
        void queryClient.invalidateQueries({ queryKey: ["formula"] });
        // 정보판의 내 서식 숫자가 같은 화면에서 낡지 않게(ADR-005 5-4).
        void queryClient.invalidateQueries({ queryKey: INFO_BOARD_KEY });
      } else if (response.status === 409) {
        onResult({
          tone: "manual",
          title: "같은 이름의 서식이 있습니다 — 덮어쓸까요?",
          items: [`「${now.formula_name}」 서식을 지금 처방전으로 덮어씁니다.`, NO_UNDO],
          // 확인은 물어본 그 이름에만 유효하다. 그 뒤에 처방명을 고쳤으면 덮어쓰기 없이 다시 보내 서버가 다시 묻게 한다.
          action: {
            label: "덮어씁니다",
            run: () => void save(draftNow.current.formula_name === now.formula_name),
          },
        });
      } else if (response.status === 422 && error && "blocking" in error) {
        onResult({ tone: "error", title: "서식으로 저장할 수 없습니다", items: error.blocking });
      } else {
        onResult({ tone: "error", title: "서식으로 저장하지 못했습니다." });
      }
    } catch {
      onResult({ tone: "error", title: "서식으로 저장하지 못했습니다.", items: [UNREACHABLE] });
    } finally {
      setBusy(false);
    }
  };

  const remove = async (candidate: Candidate) => {
    setBusy(true);
    onResult(null);
    try {
      const { data } = await api.POST("/api/formula/user/{formula_id}/delete", {
        params: { path: { formula_id: candidate.id } },
      });
      onResult(
        data
          ? { tone: "success", title: `${data.message} — ${candidate.formula_name}` }
          : { tone: "error", title: "서식을 지우지 못했습니다." },
      );
      if (data) setListed(false);
      void queryClient.invalidateQueries({ queryKey: ["formula"] });
      void queryClient.invalidateQueries({ queryKey: INFO_BOARD_KEY });
    } catch {
      onResult({ tone: "error", title: "서식을 지우지 못했습니다.", items: [UNREACHABLE] });
    } finally {
      setBusy(false);
    }
  };

  const askRemove = (candidate: Candidate) =>
    onResult({
      tone: "manual",
      title: "이 서식을 지울까요? — 아직 지우지 않았습니다",
      items: [`「${candidate.formula_name}」`, NO_UNDO, "이미 쓴 처방은 그대로 남습니다."],
      action: { label: "지웁니다", run: () => void remove(candidate) },
    });

  const candidates = search.data?.candidates ?? [];
  const unavailable = search.data?.unavailable ?? [];
  const showList = listed && asked !== "";
  return (
    <section aria-label="서식 찾기" className="flex flex-none flex-col gap-2 rounded-field bg-surface p-3">
      <TextField
        label="처방 불러오기"
        type="search"
        placeholder="처방명"
        autoComplete="off"
        value={query}
        onChange={(next) => {
          setQuery(next);
          setListed(true);
          setNotice(null);
        }}
      />
      <Button variant="soft" className="self-start" disabled={busy} onClick={() => void save(false)}>
        서식으로 저장
      </Button>

      {notice ? <Notice tone={notice.tone} title={notice.title} /> : null}
      {showList && search.isError ? (
        <Notice tone="error" title="서식을 찾지 못했습니다." items={[UNREACHABLE]} />
      ) : showList && search.isSuccess && candidates.length === 0 ? (
        <p className="m-0 px-1 text-small text-muted">맞는 서식이 없습니다.</p>
      ) : showList && candidates.length > 0 ? (
        <ul aria-label="찾은 서식" className="m-0 flex max-h-65 list-none flex-col gap-0.5 overflow-x-hidden overflow-y-auto p-0">
          {candidates.map((candidate) => {
            const origin = originOf(candidate);
            return (
              <li key={`${candidate.origin}-${candidate.id}`}>
                <ListRow
                  disabled={busy}
                  onClick={() => void apply(candidate)}
                  aria-label={`${candidate.formula_name} 얹기`}
                  trailing={
                    <>
                      <Badge>{origin}</Badge>
                      {candidate.origin === "user" && candidate.caution_kept ? (
                        <Badge tone="plain">복용주의 그대로</Badge>
                      ) : null}
                      {candidate.formula_source && candidate.formula_source !== origin ? (
                        <span className="shrink-0 text-caption text-muted">{candidate.formula_source}</span>
                      ) : null}
                    </>
                  }
                  action={
                    <>
                      <CompareToggle pick={pickOf(candidate)} name={candidate.formula_name} />
                      {candidate.origin === "user" ? (
                        <RowAction
                          disabled={busy}
                          aria-label={`${candidate.formula_name} 서식 지우기`}
                          onClick={() => askRemove(candidate)}
                        >
                          지움
                        </RowAction>
                      ) : null}
                    </>
                  }
                >
                  {candidate.formula_name}
                </ListRow>
              </li>
            );
          })}
        </ul>
      ) : null}
      {showList && search.isSuccess
        ? unavailable.map((label) => (
            <p key={label} className="m-0 px-1 text-small text-muted">
              {label} 서식을 지금 찾지 못했습니다
            </p>
          ))
        : null}
    </section>
  );
}
