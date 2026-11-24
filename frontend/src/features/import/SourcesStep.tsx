// ③ 나머지 파일 넣기 → 미리보기 → 가져오기 → 결과(여정 J4·J5).
// 서버가 파일별 마지막 결과를 기억한다(ADR-003 7-2). 화면은 서버가 내준 다음 차례의 번호를 5개씩 나눠 보낸다.
// 미리보기는 누를 때마다 아직 확인하지 않은 파일을 한 차례(최대 round_size개) 확인하고, 가져오기는 확인해서
// 가져올 수 있는 파일을 차례로 끝까지 가져온다. 취소는 다음 묶음을 보내지 않는 것이고, 다시 누르면 남은 것부터 잇는다.
// 결과는 화면에만 보인다 — 파일로 저장하지 않는다(원장님 결정).
import { useEffect, useRef, useState } from "react";
import { useBlocker } from "react-router";

import { canChooseImport } from "@/api/bridge";
import { api } from "@/api/client";
import type { components } from "@/api/schema";
import { useImporting } from "@/app/session";
import { Button, Card, ConfirmDialog, Notice } from "@/components/ui";

import { REASON_LABELS, type SkipReason } from "./fields";
import { errorMessage, pick, shown, upload } from "./upload";

type Source = components["schemas"]["SourceOut"];
type FileResult = components["schemas"]["FileResultOut"];
type Counts = components["schemas"]["CountsOut"];
type Skipped = components["schemas"]["SkippedOut"];

/** 한 번에 서버에 보내는 파일 수 — 묶음마다 진행 표시가 갱신된다. 서버는 50개 넘게 받지 않는다. */
export const IMPORT_CHUNK = 5;

/** 드롭 뒤 파이썬 처리기가 내는 고정 사건(경로를 싣지 않는다 — ADR-003 3-2). */
const SOURCES_EVENT = "yakdong:import-sources";

const NO_COUNTS: Counts = { total: 0, unchecked: 0, ok: 0, skipped: 0, imported: 0 };

type Run = {
  mode: "check" | "commit";
  done: number;
  total: number;
  results: FileResult[];
  /** 끝났는가. 끝나지 않았으면 진행 중. */
  finished: boolean;
  /** 취소로 보내지 않은 파일 수. */
  cancelled: number;
  failed: Source[];
  error: string | null;
  /** 시작·끝 시각(ms) — 경과·남은 시간 표시용. */
  startedAt: number;
  endedAt: number | null;
};

export function SourcesStep({ enabled }: { enabled: boolean }) {
  const [counts, setCounts] = useState<Counts>(NO_COUNTS);
  const [firstSources, setFirstSources] = useState<Source[]>([]);
  const [roundSize, setRoundSize] = useState(0);
  const [skippedAll, setSkippedAll] = useState<Skipped>({ results: [], by_reason: {} });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [preview, setPreview] = useState<Run | null>(null);
  const [result, setResult] = useState<Run | null>(null);
  const cancel = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const setImporting = useImporting();
  const bridge = canChooseImport();
  const running = (preview && !preview.finished) || (result && !result.finished);
  // 가져오기를 눌러 묶음 번호(begin)를 기다리는 동안 — 아직 result가 없어도 가져오기 중으로 본다.
  const [starting, setStarting] = useState(false);
  const importingNow = starting || Boolean(result && !result.finished);
  // 미리보기·가져오기가 도는 동안 앱 안에서 다른 화면으로 가려 하면 먼저 묻는다 — 떠나면 남은 묶음을 보내지 않는다.
  const blocker = useBlocker(Boolean(running) || starting);
  // 화면을 떠났다 — drive가 처음에 cancel을 되돌려도 남은 묶음을 보내지 않게 따로 둔다.
  const left = useRef(false);

  /** 서버의 목록 요약·누적 건너뜀을 다시 읽는다. 넣은 파일 수를 돌려준다(못 읽으면 -1). */
  const refresh = async (): Promise<number> => {
    const { data } = await api.GET("/api/import/session");
    if (!data) return -1;
    setCounts(data.counts);
    setFirstSources(data.first_sources);
    setRoundSize(data.round_size);
    const skipped = await api.GET("/api/import/skipped");
    if (skipped.data) setSkippedAll(skipped.data);
    return data.counts.total;
  };

  // 넣기·미리보기·가져오기 중 하나가 도는 중인가. 사건 처리기가 최신 값을 읽게 ref로 둔다.
  const active = useRef(false);
  // 도는 동안 파이썬 드롭이 들어왔다 — 끝난 뒤 목록을 다시 읽는다.
  const droppedWhileActive = useRef(false);

  /** 한 가지 일을 돌린다. 끝나면 서버 요약을 다시 읽고, 도는 동안 들어온 드롭을 알린다. */
  const work = async (fn: () => Promise<void>) => {
    active.current = true;
    try {
      await fn();
    } finally {
      active.current = false;
      await refresh().catch(() => undefined);
      if (droppedWhileActive.current) {
        droppedWhileActive.current = false;
        setMessage("진행 중에 놓은 파일이 목록에 더해졌습니다. 「미리보기」로 이어서 확인해 주세요.");
      }
    }
  };

  // 끌어다 놓은 파일은 파이썬 처리기가 서버 목록에 넣고 사건만 낸다 — 받으면 목록을 다시 읽는다.
  const count = useRef(0);
  count.current = counts.total;
  useEffect(() => {
    if (!bridge) return;
    const onSources = () => {
      if (active.current) {
        droppedWhileActive.current = true;
        return;
      }
      const before = count.current;
      void refresh().then((after) => {
        setPreview(null);
        setResult(null);
        setMessage(
          after === before ? "새로 들어온 파일이 없습니다. 파일이 아주 많으면 폴더를 나눠 넣어 주세요." : null,
        );
      });
    };
    window.addEventListener(SOURCES_EVENT, onSources);
    return () => window.removeEventListener(SOURCES_EVENT, onSources);
  }, [bridge]);

  // 화면을 떠나면 다음 묶음을 보내지 않고 창 닫기 확인을 거둔다.
  useEffect(
    () => () => {
      cancel.current = true;
      left.current = true;
      setImporting(false);
    },
    [setImporting],
  );

  const add = (run: () => Promise<void>) =>
    work(async () => {
      setBusy(true);
      setMessage(null);
      try {
        await run();
      } catch (error) {
        setMessage(shown(error));
      } finally {
        setPreview(null);
        setResult(null);
        setBusy(false);
      }
    });

  const uploadFiles = (files: File[]) =>
    void add(async () => {
      for (const file of files) await upload("sources", file);
    });

  const onDrop = (event: React.DragEvent) => {
    // 다리가 있는 창에서는 파이썬 처리기가 받는다 — 여기서 올리면 두 번 들어간다.
    if (bridge || !enabled || active.current) return;
    const files = Array.from(event.dataTransfer.files);
    if (files.length > 0) uploadFiles(files);
  };

  /**
   * 서버가 내준 차례의 번호를 묶음으로 나눠 보낸다. ``once``면 한 차례만, 아니면 빈 차례가 올 때까지 잇는다.
   * 묶음 하나가 실패하면 거기서 멈춘다.
   */
  const drive = async (
    mode: "check" | "commit",
    total: number,
    once: boolean,
    batch: string | null,
    set: (run: Run) => void,
  ) => {
    cancel.current = false;
    let run: Run = {
      mode,
      done: 0,
      total,
      results: [],
      finished: false,
      cancelled: 0,
      failed: [],
      error: null,
      startedAt: Date.now(),
      endedAt: null,
    };
    set(run);
    rounds: for (;;) {
      let targets: Source[];
      try {
        const { data } = await api.GET("/api/import/next", { params: { query: { stage: mode } } });
        if (!data) {
          run = { ...run, error: "다음 차례를 받지 못했습니다." };
          break;
        }
        targets = data;
      } catch {
        run = { ...run, error: "서버에 닿지 못했습니다." };
        break;
      }
      if (targets.length === 0) break;
      if (run.done + targets.length > run.total) run = { ...run, total: run.done + targets.length };
      for (let start = 0; start < targets.length; start += IMPORT_CHUNK) {
        if (cancel.current || left.current) {
          run = { ...run, cancelled: run.total - run.done };
          break rounds;
        }
        const chunk = targets.slice(start, start + IMPORT_CHUNK);
        const ids = chunk.map((s) => s.id);
        try {
          const { data, error } =
            mode === "check"
              ? await api.POST("/api/import/check", { body: { ids, restart: false } })
              : await api.POST("/api/import/commit", { body: { batch: batch ?? "", ids } });
          if (!data) {
            run = {
              ...run,
              failed: targets.slice(start),
              error: errorMessage(error, mode === "check" ? "미리보기에 실패했습니다." : "저장에 실패했습니다."),
            };
            break rounds;
          }
          run = { ...run, done: run.done + chunk.length, results: [...run.results, ...data.results] };
          set(run);
        } catch {
          run = { ...run, failed: targets.slice(start), error: "서버에 닿지 못했습니다." };
          break rounds;
        }
      }
      if (once) break;
    }
    set({ ...run, finished: true, endedAt: Date.now() });
  };

  const check = () => {
    setResult(null);
    setMessage(null);
    void work(() => drive("check", Math.min(counts.unchecked, roundSize), true, null, setPreview));
  };

  const commit = () =>
    work(async () => {
      setMessage(null);
      setImporting(true);
      setStarting(true);
      try {
        const { data, error } = await api.POST("/api/import/begin");
        setStarting(false);
        if (!data) {
          setMessage(errorMessage(error, "가져오기를 시작하지 못했습니다."));
          return;
        }
        await drive("commit", counts.ok, false, data.batch, setResult);
        setPreview(null);
      } catch {
        setMessage("서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.");
      } finally {
        setStarting(false);
        setImporting(false);
      }
    });

  const disabled = !enabled || busy || Boolean(running);

  return (
    <Card title="2. 나머지 파일 가져오기">
      <div className="flex flex-col gap-4" onDragOver={(e) => e.preventDefault()} onDrop={onDrop}>
        {!enabled ? (
          <p className="m-0 text-small text-muted">샘플 템플릿을 저장하면 파일을 넣을 수 있습니다.</p>
        ) : null}
        <div className="flex flex-wrap items-center gap-3">
          {bridge ? (
            <>
              <Button variant="outline" disabled={disabled} onClick={() => void add(async () => void (await pick("files")))}>
                파일 고르기
              </Button>
              <Button variant="outline" disabled={disabled} onClick={() => void add(async () => void (await pick("folder")))}>
                폴더 고르기
              </Button>
            </>
          ) : (
            <>
              <Button variant="outline" disabled={disabled} onClick={() => fileInput.current?.click()}>
                파일 올리기
              </Button>
              <input
                ref={fileInput}
                type="file"
                accept=".xlsx,.xls,.xlsm,.xlsb"
                multiple
                aria-label="가져올 파일"
                className="hidden"
                onChange={(event) => {
                  const files = Array.from(event.target.files ?? []);
                  event.target.value = "";
                  if (files.length > 0) uploadFiles(files);
                }}
              />
            </>
          )}
          <span className="text-body">
            넣은 파일 <span className="font-bold tabular">{counts.total}</span>개
          </span>
        </div>
        <p className="m-0 rounded-field border-2 border-dashed border-line bg-surface px-4 py-3 text-small text-muted">
          {bridge
            ? "폴더나 파일을 이 창에 끌어다 놓아도 됩니다(폴더면 안의 모든 엑셀 파일). 폴더가 안 들어가면 「폴더 고르기」를 써 주세요."
            : "파일을 이 창에 끌어다 놓아도 됩니다. 개발 실행에서는 폴더를 넣을 수 없습니다."}
        </p>

        {message ? <Notice tone="error" title={message} /> : null}

        {counts.total > 0 ? (
          <details>
            <summary className="cursor-pointer text-small">넣은 파일 보기</summary>
            <ul className="m-0 mt-2 max-h-48 list-none overflow-auto p-0 text-small">
              {firstSources.map((s) => (
                <li key={s.id} className="truncate">
                  {s.display}
                </li>
              ))}
              {counts.total > firstSources.length ? (
                <li className="text-muted">외 {counts.total - firstSources.length}개</li>
              ) : null}
            </ul>
          </details>
        ) : null}

        {counts.total > 0 ? <Overview counts={counts} skipped={skippedAll} /> : null}

        <div className="flex flex-wrap items-center gap-3">
          <Button variant="outline" disabled={disabled || counts.unchecked === 0} onClick={check}>
            미리보기
          </Button>
          <Button variant="primary" disabled={disabled || counts.ok === 0} onClick={() => void commit()}>
            가져오기{counts.ok > 0 ? ` (${counts.ok}개)` : ""}
          </Button>
          {running ? (
            <Button variant="soft" onClick={() => (cancel.current = true)}>
              취소
            </Button>
          ) : null}
        </div>
        {counts.unchecked > 0 && roundSize > 0 ? (
          <p className="m-0 text-small text-muted">
            미리보기는 아직 확인하지 않은 파일을 한 번에 최대 {roundSize}개씩 확인합니다. 다시 누르면 이어서 확인합니다.
          </p>
        ) : null}

        {preview ? <RunView run={preview} /> : null}
        {result ? <RunView run={result} /> : null}
      </div>
      <ConfirmDialog
        open={blocker.state === "blocked"}
        title={`${importingNow ? "가져오기" : "미리보기"}가 진행 중입니다`}
        cancelLabel="머무르기"
        confirmLabel="멈추고 이동"
        onCancel={() => blocker.reset?.()}
        onConfirm={() => blocker.proceed?.()}
      >
        지금 이동하면 남은 파일은 {importingNow ? "가져오지" : "확인하지"} 않고 멈추며, 이 화면의 결과는
        사라집니다. 다시 와서 누르면 남은 파일부터 이어서 합니다.
      </ConfirmDialog>
    </Card>
  );
}

/** 넣은 파일 전체의 진행 — 서버가 기억한 상태로 센다. 건너뛴 파일은 차례를 넘어 사유별로 모아 보인다. */
function Overview({ counts, skipped }: { counts: Counts; skipped: Skipped }) {
  const finished = counts.imported + counts.skipped;
  const percent = counts.total > 0 ? Math.floor((finished / counts.total) * 100) : 0;
  return (
    <section aria-label="전체 진행" className="flex flex-col gap-2 rounded-field border border-line bg-surface px-4 py-3">
      <div
        role="progressbar"
        aria-label="전체 진행"
        aria-valuemin={0}
        aria-valuemax={counts.total}
        aria-valuenow={finished}
        className="h-3 overflow-hidden rounded-chip bg-sunken"
      >
        <div className="h-full bg-primary transition-[width]" style={{ width: `${percent}%` }} />
      </div>
      <p className="m-0 text-small tabular">
        전체 {counts.total}개 중 {percent}% 마침 — 가져옴 {counts.imported} · 건너뜀 {counts.skipped} · 확인했고 가져오기 전{" "}
        {counts.ok} · 아직 확인 안 함 {counts.unchecked}
      </p>
      <SkippedGroups skipped={skipped} />
    </section>
  );
}

/** 건너뛴 파일을 사유별로. 개수는 서버가 센 전체이고, 이름은 서버가 준 앞 일부만 보인다. */
function SkippedGroups({ skipped }: { skipped: Skipped }) {
  const files = new Map<SkipReason, FileResult[]>();
  for (const r of skipped.results) {
    if (!r.reason) continue;
    const list = files.get(r.reason);
    if (list) list.push(r);
    else files.set(r.reason, [r]);
  }
  const reasons = Object.entries(skipped.by_reason) as Array<[SkipReason, number]>;
  if (reasons.length === 0) return null;
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0">
      {reasons.map(([reason, total]) => {
        const shownFiles = files.get(reason) ?? [];
        return (
          <li key={reason}>
            <details>
              <summary className="cursor-pointer text-body">
                {REASON_LABELS[reason]} <span className="font-bold tabular">{total}</span>
              </summary>
              <ul className="m-0 mt-1 max-h-48 list-none overflow-auto pl-4 text-small">
                {shownFiles.map((f) => (
                  <li key={f.id}>
                    {f.display} — <span className="text-muted">{f.message || REASON_LABELS[reason]}</span>
                  </li>
                ))}
                {total > shownFiles.length ? <li className="text-muted">외 {total - shownFiles.length}개</li> : null}
              </ul>
            </details>
          </li>
        );
      })}
    </ul>
  );
}

function RunView({ run }: { run: Run }) {
  const isCheck = run.mode === "check";
  const good = run.results.filter((r) => r.status !== "skipped");
  const skipped = run.results.filter((r) => r.status === "skipped");
  const newPatients = good.filter((r) => r.new_patient).length;
  const noted = good.filter((r) => r.notes.length > 0);
  const stopped = run.cancelled > 0 || run.error !== null;

  return (
    <section aria-label={isCheck ? "미리보기 결과" : "가져오기 결과"} className="flex flex-col gap-3">
      <p className="m-0 text-body" aria-live="polite">
        {run.finished
          ? `${isCheck ? "미리보기" : "가져오기"}를 ${stopped ? "멈췄" : "마쳤"}습니다.`
          : `${isCheck ? "확인하는" : "가져오는"} 중입니다. 「취소」를 누르면 지금 묶음까지만 처리하고 멈춥니다.`}
      </p>
      <Progress run={run} />
      {run.error ? (
        <Notice
          tone="error"
          title={run.error}
          items={run.failed.length > 0 ? [`${run.failed.length}개 파일을 처리하지 못했습니다.`] : []}
        />
      ) : null}
      <div className="flex flex-wrap gap-6 text-strong">
        <span>
          {isCheck ? "가져올 수 있음" : "가져옴"} <span className="font-bold tabular">{good.length}</span>
        </span>
        <span>
          건너뜀 <span className="font-bold tabular">{skipped.length}</span>
        </span>
        {newPatients > 0 ? (
          <span className="text-body text-muted">
            {isCheck ? "새로 등록할" : "새로 등록한"} 환자 <span className="tabular">{newPatients}</span>명
          </span>
        ) : null}
      </div>
      {noted.length > 0 ? (
        <details>
          <summary className="cursor-pointer text-body">숫자로 읽지 못해 비워 둔 칸이 있는 파일 {noted.length}</summary>
          <ul className="m-0 mt-1 max-h-48 list-none overflow-auto pl-4 text-small">
            {noted.map((f) => (
              <li key={f.id}>
                {f.display} — <span className="text-muted">{f.notes.join(" · ")}</span>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {run.cancelled > 0 ? (
        <p className="m-0 text-body">
          취소로 <span className="font-bold tabular">{run.cancelled}</span>개를 {isCheck ? "확인하지" : "가져오지"} 않았습니다.
          「{isCheck ? "미리보기" : "가져오기"}」를 다시 누르면 이어서 합니다.
        </p>
      ) : null}
      {run.failed.length > 0 && !isCheck ? (
        // 응답을 못 받은 묶음은 서버가 이미 넣었을 수 있다. 다시 가져오면 들어간 것은 건너뛴다.
        <FileList title="저장하지 못했거나 확인하지 못함" files={run.failed} />
      ) : null}
    </section>
  );
}

/** 진행 막대·백분율·경과·남은 시간. 남은 시간은 지금까지의 평균 속도로 어림한다. 도는 동안 1초마다 다시 그린다. */
function Progress({ run }: { run: Run }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (run.finished) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [run.finished]);

  const percent = run.total > 0 ? Math.floor((run.done / run.total) * 100) : 0;
  const elapsed = (run.endedAt ?? Math.max(now, run.startedAt)) - run.startedAt;
  let remaining: string | null = null;
  if (!run.finished) {
    remaining =
      run.done > 0 ? `남은 시간 약 ${duration((elapsed / run.done) * (run.total - run.done))}` : "남은 시간 계산 중";
  }
  return (
    <div className="flex flex-col gap-1">
      <div
        role="progressbar"
        aria-label={run.mode === "check" ? "미리보기 진행" : "가져오기 진행"}
        aria-valuemin={0}
        aria-valuemax={run.total}
        aria-valuenow={run.done}
        className="h-3 overflow-hidden rounded-chip bg-sunken"
      >
        <div className="h-full bg-primary transition-[width]" style={{ width: `${percent}%` }} />
      </div>
      <p className="m-0 text-small text-muted tabular">
        {percent}% · {run.done} / {run.total}개 · {run.finished ? "걸린 시간" : "경과"} {duration(elapsed)}
        {remaining ? ` · ${remaining}` : ""}
      </p>
    </div>
  );
}

/** 밀리초 → 「1시간 5분」·「3분 20초」·「12초」. */
export function duration(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}시간 ${m}분`;
  if (m > 0) return `${m}분 ${s}초`;
  return `${s}초`;
}

function FileList({ title, files }: { title: string; files: ReadonlyArray<Source> }) {
  return (
    <details>
      <summary className="cursor-pointer text-body">
        {title} <span className="font-bold tabular">{files.length}</span>
      </summary>
      <ul className="m-0 mt-1 max-h-48 list-none overflow-auto pl-4 text-small">
        {files.map((f) => (
          <li key={f.id}>{f.display}</li>
        ))}
      </ul>
    </details>
  );
}
