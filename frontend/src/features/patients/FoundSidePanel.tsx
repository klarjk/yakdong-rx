// 찾기 화면 옆판 — 고른 처방의 약재 구성(읽기 전용 지면)과 서식으로 저장·비교·열기. 사양서 6·8절, ADR-009 결정 7·8·9.
//
// - 지면은 줄을 고를 때 `GET /api/prescription/{id}/applied`로 읽는다. 숫자는 서버 문자열 그대로이고 그램 열이 없다.
// - 서식 저장은 처방 번호·이름 칸 글자·덮어쓰기 여부만 보낸다. 응답 전에는 저장된 것처럼 보이지 않는다(낙관적 갱신 없음).
// - 실패·거절 문구에 친 글자·환자 이름·차트번호·처방명을 되싣지 않는다. 서버의 사유 문장은 그대로 보인다.
// - 부르는 쪽이 처방 번호를 열쇠로 다시 만든다 — 다른 줄을 고르면 저장 이름 칸·확인·결과가 닫힌다(사양서 5-5).
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type RefObject } from "react";

import { api } from "@/api/client";
import { Button } from "@/components/ui";
import { useCompare } from "@/features/compare/state";
import { INFO_BOARD_KEY } from "@/features/prescription/InfoBoard";

import "./find.css";
import type { FoundRow } from "./types";

/** 지면은 약재가 이보다 적으면 빈 줄로 채운다(사양서 6절). */
const MIN_PAPER_LINES = 12;

const NO_NAME = "(처방명 없음)";
const SAVE_HINT = "첩수·용량·포수·환산·복용주의도 함께 저장합니다. 그램은 돈수로 다시 계산합니다.";
const SAVE_HINT_IMPORTED = " 가져온 처방이라 복용주의는 「그대로」로 저장합니다.";
const OVERWRITE_ASK = "같은 이름의 서식이 이미 있습니다. 덮어쓸까요? ";
const OVERWRITE_WARN = "되돌릴 수 없습니다 — 옛 내용이 사라지고 다시 불러올 수 없습니다.";
const GONE = "그 처방을 찾지 못했습니다";

type Save =
  | { kind: "closed" }
  | {
      kind: "open";
      name: string;
      status: "idle" | "pending" | "confirm" | "rejected" | "failed";
      reasons: ReadonlyArray<string>;
    }
  | { kind: "saved"; name: string; replaced: boolean }
  | { kind: "gone" };

/** 줄의 이름(비교 이름표 앞머리) — 처방일과 처방명. */
export function rowName(row: FoundRow): string {
  return [row.date, row.formula_name].filter(Boolean).join(" ");
}

export function FoundSidePanel({
  row,
  onOpen,
  onEscape,
  saveButtonRef,
}: {
  row: FoundRow;
  /** 그 처방을 처방전 화면에서 연다. */
  onOpen: (prescriptionId: number) => void;
  /** 옆판 안의 Esc — 고른 줄로 포커스를 돌려준다. */
  onEscape: () => void;
  saveButtonRef: RefObject<HTMLButtonElement | null>;
}) {
  const queryClient = useQueryClient();
  const { has, toggle } = useCompare();
  // 저장 단계는 고른 처방 번호에 묶는다 — 다른 줄을 고르면 닫힌 것으로 읽힌다(사양서 5-5). 옆판은 다시 만들지 않는다:
  // 머리·결과 자리의 알림 영역이 그대로 남아야 고른 처방이 바뀐 것이 읽힌다(사양서 10절).
  const [saveFor, setSaveFor] = useState<{ id: number; save: Save }>({ id: row.id, save: { kind: "closed" } });
  if (saveFor.id !== row.id) setSaveFor({ id: row.id, save: { kind: "closed" } });
  const save: Save = saveFor.id === row.id ? saveFor.save : { kind: "closed" };
  const rowId = useRef(row.id);
  rowId.current = row.id;
  const setSave = (next: Save) => setSaveFor({ id: row.id, save: next });
  const nameInput = useRef<HTMLInputElement>(null);
  const focusName = useRef(false);

  const applied = useQuery({
    queryKey: ["prescription", row.id, "applied"],
    queryFn: async () => {
      const { data, response } = await api.GET("/api/prescription/{prescription_id}/applied", {
        params: { path: { prescription_id: row.id } },
      });
      if (response.status === 404) return { kind: "gone" as const };
      if (!data) throw new Error("applied");
      return { kind: "read" as const, formula: data };
    },
  });

  const gone = save.kind === "gone" || applied.data?.kind === "gone";
  const editing = save.kind === "open";

  // 이름 칸이 열리거나 409·422가 오면 이름 칸에 포커스를 준다(사양서 10절). 처음 열 때는 전체 선택.
  useEffect(() => {
    if (save.kind !== "open" || !focusName.current) return;
    focusName.current = false;
    nameInput.current?.focus();
    if (save.status === "idle") nameInput.current?.select();
  }, [save]);

  const openEditor = () => {
    if (gone || editing) return;
    focusName.current = true;
    setSave({ kind: "open", name: row.formula_name, status: "idle", reasons: [] });
  };

  const closeEditor = () => {
    setSave({ kind: "closed" });
    saveButtonRef.current?.focus();
  };

  const submit = async (overwrite: boolean) => {
    if (save.kind !== "open" || save.status === "pending") return;
    const name = save.name;
    const sentId = row.id;
    setSave({ kind: "open", name, status: "pending", reasons: [] });
    try {
      const { data, error, response } = await api.POST("/api/formula/user/from-prescription", {
        body: { prescription_id: row.id, formula_name: name, overwrite },
      });
      // 응답 전에 다른 줄로 옮겼으면 늦은 응답이 새 처방의 결과 자리·포커스를 건드리지 않게 한다.
      if (rowId.current !== sentId) {
        // 저장은 서버에서 끝났을 수 있다 — 서식 목록만 다시 읽는다
        if (data) {
          void queryClient.invalidateQueries({ queryKey: ["formula"] });
          void queryClient.invalidateQueries({ queryKey: INFO_BOARD_KEY });
        }
        return;
      }
      if (data) {
        setSave({ kind: "saved", name: data.formula_name, replaced: data.replaced });
        void queryClient.invalidateQueries({ queryKey: ["formula"] });
        void queryClient.invalidateQueries({ queryKey: INFO_BOARD_KEY });
        saveButtonRef.current?.focus();
        return;
      }
      if (response.status === 404) {
        setSave({ kind: "gone" });
        return;
      }
      focusName.current = true;
      if (response.status === 409) {
        setSave({ kind: "open", name, status: "confirm", reasons: [] });
      } else if (response.status === 422 && error && "blocking" in error) {
        setSave({ kind: "open", name, status: "rejected", reasons: error.blocking });
      } else {
        setSave({ kind: "open", name, status: "failed", reasons: [] });
      }
    } catch {
      if (rowId.current !== sentId) return;
      focusName.current = true;
      setSave({ kind: "open", name, status: "failed", reasons: [] });
    }
  };

  const pick = { kind: "prescription" as const, id: row.id };
  const picked = has(pick);
  const meta = [row.date, `${row.patient.chart_no} ${row.patient.name}`, row.formula_source, row.chub_count ? `${row.chub_count}첩` : null];

  return (
    <aside
      aria-label="고른 처방"
      className="flex min-h-0 min-w-0 flex-col overflow-hidden rounded-card bg-surface"
      onKeyDown={(event) => {
        if (event.key !== "Escape" || event.nativeEvent.isComposing) return;
        event.preventDefault();
        // 이름 칸이 열려 있으면 먼저 닫는다(사양서 9절)
        if (save.kind === "open" && save.status !== "pending") closeEditor();
        else onEscape();
      }}
    >
      <div role="status" className="shrink-0 px-4 pt-3.5 pb-3">
        <span className="text-caption text-muted">고른 처방</span>
        <h2
          className={
            "m-0 mt-0.5 mb-1 line-clamp-2 text-title " + (row.formula_name ? "font-bold" : "font-normal text-muted")
          }
        >
          {row.formula_name || NO_NAME}
        </h2>
        <div className="flex flex-wrap items-center gap-2.5 text-small text-muted">
          {meta.map((part, index) =>
            part ? (
              <span key={index} className={index === 0 || index === 3 ? "font-mono" : ""}>
                {part}
              </span>
            ) : null,
          )}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto px-4">
        {gone ? (
          <div className="flex flex-col items-center gap-1.5 px-4 py-14 text-center text-muted">
            <p className="m-0">{GONE}</p>
            <p className="m-0 text-small">그 사이 지워진 처방입니다. 다시 찾으면 목록에서 빠집니다.</p>
          </div>
        ) : applied.isError ? (
          <div className="flex flex-col items-center gap-1.5 px-4 py-14 text-center text-muted">
            <p className="m-0">약재 구성을 읽지 못했습니다</p>
            <Button variant="soft" className="mt-2" onClick={() => void applied.refetch()}>
              다시 시도
            </Button>
          </div>
        ) : (
          <>
            <Paper row={row} items={applied.data?.kind === "read" ? applied.data.formula.items : null} />
            <p className="m-0 mx-0.5 mt-1.5 text-caption text-muted">
              읽기 전용입니다. 고치려면 [열기]로 처방전 화면에서 엽니다.
            </p>
          </>
        )}
      </div>

      <div role="status" className="shrink-0">
        {save.kind === "open" ? (
          <div className="px-4 py-2.5">
            <div className="flex items-center gap-2">
              <label htmlFor={`find-save-name-${row.id}`} className="text-small whitespace-nowrap text-muted">
                서식 이름
              </label>
              <input
                id={`find-save-name-${row.id}`}
                ref={nameInput}
                value={save.name}
                autoComplete="off"
                disabled={save.status === "pending"}
                onChange={(event) =>
                  // 한 글자라도 고치면 덮어쓰기 확인을 지운다 — 그 저장은 서버가 다시 묻는다(ADR-009 8-5)
                  setSave({ kind: "open", name: event.target.value, status: "idle", reasons: [] })
                }
                onKeyDown={(event) => {
                  if (event.nativeEvent.isComposing) {
                    // 조합 중 Esc는 조합 취소다 — 옆판의 Esc 처리로 올리지 않는다
                    if (event.key === "Escape") event.stopPropagation();
                    return;
                  }
                  if (event.key === "Enter") {
                    event.preventDefault();
                    void submit(save.status === "confirm");
                  } else if (event.key === "Escape") {
                    event.preventDefault();
                    event.stopPropagation();
                    closeEditor();
                  }
                }}
                className="h-9 min-w-0 flex-1 rounded-chip border-0 bg-sunken px-2.5 text-body text-ink"
              />
              <Button
                variant="primary"
                dialog
                disabled={save.status === "pending"}
                onClick={() => void submit(save.status === "confirm")}
              >
                {save.status === "confirm" ? "덮어쓰기" : "저장"}
              </Button>
              <Button variant="soft" disabled={save.status === "pending"} onClick={closeEditor}>
                그만두기
              </Button>
            </div>
            {save.status === "pending" ? (
              <p className="m-0 mt-2 text-small text-muted">저장 중…</p>
            ) : save.status === "confirm" ? (
              <p className="m-0 mt-2 rounded-chip bg-warn-soft px-2.5 py-1.5 text-small text-warn">
                {OVERWRITE_ASK}
                <b>{OVERWRITE_WARN}</b>
              </p>
            ) : save.status === "rejected" ? (
              <div className="mt-2 rounded-chip bg-danger-soft px-2.5 py-1.5 text-small text-danger">
                {save.reasons.length === 1 ? (
                  <p className="m-0">저장하지 않았습니다 — {save.reasons[0]}</p>
                ) : (
                  <>
                    <p className="m-0">저장하지 않았습니다</p>
                    <ul className="m-0 list-disc pl-5">
                      {save.reasons.map((reason, index) => (
                        <li key={index}>{reason}</li>
                      ))}
                    </ul>
                  </>
                )}
              </div>
            ) : save.status === "failed" ? (
              <p className="m-0 mt-2 rounded-chip bg-danger-soft px-2.5 py-1.5 text-small text-danger">
                서식을 저장하지 못했습니다. 다시 시도해 주세요.
              </p>
            ) : (
              <p className="m-0 mt-2 text-small text-muted">
                {SAVE_HINT}
                {row.imported_original ? SAVE_HINT_IMPORTED : null}
              </p>
            )}
          </div>
        ) : save.kind === "saved" ? (
          <p className="m-0 mx-4 my-2.5 rounded-chip bg-ok-soft px-2.5 py-1.5 text-body text-ok">
            {save.replaced ? "덮어썼습니다" : "저장했습니다"} — 내 서식 「{save.name}」
          </p>
        ) : save.kind === "gone" ? (
          <p className="m-0 mx-4 my-2.5 rounded-chip bg-danger-soft px-2.5 py-1.5 text-small text-danger">{GONE}.</p>
        ) : null}
      </div>

      <div className="flex shrink-0 gap-2 border-t border-line px-4 pt-3 pb-4">
        <Button
          ref={saveButtonRef}
          variant="outline"
          disabled={gone}
          aria-disabled={editing || undefined}
          className={"h-11! flex-1 " + (editing ? "text-faint!" : "")}
          onClick={openEditor}
        >
          서식으로 저장
        </Button>
        <button
          type="button"
          disabled={gone}
          aria-pressed={picked}
          aria-label={picked ? `${rowName(row)} 비교에서 빼기` : `${rowName(row)} 비교에 담기`}
          onClick={() => toggle(pick)}
          className={
            "h-11 w-24 shrink-0 cursor-pointer rounded-chip border text-body whitespace-nowrap disabled:cursor-default disabled:text-faint " +
            (picked ? "border-ok bg-ok-soft text-ok" : "border-line-strong text-ink hover:bg-surface-soft")
          }
        >
          {picked ? "✓ 담김" : "비교"}
        </button>
        <Button variant="outline" className="h-11! w-24 shrink-0" onClick={() => onOpen(row.id)}>
          열기
        </Button>
      </div>
    </aside>
  );
}

/** 읽기 전용 지면 — Code 줄 · 머리 줄 · 약재 줄 · 발. items가 null이면 읽는 중이라 빈 줄만 그린다. */
function Paper({
  row,
  items,
}: {
  row: FoundRow;
  items: ReadonlyArray<{ herb_name: string; processing: string; don: string | null }> | null;
}) {
  const lines = items ?? [];
  const blank = Math.max(0, MIN_PAPER_LINES - lines.length);
  return (
    <div className="find-paper">
      <table aria-label="약재 구성">
        <tbody>
          <tr className="code">
            <td>Code</td>
            <td colSpan={3}>{row.formula_name}</td>
          </tr>
          <tr>
            <th scope="col">No.</th>
            <th scope="col">약재명</th>
            <th scope="col">수치</th>
            <th scope="col" style={{ textAlign: "right" }}>
              돈
            </th>
          </tr>
          {lines.map((item, index) => (
            <tr key={index}>
              <td className="no">{index + 1}</td>
              <td>{item.herb_name}</td>
              <td className="pr">{item.processing}</td>
              <td className="dn">{item.don ?? ""}</td>
            </tr>
          ))}
          {Array.from({ length: blank }, (_, index) => (
            <tr key={`b${index}`} aria-hidden="true">
              <td className="no">{lines.length + index + 1}</td>
              <td />
              <td />
              <td />
            </tr>
          ))}
        </tbody>
      </table>
      <div className="foot">
        <span>첩수</span>
        <span>{row.chub_count ? `${row.chub_count}첩` : ""}</span>
      </div>
    </div>
  );
}
