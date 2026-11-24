// 환자 화면(`#/patients`) — 진입 파일. 001-N8이 채운다. 파일 이름·기본 내보내기를 바꾸지 않는다.
//
// 사양서 3-3. 이름 또는 차트번호로 찾고, 고른 환자의 새 처방을 연다(`#/prescription?patient=<번호>`).
// 처방 목록 대화상자에서 저장한 처방을 다시 연다(`#/prescription?id=<번호>`).
// - **동명이인을 자동으로 고르지 않는다** — 같은 이름이 여럿이면 모두 보이고 사람이 고른다.
// - 찾는 글자는 친 그대로 서버에 보낸다. 정규화는 서버가 저장과 같은 함수로 한다(ADR-002 3-5).
// - 마지막 처방일 표기는 서버가 만든 문자열 그대로다.
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router";

import { api } from "@/api/client";
import { Button, Card, Notice, TextField } from "@/components/ui";

import { PatientFormDialog } from "./PatientFormDialog";
import { PatientPrescriptionsDialog } from "./PatientPrescriptionsDialog";
import type { PatientRef } from "./types";

/** 치는 동안 요청을 줄이는 기다림. 처방전 미리보기와 같은 값이다. */
const SEARCH_DELAY_MS = 300;

type Dialog =
  | { kind: "closed" }
  | { kind: "register" }
  | { kind: "edit"; patient: PatientRef }
  | { kind: "prescriptions"; patient: PatientRef };

export default function PatientsPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [typed, setTyped] = useState("");
  const [query, setQuery] = useState("");
  const [dialog, setDialog] = useState<Dialog>({ kind: "closed" });
  const [notice, setNotice] = useState<string | null>(null);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(typed), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [typed]);

  const { data, isError } = useQuery({
    queryKey: ["patients", "search", query],
    queryFn: async () => {
      const { data } = await api.GET("/api/patients", { params: { query: { q: query } } });
      if (!data) throw new Error("patients");
      return data;
    },
    placeholderData: keepPreviousData,
  });

  const done = async (patient: PatientRef, verb: string) => {
    setDialog({ kind: "closed" });
    setNotice(`${verb} — ${patient.chart_no} ${patient.name}`);
    setTyped(patient.chart_no);
    setQuery(patient.chart_no);
    await queryClient.invalidateQueries({ queryKey: ["patients"] });
  };

  return (
    <section aria-labelledby="patients-title" className="flex flex-col gap-4 px-7 py-6">
      <header className="flex items-center justify-between gap-4">
        <h1 id="patients-title" className="m-0 text-title font-bold">
          환자
        </h1>
        <Button
          variant="primary"
          onClick={() => {
            setNotice(null);
            setDialog({ kind: "register" });
          }}
        >
          새 환자 등록
        </Button>
      </header>

      <div className="relative w-[480px]">
        <TextField
          label="환자 찾기"
          hideLabel
          type="search"
          value={typed}
          placeholder="이름 또는 차트번호"
          autoComplete="off"
          inputClassName="pl-11"
          onChange={setTyped}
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

      <ConflictBand
        onEdit={(patient) => {
          setNotice(null);
          setDialog({ kind: "edit", patient });
        }}
      />

      {notice ? <Notice tone="success" title={notice} /> : null}
      {isError ? <Notice tone="error" title="환자 목록을 읽지 못했습니다." /> : null}

      {data && !isError ? (
        <Card>
          {data.patients.length === 0 ? (
            <p className="m-0 py-10 text-center text-body text-muted">
              {query.trim() ? "찾는 환자가 없습니다." : "등록된 환자가 없습니다."}
            </p>
          ) : (
            <table className="w-full border-separate border-spacing-0 text-strong">
              <thead>
                <tr className="text-left text-caption text-muted">
                  <th className="py-2 pl-3.5 font-normal">차트번호</th>
                  <th className="py-2 font-normal">이름</th>
                  <th className="py-2 font-normal">마지막 처방일</th>
                  <th className="py-2">
                    <span className="sr-only">할 일</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.patients.map(({ patient, last_date }) => (
                  <tr key={patient.id} className="h-13 hover:bg-surface-soft">
                    <td className="rounded-l-chip pl-3.5 font-mono text-muted">{patient.chart_no}</td>
                    <td>{patient.name}</td>
                    <td className="font-mono text-muted">{last_date ?? "—"}</td>
                    <td className="rounded-r-chip pr-2">
                      <div className="flex justify-end gap-2">
                        <Button
                          variant="soft"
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
          )}
          {data.more ? (
            <p className="m-0 mt-3 text-small text-muted">
              앞의 {data.patients.length}명만 보입니다. 이름이나 차트번호를 더 넣어 좁혀 주세요.
            </p>
          ) : null}
        </Card>
      ) : null}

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
