// 목록 자리 — 여는 단추와 목록 판(사양서 2절, ADR-004 §4-2).
//
// - 주기 조회는 요청을 하나만 띄운다. 앞 요청이 안 끝나면 다음을 보내지 않고, 창이 가려지면 멈춘다.
//   5초 안에 답이 없으면 그 요청을 버리고 「응답 없음」. 늦게 도착한 앞 요청의 응답은 버린다.
// - 상태가 정상이 아니면 줄을 비운다 — 낡은 명단으로 엉뚱한 환자를 열지 않는다.
// - 줄에는 불투명 `ref`뿐이다. 화면은 지금 환자와 같은 사람인지 판정하지 않는다.
import { useEffect, useRef, useState, type ReactNode } from "react";

import { api } from "@/api/client";
import { Button, Notice, type NoticeTone } from "@/components/ui";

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
          "낡은 명단은 지웠습니다. 다시 이어지면 목록이 돌아옵니다. 그동안은 「새로 입력」으로 환자를 찾으세요.",
      };
    case "no_answer":
      return { title: "답이 오지 않습니다", detail: "5초 안에 답이 없었습니다. 곧 다시 물어봅니다." };
    case "ok":
      return view.rows.length === 0 ? { title: "기다리는 환자가 없습니다", detail: "" } : null;
    default:
      return { title: "목록을 쓸 수 없습니다", detail: view.message };
  }
}

function isTrouble(view: ListView): boolean {
  return view.state !== "ok";
}

/** 환자·처방 줄의 「{목록 이름} N」 단추(사양서 2-1). */
export function ListButton({
  title,
  view,
  expanded,
  disabled,
  onClick,
}: {
  title: string;
  view: ListView;
  expanded: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  const text = stateText(view);
  const trouble = isTrouble(view);
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-expanded={expanded}
      aria-label={trouble && text ? `${title} — ${text.title}` : undefined}
      className={
        // 높이·모서리·글자는 옆의 처방일·처방명 입력칸(TextField)과 같다
        "flex h-11.5 shrink-0 items-center gap-2 self-end rounded-field bg-primary px-4 text-body " +
        "font-bold text-white disabled:opacity-45"
      }
    >
      <span>{title}</span>
      {trouble ? (
        <span aria-hidden="true" className="size-2.5 rounded-pill bg-warn-dot" />
      ) : (
        <span className="flex h-5.5 min-w-5.5 items-center justify-center rounded-pill bg-white px-1.5 font-extrabold text-primary">
          {view.rows.length}
        </span>
      )}
    </button>
  );
}

function Freshness({ view }: { view: ListView }) {
  const [dot, text] =
    view.state === "ok"
      ? ["bg-primary", `${view.updatedAt ?? ""} 갱신`]
      : view.state === "loading" || view.state === "connecting"
        ? ["bg-warn-dot", "연결 중"]
        : view.state === "offline"
          ? ["bg-danger", "끊김"]
          : view.state === "no_answer"
            ? ["bg-danger", "응답 없음"]
            : ["bg-danger", "쓸 수 없음"];
  return (
    <span role="status" className="flex items-center gap-1.5 text-caption text-muted">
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

/** 약재 표 위에 겹치는 목록 판(사양서 2-2). */
export function ListPanel({
  view,
  notice,
  pendingRef,
  onPick,
  onClose,
}: {
  view: ListView;
  notice: PanelNotice | null;
  /** 판정 요청 중인 줄 — 그 줄만 막는다. */
  pendingRef: string | null;
  onPick: (row: ExtRow) => void;
  onClose: () => void;
}) {
  const text = stateText(view);
  const sections = groups(view.rows);
  return (
    <section
      aria-labelledby="ext-list-title"
      className="absolute inset-0 flex flex-col rounded-card bg-surface px-6 py-5 shadow-card"
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <div className="mb-3 flex items-center gap-4">
        <h2 id="ext-list-title" className="m-0 text-title font-extrabold">
          누구의 처방을 쓸까요?
        </h2>
        <span className="ml-auto">
          <Freshness view={view} />
        </span>
        <Button variant="soft" onClick={onClose}>
          닫기
        </Button>
      </div>
      {notice ? (
        <div className="mb-3">
          <Notice tone={notice.tone} title={notice.title} action={notice.action} />
        </div>
      ) : null}
      <div className="min-h-0 flex-1 overflow-y-auto">
        {text ? (
          <div className="flex flex-col gap-1 py-6">
            <p className="m-0 text-body font-bold text-ink">{text.title}</p>
            {text.detail ? <p className="m-0 text-small text-muted">{text.detail}</p> : null}
          </div>
        ) : (
          <div className={sections.length > 1 ? "grid grid-cols-2 gap-x-7 gap-y-2" : "flex flex-col gap-2"}>
            {sections.map((section) => (
              <div key={section.name} className="flex flex-col">
                {section.name ? (
                  <p className="m-0 mb-1 text-caption">
                    <span className="font-bold text-ink">{section.name}</span>{" "}
                    <span className="text-muted">{section.rows.length}</span>
                  </p>
                ) : null}
                {section.rows.map((row) => (
                  <button
                    key={row.ref}
                    type="button"
                    disabled={pendingRef === row.ref}
                    onClick={() => onPick(row)}
                    aria-label={[row.title, row.subtitle, ...(row.badges ?? []).slice(0, 3)]
                      .filter(Boolean)
                      .join(", ")}
                    className={
                      "flex min-h-15 items-center gap-3 border-b border-line px-2.5 text-left " +
                      "hover:bg-surface-soft active:bg-surface-soft disabled:opacity-45"
                    }
                  >
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="truncate text-[18px] font-bold">{row.title}</span>
                      {row.subtitle ? (
                        <span className="truncate text-caption text-muted">{row.subtitle}</span>
                      ) : null}
                    </span>
                    {(row.badges ?? []).slice(0, 3).map((badge, index) => (
                      <span
                        key={index}
                        className="flex h-6 shrink-0 items-center rounded-pill border border-line-strong bg-bg px-2 text-caption text-muted"
                      >
                        {badge}
                      </span>
                    ))}
                  </button>
                ))}
              </div>
            ))}
            {view.more ? <p className="m-0 text-small text-muted">더 있습니다.</p> : null}
          </div>
        )}
      </div>
    </section>
  );
}
