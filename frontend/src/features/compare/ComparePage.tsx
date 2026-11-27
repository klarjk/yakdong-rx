// 비교 탭(`#/compare`) — 진입 파일. 파일 이름·기본 내보내기를 바꾸지 않는다. 사양서 5절, ADR-005 결정 2·4.
//
// - 화면은 계산하지 않는다. 줄 맞춤·차이 표시·요약·그램은 비교 창구(`POST /api/prescription/compare`)가 준 값을 그린다.
// - 작성 중 처방은 처방전 화면이 보관해 둔 편집 상태(`keptState`)를 들어올 때 한 번 읽어 보낸다. 열쇠에 편집 판 번호를
//   넣어, 처방전에서 고치고 돌아오면 새로 받고 고치지 않았으면 그대로 그린다(결정 2-5). 들어올 때마다 다시 받는다.
// - [얹기]는 그 칸의 참조를 넘기고 처방전 화면으로 간다 — 얹는 길과 확인은 처방전 화면이 한다(결정 4).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { Badge, Button, Notice } from "@/components/ui";
import { keptState, toServer } from "@/features/prescription/draft";

import "./compare.css";
import { MAX_PICKS, useCompare, type ComparePick } from "./state";

type CompareOut = components["schemas"]["CompareOut"];
type Column = components["schemas"]["CompareColumnOut"];
type Unreadable = components["schemas"]["CompareUnreadableOut"];
type Item = components["schemas"]["CompareItemOut"];
type Mode = "align" | "orig";

/** 줄 놓는 방식 — 같은 실행 중에는 고른 쪽을 지키고, 앱을 켜면 기본으로 돌아간다(사양서 5-1). */
let keptMode: Mode = "align";

/** 지면 줄은 가장 긴 칸에 맞추되 이보다 줄이지 않는다(사양서 5-1). */
const MIN_LINES = 20;

const MARK_GLYPH = { extra: "＋", more: "▲", less: "▼", diff: "" } as const;
const MARK_LABEL = {
  extra: "작성 중에 없는 약재",
  more: "작성 중보다 많음",
  less: "작성 중보다 적음",
  diff: "작성 중과 용량이 다름",
} as const;
const GONE_LABEL = "이 처방에는 없음";

type Fetched = { out: CompareOut; picks: ReadonlyArray<ComparePick> };

export default function ComparePage() {
  const { picks, remove, clear, requestApply } = useCompare();
  const navigate = useNavigate();
  const [mode, setModeState] = useState<Mode>(keptMode);
  const [diffOnly, setDiffOnly] = useState(false);
  // 같은 약재 같은 줄에서 마우스를 올린 줄 — 모든 칸의 같은 줄에 형광펜을 긋는다. 원래 순서에서는 긋지 않는다.
  const [hoverLine, setHoverLine] = useState<number | null>(null);
  const setMode = (next: Mode) => {
    keptMode = next;
    setModeState(next);
  };

  const kept = keptState();
  const revision = kept?.revision ?? -1;
  const patientId = kept?.patient?.id ?? null;
  const query = useQuery({
    queryKey: ["compare", revision, patientId, picks],
    staleTime: 0,
    // 비우기·담기로 열쇠가 바뀌는 동안 앞 응답을 옅게 둔다(사양서 5-4).
    placeholderData: keepPreviousData,
    queryFn: async (): Promise<Fetched> => {
      const sent = [...picks];
      const { data } = await api.POST("/api/prescription/compare", {
        body: { draft: kept ? toServer(kept.draft) : null, patient_id: patientId, picks: sent },
      });
      if (!data) throw new Error("compare");
      return { out: data, picks: sent };
    },
  });

  const fetched = query.data;
  const stale = query.isPlaceholderData;
  // 앞 응답을 옅게 둔 동안이나 다시 받기에 실패한 동안에는 그 칸이 지금 담은 것과 다를 수 있다 — 얹지 않는다.
  const frozen = stale || query.isError;
  const shownPicks = fetched?.picks ?? picks;
  const out = fetched?.out;
  const draft = out?.draft ?? null;

  const apply = (pick: ComparePick, column: Column) => {
    requestApply({ pick, applyAs: column.apply_as });
    void navigate("/prescription");
  };

  // 칸마다 그릴 줄 — 같은 약재 같은 줄이면 서버의 rows, 원래 순서면 각 칸의 items 순서 그대로.
  const rows = out ? (diffOnly && mode === "align" ? out.rows.filter((row) => !row.all_same) : out.rows) : [];
  const allColumns: Array<Column | Unreadable | null> = [draft, ...(out?.columns ?? [])];
  const lineCount = Math.max(
    MIN_LINES,
    mode === "align"
      ? rows.length
      : Math.max(0, ...allColumns.map((column) => (column?.status === "ok" ? column.items.length : 0))),
  );
  const hot = mode === "align" && hoverLine !== null && hoverLine < rows.length ? hoverLine : null;
  const linesFor = (index: number, column: Column): Array<Item | "gone" | null> => {
    const lines: Array<Item | "gone" | null> =
      mode === "align"
        ? rows.map((row) => {
            const no = row.cells[index];
            if (no === null || no === undefined) return index === 0 || draft === null ? null : "gone";
            return column.items.find((item) => item.no === no) ?? null;
          })
        : [...column.items];
    while (lines.length < lineCount) lines.push(null);
    return lines;
  };

  return (
    <section aria-labelledby="compare-title" className="flex h-full min-h-0 flex-col">
      <div className="flex flex-none flex-wrap items-center gap-4 px-4 pt-3">
        <h1 id="compare-title" className="m-0 text-strong font-semibold">
          처방 비교
          <small className="ml-2 font-mono text-small font-normal text-muted">
            {picks.length}/{MAX_PICKS}
          </small>
        </h1>
        <span role="group" aria-label="줄 놓는 방식" className="inline-flex gap-0.5 rounded-chip bg-surface-soft p-[3px]">
          {(
            [
              ["align", "같은 약재 같은 줄"],
              ["orig", "원래 순서"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => setMode(value)}
              className={
                "cursor-pointer rounded-[4px] px-3.5 py-1.5 text-small whitespace-nowrap " +
                (mode === value ? "bg-line-strong font-semibold text-ink shadow-[inset_0_-2px_0_var(--color-primary)]" : "text-muted")
              }
            >
              {label}
            </button>
          ))}
        </span>
        {mode === "align" ? (
          <span className="flex items-center gap-2">
            <Button variant="outline" aria-pressed={diffOnly} onClick={() => setDiffOnly((on) => !on)}>
              차이 나는 줄만
            </Button>
            {diffOnly && out ? (
              <span className="text-small text-muted">같은 약재 {out.same_rows}줄 숨김</span>
            ) : null}
          </span>
        ) : null}
        {out && draft === null ? (
          <span className="text-caption text-muted">작성 중 처방이 비어 있어 차이를 표시하지 않습니다</span>
        ) : (
          <span className="flex items-center gap-3.5 text-caption text-muted">
            <span>작성 중 처방과 견줌:</span>
            <span>
              <b className="mr-1 text-danger-dot">＋</b>작성 중에 없는 약재
            </span>
            <span>
              <b className="mr-1 text-danger-dot">▲▼</b>용량이 더 많음·적음
            </span>
            <span>
              <b className="mr-1">—</b>이 처방에는 없음
            </span>
          </span>
        )}
        <span className="flex-1" />
        <Button variant="outline" disabled={picks.length === 0} onClick={clear}>
          전체 비우기
        </Button>
      </div>

      {query.isError ? (
        <div className="p-3">
          <Notice
            tone="error"
            title="비교를 불러오지 못했습니다."
            action={
              <Button variant="outline" onClick={() => void query.refetch()}>
                다시 시도
              </Button>
            }
          />
        </div>
      ) : null}

      <div
        aria-busy={query.isFetching}
        className={"flex min-h-0 flex-1 gap-3 overflow-y-auto p-3 " + (stale ? "opacity-60" : "")}
      >
        {draft ? <DraftColumn column={draft} lines={linesFor(0, draft)} hot={hot} onHover={setHoverLine} /> : null}
        {out
          ? out.columns.map((column, i) => {
              const pick = shownPicks[i]!;
              return column.status === "ok" ? (
                <PickedColumn
                  key={pickKey(pick)}
                  column={column}
                  lines={linesFor(i + 1, column)}
                  hot={hot}
                  onHover={setHoverLine}
                  applyDisabled={frozen}
                  onApply={() => apply(pick, column)}
                  onRemove={() => remove(pick)}
                />
              ) : (
                <UnreadableColumn
                  key={pickKey(pick)}
                  column={column}
                  onRetry={() => void query.refetch()}
                  onRemove={() => remove(pick)}
                />
              );
            })
          : picks.map((pick) => <LoadingColumn key={pickKey(pick)} lines={lineCount} />)}
        {shownPicks.length === 0 ? (
          <div className="flex flex-[3_1_0] flex-col items-center justify-center gap-2 rounded-field border border-dashed border-line-strong p-4 text-center text-small text-muted">
            <strong className="text-body font-semibold text-ink">담은 처방이 없습니다</strong>
            처방전·불러오기 화면의 목록 줄에서 [비교]를 누르면 여기에 나란히 놓입니다. 세 개까지 담을 수 있습니다.
          </div>
        ) : (
          Array.from({ length: Math.max(0, MAX_PICKS - shownPicks.length) }, (_, i) => (
            <div
              key={`empty-${i}`}
              className="flex min-w-0 flex-[1_1_0] flex-col items-center justify-center gap-2 self-stretch rounded-field border border-dashed border-line-strong p-4 text-center text-small text-muted"
            >
              <strong className="text-body font-semibold text-ink">빈 칸</strong>
              처방전·불러오기 화면의 목록 줄에서 [비교]를 누르면 여기에 담깁니다.
            </div>
          ))
        )}
      </div>
    </section>
  );
}

function pickKey(pick: ComparePick): string {
  return JSON.stringify(pick.kind === "ext" ? [pick.kind, pick.ext_id, pick.ref] : [pick.kind, pick.id]);
}

/** 칸 머리 — 높이 고정(칸끼리 지면 윗선이 맞게), 칸들이 함께 세로로 움직일 때 위에 붙어 있다. */
function Head({ draft, children }: { draft?: boolean; children: ReactNode }) {
  return (
    <div
      className={
        "sticky top-0 z-10 box-border flex h-[134px] flex-none flex-col gap-1.5 rounded-field px-3 py-2.5 " +
        (draft ? "bg-ok-soft" : "bg-surface")
      }
    >
      {children}
    </div>
  );
}

type Hover = { hot: number | null; onHover: (line: number | null) => void };

function DraftColumn({ column, lines, hot, onHover }: { column: Column; lines: Array<Item | "gone" | null> } & Hover) {
  return (
    <section aria-label={`${column.title} (작성 중)`} className="flex min-w-0 flex-[1_1_0] flex-col gap-2">
      <Head draft>
        <div className="flex items-center gap-2">
          <h2 className="m-0 min-w-0 flex-1 truncate text-strong font-semibold">{column.title}</h2>
          <span className="shrink-0 rounded-chip px-2 py-[3px] text-caption whitespace-nowrap text-ok shadow-[inset_0_0_0_1px_currentColor]">
            {column.badge}
          </span>
        </div>
        <p className="m-0 flex-1 font-mono text-caption text-muted">{column.summary}</p>
      </Head>
      <Paper column={column} lines={lines} hot={hot} onHover={onHover} draft />
    </section>
  );
}

function PickedColumn({
  column,
  lines,
  applyDisabled,
  onApply,
  onRemove,
  hot,
  onHover,
}: {
  column: Column;
  lines: Array<Item | "gone" | null>;
  applyDisabled: boolean;
  onApply: () => void;
  onRemove: () => void;
} & Hover) {
  const counts = column.counts;
  return (
    <section aria-label={column.title} className="flex min-w-0 flex-[1_1_0] flex-col gap-2">
      <Head>
        <div className="flex items-center gap-2">
          <h2 className="m-0 min-w-0 flex-1 truncate text-strong font-semibold">{column.title}</h2>
          <Badge>{column.badge}</Badge>
        </div>
        <p
          className="m-0 flex-1 font-mono text-caption text-muted"
          aria-label={
            counts
              ? `같은 약재 ${counts.same}, 용량이 다른 약재 ${counts.diff}, 작성 중에 없는 약재 ${counts.extra}, 이 처방에 없는 약재 ${counts.missing}`
              : undefined
          }
        >
          {column.summary}
        </p>
        <div className="flex flex-none items-center gap-1.5">
          <Button variant="primary" dialog aria-label={`${column.title} 얹기`} disabled={applyDisabled} onClick={onApply}>
            얹기
          </Button>
          <Button variant="soft" dialog aria-label={`${column.title} 비우기`} onClick={onRemove}>
            비우기
          </Button>
          {column.apply_note ? (
            <span className="line-clamp-2 min-w-0 text-caption text-muted" title={column.apply_note}>
              {column.apply_note}
            </span>
          ) : null}
        </div>
      </Head>
      <Paper column={column} lines={lines} hot={hot} onHover={onHover} />
    </section>
  );
}

function UnreadableColumn({
  column,
  onRetry,
  onRemove,
}: {
  column: Unreadable;
  onRetry: () => void;
  onRemove: () => void;
}) {
  return (
    <section aria-label="불러오지 못한 칸" className="flex min-w-0 flex-[1_1_0] flex-col gap-2">
      <Head>
        <h2 className="m-0 text-strong font-semibold text-muted">불러오지 못한 칸</h2>
        <span className="flex-1" />
        <div className="flex flex-none gap-1.5">
          <Button variant="primary" dialog disabled>
            얹기
          </Button>
          <Button variant="soft" dialog aria-label="불러오지 못한 칸 비우기" onClick={onRemove}>
            비우기
          </Button>
        </div>
      </Head>
      <div className="flex flex-1 flex-col items-center justify-center gap-2 rounded-field border border-dashed border-line-strong p-4 text-center">
        <strong className="text-body font-semibold text-ink">이 처방을 불러오지 못했습니다</strong>
        <span className="text-small text-muted">{column.message}</span>
        <div className="flex gap-1.5">
          {column.retry ? (
            <Button variant="outline" onClick={onRetry}>
              다시 시도
            </Button>
          ) : null}
          <Button variant="soft" onClick={onRemove}>
            비우기
          </Button>
        </div>
      </div>
    </section>
  );
}

/** 불러오는 중 — 칸 머리 자리와 빈 줄만 그린다(뼈대 그림을 쓰지 않는다). */
function LoadingColumn({ lines }: { lines: number }) {
  return (
    <section aria-label="불러오는 중" className="flex min-w-0 flex-[1_1_0] flex-col gap-2">
      <Head>
        <span className="text-small text-muted">불러오는 중</span>
      </Head>
      <div className="cmp-body">
        <table className="cmp-strip">
          <tbody>
            {Array.from({ length: lines }, (_, i) => (
              <tr key={i}>
                <td />
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** 흰 지면 — Code 줄 · 머리 줄 · 약재 줄 · 발(사양서 5-1). 표시는 담은 칸에만 있다. */
function Paper({
  column,
  lines,
  hot,
  onHover,
  draft = false,
}: { column: Column; lines: Array<Item | "gone" | null>; draft?: boolean } & Hover) {
  const rowProps = (i: number) => ({
    className: i === hot ? "cmp-same" : undefined,
    onMouseEnter: () => onHover(i),
  });
  return (
    <div className="cmp-body">
      <div className="cmp-codeline">
        <span>Code</span>
        <span>{column.title}</span>
      </div>
      <table className="cmp-strip">
        <colgroup>
          <col className="c-mark" />
          <col className="c-no" />
          <col />
          <col className="c-don" />
          <col className="c-gram" />
        </colgroup>
        <thead>
          <tr>
            <th className="c-mark">
              <span className="sr-only">표시</span>
            </th>
            <th>No.</th>
            <th>약재명</th>
            <th>돈</th>
            <th>그램</th>
          </tr>
        </thead>
        <tbody onMouseLeave={() => onHover(null)}>
          {lines.map((line, i) =>
            line === "gone" ? (
              <tr key={i} {...rowProps(i)}>
                <td className="c-mark" />
                <td />
                <td className="gone">
                  <span aria-label={GONE_LABEL}>—</span>
                </td>
                <td />
                <td />
              </tr>
            ) : line === null ? (
              <tr key={i} {...rowProps(i)}>
                <td className="c-mark" />
                <td />
                <td />
                <td />
                <td />
              </tr>
            ) : (
              <tr key={i} {...rowProps(i)}>
                <td className="c-mark">
                  {!draft && line.mark && MARK_GLYPH[line.mark] ? (
                    <b className="cmp-pen" aria-label={MARK_LABEL[line.mark]}>
                      {MARK_GLYPH[line.mark]}
                    </b>
                  ) : !draft && line.mark === "diff" ? (
                    <span className="sr-only">{MARK_LABEL.diff}</span>
                  ) : null}
                </td>
                <td>{line.no}</td>
                <td className={!draft && line.mark === "extra" ? "cmp-pen" : undefined}>{line.herb_name}</td>
                <td>
                  <span className={!draft && line.mark && line.mark !== "extra" ? "cmp-circle" : undefined}>
                    {line.don}
                  </span>
                </td>
                <td>{line.gram}</td>
              </tr>
            ),
          )}
        </tbody>
      </table>
      <div className="cmp-foot">
        <div>
          첩수 <b>{column.chub_count}</b> 貼
        </div>
        <div>
          약재 <b>{column.herb_count}</b> 종
        </div>
        <div>
          약재총량 <b>{column.total_herb_g}</b> g
        </div>
      </div>
    </div>
  );
}
