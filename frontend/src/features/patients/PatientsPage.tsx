// 찾기 화면(`#/patients`) — 진입 파일. 001-N8이 채우고 010-N4가 찾기 탭으로 바꿨다. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// 사양서 docs/dev/design/find-tab/spec.md, ADR-009. 검색칸 하나로 「환자」·「처방」 두 묶음을 함께 찾는다.
// - 환자 묶음은 지금의 환자 찾기(`GET /api/patients?q=`)다. 고른 환자의 새 처방을 열고(`#/prescription?patient=<번호>`),
//   처방 목록 대화상자에서 저장한 처방을 다시 연다(`#/prescription?id=<번호>`).
// - 처방 묶음은 `GET /api/prescription/find`다. 기간 칸은 포커스를 잃거나 엔터 때의 글자로만 요청한다(ADR-009 3-5).
// - **동명이인을 자동으로 고르지 않는다** — 같은 이름이 여럿이면 모두 보이고 사람이 고른다.
// - 찾는 글자·기간 글자는 친 그대로 서버에 보낸다. 정규화·낱말 나누기·날짜 해석은 서버가 한다(ADR-002 3-5).
// - 날짜·첩수 표기는 서버가 만든 문자열 그대로다. 화면은 정렬·세기를 하지 않는다.
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router";

import { api } from "@/api/client";
import { Badge, Button, Notice, TextField } from "@/components/ui";

import { FoundSidePanel } from "./FoundSidePanel";
import { PatientFormDialog } from "./PatientFormDialog";
import { PatientPrescriptionsDialog } from "./PatientPrescriptionsDialog";
import type { FoundRow, PatientRef, PrescriptionFound } from "./types";

/** 치는 동안 요청을 줄이는 기다림. 처방전 미리보기와 같은 값이다. */
const SEARCH_DELAY_MS = 300;

type Dialog =
  | { kind: "closed" }
  | { kind: "register" }
  | { kind: "edit"; patient: PatientRef }
  | { kind: "prescriptions"; patient: PatientRef };

/** 확정한 기간 글자(칸이 포커스를 잃거나 엔터를 친 때의 값). */
type Period = { start: string; end: string };

/** 처방 찾기 결과 — 기간 거절(422)은 실패가 아니라 결과다. 직전 결과를 남기지 않는다(ADR-009 3-3). */
type FindResult = { kind: "found"; found: PrescriptionFound } | { kind: "rejected"; message: string };

export default function PatientsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState("");
  const [query, setQuery] = useState("");
  const [periodText, setPeriodText] = useState<Period>({ start: "", end: "" });
  const [period, setPeriod] = useState<Period>({ start: "", end: "" });
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [dialog, setDialog] = useState<Dialog>({ kind: "closed" });
  const [notice, setNotice] = useState<string | null>(null);
  const optionRefs = useRef(new Map<number, HTMLDivElement>());
  const saveButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(typed), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [typed]);

  const patients = useQuery({
    queryKey: ["patients", "search", query],
    queryFn: async () => {
      const { data } = await api.GET("/api/patients", { params: { query: { q: query } } });
      if (!data) throw new Error("patients");
      return data;
    },
    placeholderData: keepPreviousData,
  });

  // 검색칸·기간이 모두 비면 처방 묶음은 요청하지 않는다(ADR-009 3-4). 공백만 친 칸은 서버도 빈 것으로 본다.
  const findIdle = !query.trim() && !period.start.trim() && !period.end.trim();
  // 빈 검색칸을 지난 뒤 첫 응답 전까지는 앞 결과를 쥐지 않는다 — 비우기 전의 무관한 결과가 되살아나지 않게.
  const sinceIdle = useRef(false);
  if (findIdle) sinceIdle.current = true;
  const find = useQuery({
    queryKey: ["prescription", "find", query, period.start, period.end],
    enabled: !findIdle,
    queryFn: async (): Promise<FindResult> => {
      const { data, error, response } = await api.GET("/api/prescription/find", {
        params: { query: { q: query, start: period.start, end: period.end } },
      });
      if (data) return { kind: "found", found: data };
      if (response.status === 422 && error && "message" in error && typeof error.message === "string") {
        return { kind: "rejected", message: error.message };
      }
      throw new Error("find");
    },
    // 앞 결과를 쥔 채 다음 결과를 기다린다(빈 검색칸을 지난 직후는 빼고).
    placeholderData: (previous) => (sinceIdle.current ? undefined : previous),
  });
  if (!findIdle && find.data && !find.isPlaceholderData) sinceIdle.current = false;

  const result = findIdle ? null : find.data;
  const rows = result?.kind === "found" ? result.found.rows : [];
  const selected = rows.find((row) => row.id === selectedId) ?? null;
  const settled = !find.isPlaceholderData && !find.isFetching;

  // 고른 처방이 새 결과에서 빠졌거나 처방 묶음이 빈·거절·실패가 되면 고르기를 푼다(사양서 5-5).
  useEffect(() => {
    if (selectedId === null) return;
    if (findIdle || find.isError || (settled && !rows.some((row) => row.id === selectedId))) setSelectedId(null);
  }, [findIdle, find.isError, settled, rows, selectedId]);

  const confirmPeriod = (next: Period) => {
    setPeriodText(next);
    setPeriod(next);
  };

  const done = async (patient: PatientRef, verb: string) => {
    setDialog({ kind: "closed" });
    setNotice(`${verb} — ${patient.chart_no} ${patient.name}`);
    setTyped(patient.chart_no);
    setQuery(patient.chart_no);
    await queryClient.invalidateQueries({ queryKey: ["patients"] });
  };

  const focusRow = (row: FoundRow | undefined) => {
    if (row) optionRefs.current.get(row.id)?.focus();
  };

  const onListKey = (event: KeyboardEvent<HTMLDivElement>, row: FoundRow) => {
    const index = rows.findIndex((r) => r.id === row.id);
    const go = (target: FoundRow | undefined) => {
      event.preventDefault();
      if (!target) return;
      setSelectedId(target.id);
      focusRow(target);
    };
    if (event.key === "ArrowDown") go(rows[index + 1]);
    else if (event.key === "ArrowUp") go(rows[index - 1]);
    else if (event.key === "Home") go(rows[0]);
    else if (event.key === "End") go(rows[rows.length - 1]);
    else if (event.key === "Enter" || event.key === "ArrowRight") {
      event.preventDefault();
      setSelectedId(row.id);
      // 옆판이 그려진 뒤 그 단추로 간다
      setTimeout(() => saveButtonRef.current?.focus(), 0);
    }
  };

  const rxShown = !findIdle;
  const periodSet = Boolean(period.start || period.end);
  const rejected = result?.kind === "rejected";
  const tabRowId = selected?.id ?? rows[0]?.id ?? null;
  const readPeriod = result?.kind === "found" ? periodLabel(result.found.period) : null;

  return (
    <section aria-labelledby="patients-title" className="flex h-full min-h-[560px] flex-col gap-3.5 px-7 pt-5 pb-6">
      <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_clamp(440px,36%,600px)] gap-4">
        <div className="flex min-h-0 min-w-0 flex-col gap-3">
          <header className="flex items-center gap-4">
            <h1 id="patients-title" className="m-0 shrink-0 text-title font-bold whitespace-nowrap">
              찾기
            </h1>
            <div className="relative min-w-0 flex-1">
              <TextField
                label="찾기"
                hideLabel
                type="search"
                value={typed}
                placeholder="환자 이름·차트번호, 처방명, 약재명"
                autoComplete="off"
                inputClassName="pl-11"
                onChange={setTyped}
                onKeyDown={(event) => {
                  if (event.key !== "ArrowDown" || event.nativeEvent.isComposing || rows.length === 0) return;
                  event.preventDefault();
                  focusRow(rows[0]);
                }}
              />
              <svg
                viewBox="0 0 16 16"
                width="18"
                height="18"
                aria-hidden="true"
                className="pointer-events-none absolute bottom-[15px] left-4 text-muted"
              >
                <circle cx="7" cy="7" r="4.75" fill="none" stroke="currentColor" strokeWidth="1.75" />
                <path d="M10.5 10.5 14 14" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
              </svg>
            </div>
          </header>

          <ConflictBand
            onEdit={(patient) => {
              setNotice(null);
              setDialog({ kind: "edit", patient });
            }}
          />

          {notice ? <Notice tone="success" title={notice} /> : null}

          <section
            aria-label="환자"
            className={
              "flex min-h-0 flex-col rounded-card bg-surface " +
              (rxShown ? "max-h-[calc(52px*3+64px)] shrink grow-0" : "flex-1")
            }
          >
            <div className="flex min-h-13 shrink-0 items-center gap-2.5 border-b border-line px-3.5 py-2">
              <h2 className="m-0 text-body font-bold">환자</h2>
              {patients.data && !patients.isError ? (
                <span role="status" className="font-mono text-small text-muted">
                  {patients.data.patients.length}명
                </span>
              ) : null}
              {!typed.trim() ? <span className="text-caption text-muted">최근 처방 순</span> : null}
              <span className="flex-1" />
              <Button
                variant="outline"
                onClick={() => {
                  setNotice(null);
                  setDialog({ kind: "register" });
                }}
              >
                새 환자 등록
              </Button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
              {patients.isError ? (
                <div className="p-1.5">
                  <Notice tone="error" title="환자 목록을 읽지 못했습니다." />
                </div>
              ) : patients.data ? (
                patients.data.patients.length === 0 ? (
                  <p className="m-0 py-3.5 text-center text-body text-muted">
                    {query.trim() ? "찾는 환자가 없습니다" : "등록된 환자가 없습니다."}
                  </p>
                ) : (
                  <table className="w-full border-separate border-spacing-0">
                    <thead className="sr-only">
                      <tr>
                        <th>차트번호</th>
                        <th>이름</th>
                        <th>마지막 처방</th>
                        <th>할 일</th>
                      </tr>
                    </thead>
                    <tbody>
                      {patients.data.patients.map(({ patient, last_date }) => (
                        <tr key={patient.id} className="h-13 hover:bg-surface-soft">
                          <td className="w-px rounded-l-chip pr-2.5 pl-2 font-mono text-small whitespace-nowrap text-muted">
                            {patient.chart_no}
                          </td>
                          <td className="w-px pr-2.5 text-strong whitespace-nowrap">{patient.name}</td>
                          <td className="font-mono text-caption whitespace-nowrap text-muted">
                            {last_date ? (
                              <>
                                마지막 처방 <span>{last_date}</span>
                              </>
                            ) : (
                              "처방 없음"
                            )}
                          </td>
                          <td className="rounded-r-chip pr-2">
                            <div className="flex justify-end gap-1.5">
                              <Button
                                variant="soft"
                                className="h-7.5! px-2.5! text-small!"
                                aria-label={`${patient.chart_no} ${patient.name} 고치기`}
                                onClick={() => {
                                  setNotice(null);
                                  setDialog({ kind: "edit", patient });
                                }}
                              >
                                고치기
                              </Button>
                              <Button
                                variant="soft"
                                className="h-7.5! px-2.5! text-small!"
                                aria-label={`${patient.chart_no} ${patient.name} 처방 목록`}
                                onClick={() => {
                                  setNotice(null);
                                  setDialog({ kind: "prescriptions", patient });
                                }}
                              >
                                처방 목록
                              </Button>
                              <Button
                                variant="soft"
                                className="h-7.5! px-2.5! text-small!"
                                aria-label={`${patient.chart_no} ${patient.name} 처방 쓰기`}
                                onClick={() => void navigate(`/prescription?patient=${patient.id}`)}
                              >
                                처방 쓰기
                              </Button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )
              ) : null}
              {patients.data && !patients.isError && patients.data.more ? (
                <p className="m-0 mx-2 mt-2 mb-1.5 text-small text-muted">
                  앞의 {patients.data.patients.length}명만 보입니다. 이름이나 차트번호를 더 넣어 좁혀 주세요.
                </p>
              ) : null}
            </div>
          </section>

          <section
            aria-label="처방"
            className={"flex min-h-0 flex-col rounded-card bg-surface " + (rxShown ? "flex-1" : "shrink-0")}
          >
            <div className="flex min-h-13 shrink-0 items-center gap-2.5 border-b border-line px-3.5 py-2">
              <h2 className="m-0 shrink-0 text-body font-bold">처방</h2>
              <span role="status" className="shrink-0 font-mono text-small whitespace-nowrap text-muted">
                {rxShown && find.isFetching && (find.isPlaceholderData || !result)
                  ? "찾는 중…"
                  : result?.kind === "found"
                    ? result.found.more
                      ? `${rows.length}건 이상`
                      : `${rows.length}건`
                    : ""}
              </span>
              {readPeriod ? (
                <span className="font-mono">
                  <Badge>{readPeriod}</Badge>
                </span>
              ) : null}
              <span className="flex-1" />
              <PeriodFields
                text={periodText}
                rejected={rejected}
                showClear={periodSet || rejected}
                onText={setPeriodText}
                onConfirm={confirmPeriod}
              />
            </div>

            {!rxShown ? (
              <div className="px-6 py-3.5 text-center text-muted">
                <p className="m-0">처방명이나 약재명을 치면 여기에 처방이 나옵니다</p>
                <p className="m-0 text-small">
                  낱말을 띄어 쓰면 모두 든 처방만 찾습니다. 기간만 넣으면 그 기간의 처방을 모두 보입니다.
                </p>
              </div>
            ) : find.isError ? (
              <div
                role="alert"
                className="m-2.5 flex items-center gap-3 rounded-chip bg-danger-soft px-3 py-2.5 text-danger"
              >
                <span>처방 목록을 읽지 못했습니다.</span>
                <Button variant="soft" className="ml-auto h-7.5! text-small!" onClick={() => void find.refetch()}>
                  다시 시도
                </Button>
              </div>
            ) : result?.kind === "rejected" ? (
              <div className="m-2.5">
                <p role="alert" className="m-0 rounded-chip bg-warn-soft px-3 py-2.5 text-warn">
                  {result.message}
                </p>
                <p className="m-0 mt-2 text-small text-muted">
                  기간을 고치면 다시 찾습니다. 기간을 읽지 못한 동안에는 처방을 보이지 않습니다.
                </p>
              </div>
            ) : !result ? (
              <p className="m-0 p-3.5 text-small text-muted">찾는 중…</p>
            ) : rows.length === 0 ? (
              <div className="flex flex-1 flex-col items-center justify-center gap-1 px-6 py-8 text-center text-muted">
                <p className="m-0">찾는 처방이 없습니다</p>
                <p className="m-0 text-small">
                  {readPeriod
                    ? `처방명·약재명에 이 글자가 든 처방이 ${readPeriod}에 없습니다. 삭제한 처방은 찾지 않습니다.`
                    : "처방명·약재명에 이 글자가 든 처방이 없습니다. 삭제한 처방은 찾지 않습니다."}
                </p>
                {readPeriod ? (
                  <Button
                    variant="soft"
                    className="mt-2.5"
                    onClick={() => confirmPeriod({ start: "", end: "" })}
                  >
                    기간 지우고 다시 찾기
                  </Button>
                ) : null}
              </div>
            ) : (
              <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
                <div role="listbox" aria-label="처방">
                  {rows.map((row) => (
                    <FoundLine
                      key={row.id}
                      row={row}
                      selected={row.id === selectedId}
                      tabbable={row.id === tabRowId}
                      refFor={(el) => {
                        if (el) optionRefs.current.set(row.id, el);
                        else optionRefs.current.delete(row.id);
                      }}
                      onPick={() => setSelectedId(row.id)}
                      onKeyDown={(event) => onListKey(event, row)}
                    />
                  ))}
                </div>
                {result.found.more ? (
                  <p className="m-0 mx-2 mt-2 mb-1.5 text-small text-muted">
                    앞의 {rows.length}건만 보입니다. 검색어를 넣거나 기간을 좁혀 주세요.
                  </p>
                ) : null}
              </div>
            )}
          </section>
        </div>

        {selected ? (
          <FoundSidePanel
            row={selected}
            saveButtonRef={saveButtonRef}
            onOpen={(id) => void navigate(`/prescription?id=${id}`)}
            onEscape={() => focusRow(selected)}
          />
        ) : (
          <aside
            aria-label="고른 처방"
            className="find-side-empty flex min-h-0 flex-col items-center justify-center gap-1 rounded-card bg-surface p-6 text-center text-muted"
          >
            <p className="m-0">처방 줄을 누르면 약재 구성이 여기에 보입니다</p>
            <p className="m-0 text-small">여기서 서식으로 저장하거나 비교에 담거나 그 처방을 엽니다.</p>
          </aside>
        )}
      </div>

      {dialog.kind === "prescriptions" ? (
        <PatientPrescriptionsDialog
          patient={dialog.patient}
          onClose={() => setDialog({ kind: "closed" })}
          onOpen={(id) => void navigate(`/prescription?id=${id}`)}
          onNew={() => void navigate(`/prescription?patient=${dialog.patient.id}`)}
        />
      ) : dialog.kind !== "closed" ? (
        <PatientFormDialog
          key={dialog.kind === "edit" ? dialog.patient.id : "register"}
          editing={dialog.kind === "edit" ? dialog.patient : null}
          onCancel={() => setDialog({ kind: "closed" })}
          onDone={(patient) => void done(patient, dialog.kind === "edit" ? "고쳤습니다" : "등록했습니다")}
        />
      ) : null}
    </section>
  );
}

/** 서버가 읽은 기간의 표기 — 서버 문자열을 그대로 잇는다. 기간이 없으면 null. */
function periodLabel(period: PrescriptionFound["period"]): string | null {
  if (period.start && period.end) return `${period.start} ~ ${period.end}`;
  if (period.start) return `${period.start} ~`;
  if (period.end) return `~ ${period.end}`;
  return null;
}

/** 처방 줄 하나 — 줄 전체가 누르는 것 하나다(사양서 5-3). 줄 안에 다른 단추를 두지 않는다. */
function FoundLine({
  row,
  selected,
  tabbable,
  refFor,
  onPick,
  onKeyDown,
}: {
  row: FoundRow;
  selected: boolean;
  tabbable: boolean;
  refFor: (el: HTMLDivElement | null) => void;
  onPick: () => void;
  onKeyDown: (event: KeyboardEvent<HTMLDivElement>) => void;
}) {
  const label = [
    row.date,
    row.formula_name || "처방명 없음",
    row.formula_source,
    row.chub_count ? `${row.chub_count}첩` : null,
    row.patient.chart_no,
    row.patient.name,
    row.imported_original ? "가져옴" : null,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <div
      ref={refFor}
      role="option"
      aria-selected={selected}
      aria-label={label}
      tabIndex={tabbable ? 0 : -1}
      onClick={onPick}
      onKeyDown={onKeyDown}
      className={
        "flex h-13 cursor-pointer items-center gap-2.5 rounded-chip px-2 focus-visible:outline-offset-[-2px] " +
        (selected ? "bg-surface-soft shadow-[inset_3px_0_0_var(--color-primary)]" : "hover:bg-surface-soft")
      }
    >
      <span className="w-22 shrink-0 truncate font-mono text-small text-muted">{row.date}</span>
      {row.formula_name ? (
        <span className="min-w-0 flex-1 truncate text-strong font-semibold">{row.formula_name}</span>
      ) : (
        <span className="min-w-0 flex-1 truncate text-body text-muted">(처방명 없음)</span>
      )}
      {row.imported_original ? (
        <span title="엑셀에서 가져온 뒤 고치지 않은 처방">
          <Badge>가져옴</Badge>
        </span>
      ) : null}
      <span className="w-21 shrink-0 truncate text-small text-muted">{row.formula_source ?? ""}</span>
      <span className="w-10 shrink-0 text-right font-mono text-small text-muted">
        {row.chub_count ? `${row.chub_count}첩` : ""}
      </span>
      <span className="w-31 shrink-0 truncate">
        <span className="font-mono text-small text-muted">{row.patient.chart_no}</span> {row.patient.name}
      </span>
      <svg
        viewBox="0 0 16 16"
        width="14"
        height="14"
        aria-hidden="true"
        className={"shrink-0 " + (selected ? "text-ink" : "text-faint")}
      >
        <path d="M6 3.5 10.5 8 6 12.5" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" />
      </svg>
    </div>
  );
}

/**
 * 기간 칸 둘 — 고치는 동안에는 요청하지 않고, 칸이 포커스를 잃거나 엔터를 친 때 두 칸 글자를 확정한다(ADR-009 3-5).
 * 화면은 기간 글자를 다듬거나 되쓰지 않는다.
 */
function PeriodFields({
  text,
  rejected,
  showClear,
  onText,
  onConfirm,
}: {
  text: Period;
  rejected: boolean;
  showClear: boolean;
  onText: (next: Period) => void;
  onConfirm: (next: Period) => void;
}) {
  const field =
    "h-9 w-26 rounded-chip border-0 bg-sunken px-2.5 font-mono text-small text-ink placeholder:text-faint " +
    (rejected ? "shadow-[inset_0_0_0_2px_var(--color-danger-dot)]" : "");
  const keys = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onConfirm(text);
    }
  };
  return (
    <div role="group" aria-label="처방일 기간" className="group relative flex shrink-0 items-center gap-2 text-small text-muted">
      <input
        aria-label="기간 시작일"
        aria-describedby="find-period-help"
        placeholder="시작일"
        autoComplete="off"
        value={text.start}
        className={field}
        onChange={(event) => onText({ ...text, start: event.target.value })}
        onBlur={() => onConfirm(text)}
        onKeyDown={keys}
      />
      <span aria-hidden="true">~</span>
      <input
        aria-label="기간 끝일"
        aria-describedby="find-period-help"
        placeholder="끝일"
        autoComplete="off"
        value={text.end}
        className={field}
        onChange={(event) => onText({ ...text, end: event.target.value })}
        onBlur={() => onConfirm(text)}
        onKeyDown={keys}
      />
      {showClear ? (
        <button
          type="button"
          className="h-7.5 cursor-pointer rounded-chip px-1.5 text-small whitespace-nowrap text-muted hover:text-ink"
          onClick={() => onConfirm({ start: "", end: "" })}
        >
          기간 지우기
        </button>
      ) : null}
      <span
        id="find-period-help"
        className="pointer-events-none absolute top-[calc(100%+6px)] right-0 z-10 hidden rounded-chip border border-line-strong bg-sunken px-2 py-1 text-caption whitespace-nowrap text-muted group-focus-within:block"
      >
        엔터를 누르거나 칸을 벗어나면 찾습니다
      </span>
    </div>
  );
}

/**
 * 앞의 0을 정리하다 같은 번호가 된 환자 묶음(ADR-003 1-4). 합치지 않았으므로 사람이 한쪽 차트번호를 고친다.
 * 묶음이 없거나 읽지 못하면 띠를 보이지 않는다. 환자를 고치면 목록과 함께 다시 읽힌다(질의 열쇠 `patients`).
 */
function ConflictBand({ onEdit }: { onEdit: (patient: PatientRef) => void }) {
  const { data } = useQuery({
    queryKey: ["patients", "chart-no-conflicts"],
    queryFn: async () => {
      const { data } = await api.GET("/api/patients/chart-no-conflicts");
      if (!data) throw new Error("conflicts");
      return data;
    },
  });
  if (!data || data.groups.length === 0) return null;
  return (
    <div role="alert" className="flex flex-col gap-2 rounded-field bg-warn-soft px-4 py-3 text-warn">
      <span className="text-body font-bold">
        앞의 0을 정리하다 같은 번호가 된 환자 {data.groups.length}묶음 — 합치지 않았습니다. 한쪽 차트번호를 고쳐 주세요.
      </span>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {data.groups.map((group) => (
          <li key={group.map((p) => p.id).join("-")} className="flex flex-wrap items-center gap-2">
            {group.map((patient) => (
              <Button
                key={patient.id}
                variant="round"
                aria-label={`차트번호 정리 — ${patient.chart_no} ${patient.name} 고치기`}
                onClick={() => onEdit(patient)}
              >
                <span className="font-mono">{patient.chart_no}</span> {patient.name} · 고치기
              </Button>
            ))}
          </li>
        ))}
      </ul>
    </div>
  );
}
