// 목록 자리 — 처방전 화면 3열 환자 카드 아래의 늘 보이는 목록(console-look 사양서 3-4, ADR-004 결정 16-1).
//
// - 주기 조회는 요청을 하나만 띄운다. 앞 요청이 안 끝나면 다음을 보내지 않고, 창이 가려지면 멈춘다.
//   5초 안에 답이 없으면 그 요청을 버리고 「응답 없음」. 늦게 도착한 앞 요청의 응답은 버린다.
// - 상태가 정상이 아니면 줄을 비운다 — 낡은 명단으로 엉뚱한 환자를 열지 않는다.
// - 줄에는 불투명 `ref`뿐이다. 화면은 지금 환자와 같은 사람인지 판정하지 않는다.
import { useEffect, useRef, useState, type ReactNode } from "react";

import { api } from "@/api/client";
import { Notice, type NoticeTone } from "@/components/ui";

import type { ExtRow, ListOut } from "./slots";

const CLIENT_TIMEOUT_MS = 5000;

export type ListView = {
  state: ListOut["state"] | "loading";
  rows: ReadonlyArray<ExtRow>;
  more: boolean;
  message: string;
  /** 마지막으로 정상 응답을 받은 시각(HH:MM). */
  updatedAt: string | null;
};

const LOADING: ListView = { state: "loading", rows: [], more: false, message: "", updatedAt: null };

function clock(): string {
  return new Date().toTimeString().slice(0, 5);
}

/** `pollSeconds`마다 목록을 묻는다. `extId`가 null이면 묻지 않는다. */
export function useListRows(extId: string | null, pollSeconds: number): ListView {
  const [view, setView] = useState<ListView>(LOADING);
  const seq = useRef(0);

  useEffect(() => {
    if (extId === null) return;
    let stopped = false;
    let inflight = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const schedule = () => {
      if (!stopped) timer = setTimeout(() => void tick(), pollSeconds * 1000);
    };
    const tick = async () => {
      if (stopped) return;
      if (document.hidden) {
        schedule();
        return;
      }
      const mine = ++seq.current;
      inflight = true;
      const abort = new AbortController();
      const limit = setTimeout(() => abort.abort(), CLIENT_TIMEOUT_MS);
      try {
        const { data } = await api.GET("/api/ext/{ext_id}/list", {
          params: { path: { ext_id: extId } },
          signal: abort.signal,
        });
        if (mine !== seq.current || stopped) return;
        if (data) {
          setView({
            state: data.state,
            rows: data.state === "ok" ? data.rows : [],
            more: data.more,
            message: data.message,
            updatedAt: data.state === "ok" ? clock() : null,
          });
        } else {
          setView({ state: "broken", rows: [], more: false, message: "", updatedAt: null });
        }
      } catch {
        if (mine !== seq.current || stopped) return;
        setView({ state: "no_answer", rows: [], more: false, message: "", updatedAt: null });
      } finally {
        clearTimeout(limit);
        inflight = false;
        if (mine === seq.current) schedule();
      }
    };

    const onVisible = () => {
      // 앞 요청이 도는 중이면 그 요청이 끝나며 다음을 잡는다 — 요청은 하나만 띄운다.
      if (!document.hidden && !inflight) {
        clearTimeout(timer);
        void tick();
      }
    };
    document.addEventListener("visibilitychange", onVisible);
    void tick();
    return () => {
      stopped = true;
      seq.current += 1;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [extId, pollSeconds]);

  return extId === null ? LOADING : view;
}

/** 상태 문구(사양서 2-3). 정상이고 줄이 있으면 null. */
function stateText(view: ListView): { title: string; detail: string } | null {
  switch (view.state) {
    case "loading":
    case "connecting":
      return { title: "연결하는 중입니다", detail: "잠시만 기다려 주세요." };
    case "offline":
      return {
        title: "연결이 끊겼습니다",
        detail:
          "낡은 명단은 지웠습니다. 다시 이어지면 목록이 돌아옵니다. 그동안은 환자 카드에서 환자를 찾으세요.",
      };
    case "no_answer":
      return { title: "답이 오지 않습니다", detail: "5초 안에 답이 없었습니다. 곧 다시 물어봅니다." };
    case "ok":
      return view.rows.length === 0 ? { title: "기다리는 환자가 없습니다", detail: "" } : null;
    default:
      return { title: "목록을 쓸 수 없습니다", detail: view.message };
  }
}

/** 2·3열을 나란히 두는 폭(사양서 3-6). 이보다 좁으면 한 열로 합친다. */
const WIDE = "(min-width: 1650px)";

function useWide(): boolean {
  const [wide, setWide] = useState(() =>
    typeof window.matchMedia === "function" ? window.matchMedia(WIDE).matches : true,
  );
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const media = window.matchMedia(WIDE);
    const onChange = () => setWide(media.matches);
    media.addEventListener("change", onChange);
    onChange();
    return () => media.removeEventListener("change", onChange);
  }, []);
  return wide;
}

function Freshness({ view }: { view: ListView }) {
  const [dot, text] =
    view.state === "ok"
      ? ["bg-primary", `${view.updatedAt ?? ""} 갱신`]
      : view.state === "loading" || view.state === "connecting"
        ? ["bg-warn-dot", "연결 중"]
        : view.state === "offline"
          ? ["bg-danger-dot", "끊김"]
          : view.state === "no_answer"
            ? ["bg-danger-dot", "응답 없음"]
            : ["bg-danger-dot", "쓸 수 없음"];
  return (
    <span role="status" className="flex shrink-0 items-center gap-1.5 text-caption text-muted">
      <span aria-hidden="true" className={`size-2 rounded-pill ${dot}`} />
      {text}
    </span>
  );
}

function groups(rows: ReadonlyArray<ExtRow>): Array<{ name: string; rows: ExtRow[] }> {
  const out: Array<{ name: string; rows: ExtRow[] }> = [];
  for (const row of rows) {
    const group = row.group ?? "";
    let bucket = out.find((g) => g.name === group);
    if (!bucket) {
      bucket = { name: group, rows: [] };
      out.push(bucket);
    }
    bucket.rows.push(row);
  }
  return out;
}

export type PanelNotice = { tone: NoticeTone; title: string; action?: ReactNode };

/**
 * 목록 자리(결정 16-1). 머리 = 목록 이름 · 줄 수 · 갱신 시각/상태, 줄 = 첫 딱지 + 이름 한 줄. 남는 높이를 다 쓰고
 * 안에서 스크롤한다 — 줄은 ref로 그대로 남아 갱신 때 스크롤 위치가 지켜진다. 고를 수 없는 줄은 누를 수 없고 사유 딱지가
 * 붙는다(결정 14-4). 좁은 창에서 환자를 정하면 머리 한 줄로 접힌다(결정 16-3).
 */
export function ListPanel({
  title,
  view,
  notice,
  pendingRef,
  hasPatient,
  disabled,
  className = "",
  onPick,
}: {
  title: string;
  view: ListView;
  notice: PanelNotice | null;
  /** 판정 요청 중인 줄 — 그 줄만 막는다. */
  pendingRef: string | null;
  /** 환자가 정해졌다 — 좁은 창이면 접는다. */
  hasPatient: boolean;
  /** 저장·발행 등이 도는 중 — 줄을 고르지 못하게 한다. */
  disabled: boolean;
  className?: string;
  onPick: (row: ExtRow) => void;
}) {
  const wide = useWide();
  const [expanded, setExpanded] = useState(false);
  useEffect(() => setExpanded(false), [hasPatient]);
  const foldable = !wide && hasPatient;
  const folded = foldable && !expanded;
  const text = stateText(view);
  const sections = groups(view.rows);
  const head = (
    <>
      <h2 id="ext-list-title" className="m-0 min-w-0 truncate text-strong font-bold">
        {title}
      </h2>
      {view.state === "ok" ? <span className="text-body text-muted tabular">{view.rows.length}</span> : null}
      <span className="ml-auto">
        <Freshness view={view} />
      </span>
    </>
  );
  return (
    <section
      aria-labelledby="ext-list-title"
      className={`flex flex-col rounded-field bg-surface px-5 py-4 ${folded ? "flex-none" : "min-h-0 flex-1"} ${className}`}
    >
      {foldable ? (
        <button
          type="button"
          aria-expanded={!folded}
          onClick={() => setExpanded(!expanded)}
          className="flex w-full cursor-pointer items-center gap-3 border-0 bg-transparent p-0 text-left text-ink"
        >
          {head}
        </button>
      ) : (
        <div className="flex items-center gap-3">{head}</div>
      )}
      {folded ? null : (
        <>
          {notice ? (
            <div className="mt-3">
              <Notice tone={notice.tone} title={notice.title} action={notice.action} />
            </div>
          ) : null}
          <div className="mt-2 min-h-0 flex-1 overflow-y-auto">
            {text ? (
              <div className="flex flex-col gap-1 py-4">
                <p className="m-0 text-body font-bold text-ink">{text.title}</p>
                {text.detail ? <p className="m-0 text-small text-muted">{text.detail}</p> : null}
              </div>
            ) : (
              <div className="flex flex-col gap-2">
                {sections.map((section) => (
                  <div key={section.name} className="flex flex-col">
                    {section.name ? (
                      <p className="m-0 mb-1 text-caption">
                        <span className="font-bold text-ink">{section.name}</span>{" "}
                        <span className="text-muted">{section.rows.length}</span>
                      </p>
                    ) : null}
                    {section.rows.map((row) => {
                      const reason = row.disabled_reason ?? "";
                      const badge = (row.badges ?? [])[0] ?? "";
                      return (
                        <button
                          key={row.ref}
                          type="button"
                          disabled={reason !== "" || disabled || pendingRef === row.ref}
                          onClick={() => onPick(row)}
                          aria-label={[badge, row.title, reason].filter(Boolean).join(", ")}
                          className={
                            "flex min-h-12 items-center gap-3 border-0 border-b border-solid border-line bg-transparent px-2 text-left " +
                            (reason
                              ? "cursor-default text-faint"
                              : "cursor-pointer text-ink hover:bg-surface-soft active:bg-surface-soft disabled:cursor-default disabled:opacity-45")
                          }
                        >
                          {badge ? (
                            <span className="flex h-6 shrink-0 items-center rounded-pill bg-bg px-2 text-caption text-muted">
                              {badge}
                            </span>
                          ) : null}
                          <span className="min-w-0 flex-1 truncate text-strong">{row.title}</span>
                          {reason ? (
                            <span className="flex h-6 shrink-0 items-center rounded-pill border border-solid border-warn px-2 text-caption text-warn">
                              {reason}
                            </span>
                          ) : null}
                        </button>
                      );
                    })}
                  </div>
                ))}
                {view.more ? <p className="m-0 text-small text-muted">더 있습니다.</p> : null}
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
