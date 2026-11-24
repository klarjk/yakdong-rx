// 환자 카드 — 오른쪽 열 맨 위(console-look 사양서 3-4, P31).
//
// 확정: 「지금 작성 중」 · 이름 · 차트번호 · 처방일 · 이력 건수와 최근 날짜 · [환자 바꾸기].
// 미지정: 찾기 칸 하나와 [찾기] — 한 명이면 바로 확정하고, 여럿·없음은 환자 찾기 대화상자가 받는다(부르는 쪽).
// 미지정 카드에는 환자가 필요한 확장 단추를 두지 않는다 — 누를 수 없고 환자를 정하면 자리가 옮겨 가므로(2026-11-24 원장님, ADR-004 16-2).
// 이력 건수·최근 날짜는 서버가 준 값 그대로다(ADR-004 결정 17-5). 확장 단추 자리는 [환자 바꾸기] 옆이다(005-N9).
import { useState, type ReactNode } from "react";

import { Button, TextField } from "@/components/ui";

import type { PatientRef, PendingPatient } from "./draft";
import type { HistoryList } from "./HistoryPanel";

export function PatientCard({
  patient,
  pending,
  recorded,
  presDate,
  history,
  disabled,
  finding,
  findError,
  onFind,
  onChange,
  patientActions,
  endActions,
}: {
  patient: PatientRef | null;
  pending: PendingPatient | null;
  /** 저장된 처방의 종이에 찍힌 차트번호·이름이 지금 등록부와 다를 때만. */
  recorded: string | null;
  presDate: string;
  history: HistoryList | undefined;
  disabled: boolean;
  finding: boolean;
  findError: string | null;
  onFind: (term: string) => void;
  onChange: () => void;
  /** 환자가 필요한 확장 단추 — [환자 바꾸기] 옆(ADR-004 결정 16-2). 미지정 카드에서는 그리지 않는다. */
  patientActions?: ReactNode;
  /** 환자가 필요 없는 확장 단추 — 단추 줄 끝. 환자 미지정 카드에서는 [찾기] 줄 끝. */
  endActions?: ReactNode;
}) {
  const [term, setTerm] = useState("");
  if (patient === null && pending === null) {
    return (
      <section aria-label="환자" className="flex flex-none flex-col gap-3 rounded-field bg-surface px-6 py-5">
        <span className="text-title font-semibold text-faint">환자 미지정</span>
        <form
          className="flex items-end gap-2.5"
          onSubmit={(event) => {
            event.preventDefault();
            onFind(term);
          }}
        >
          <TextField
            label="환자 찾기"
            hideLabel
            placeholder="차트번호 또는 이름"
            autoComplete="off"
            value={term}
            onChange={setTerm}
            className="max-w-85 min-w-0 flex-1"
          />
          <Button type="submit" variant="primary" dialog className="h-12!" disabled={disabled || finding}>
            찾기
          </Button>
          {endActions}
        </form>
        {findError ? (
          <p role="alert" className="m-0 text-small font-bold text-danger">
            {findError}
          </p>
        ) : null}
      </section>
    );
  }
  return (
    <section
      aria-label="환자"
      className="flex flex-none flex-wrap items-center gap-x-6 gap-y-3 rounded-field bg-surface px-6 py-5"
    >
      <div className="flex min-w-0 flex-none flex-col gap-1.5">
        <span className="text-caption tracking-[.06em] whitespace-nowrap text-muted">
          {pending ? "지금 작성 중 · 등록 전" : "지금 작성 중"}
        </span>
        <div className="flex items-baseline gap-3.5">
          <span className={`text-page leading-[1.1] font-semibold whitespace-nowrap ${pending ? "text-warn" : "text-ink"}`}>
            {pending ? pending.name : patient!.name}
          </span>
          <span className="font-mono text-strong text-primary">{pending ? pending.chartNo : patient!.chart_no}</span>
        </div>
        {recorded ? <span className="text-small text-muted">처방 당시 {recorded}</span> : null}
      </div>
      <span className="flex-1" />
      <div className="flex flex-col items-end gap-1 font-mono text-body whitespace-nowrap text-muted">
        <span>처방일 {presDate}</span>
        {history ? (
          <span>
            이력 {history.total}건{history.latest_date ? ` · 최근 ${history.latest_date}` : null}
          </span>
        ) : null}
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Button variant="soft" disabled={disabled} onClick={onChange}>
          환자 바꾸기
        </Button>
        {patientActions}
        {endActions}
      </div>
    </section>
  );
}
