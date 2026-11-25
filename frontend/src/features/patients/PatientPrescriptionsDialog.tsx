// 환자별 처방 목록 대화상자 — 지우지 않은 처방을 처방일이 늦은 것부터 보이고, 고른 처방을 처방전 화면에서
// 연다(`#/prescription?id=<번호>`). 확인 단추는 이 환자의 새 처방 쓰기다(2-11 대화상자 틀).
//
// - 처방일 표기는 서버가 만든 문자열 그대로다.
// - 지운 처방은 서버가 빼고 준다 — 되살리기는 지운 처방 화면 몫이다.
import { useQuery } from "@tanstack/react-query";

import { api } from "@/api/client";
import { Button, ConfirmDialog, Notice } from "@/components/ui";
import { CompareToggle } from "@/features/compare/CompareToggle";

import type { PatientRef } from "./types";

export function PatientPrescriptionsDialog({
  patient,
  onClose,
  onOpen,
  onNew,
}: {
  patient: PatientRef;
  onClose: () => void;
  /** 고른 처방 번호로 처방전 화면을 연다. */
  onOpen: (prescriptionId: number) => void;
  /** 이 환자의 새 처방을 연다. */
  onNew: () => void;
}) {
  const { data, isError, isPending } = useQuery({
    queryKey: ["prescription", "patient", patient.id],
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/patient/{patient_id}", {
        params: { path: { patient_id: patient.id } },
      });
      if (!data) throw new Error("patient prescriptions");
      return data;
    },
  });

  return (
    <ConfirmDialog
      open
      title={`${patient.chart_no} ${patient.name} 처방 목록`}
      cancelLabel="닫기"
      confirmLabel="새 처방 쓰기"
      onCancel={onClose}
      onConfirm={onNew}
    >
      {isError ? <Notice tone="error" title="처방 목록을 읽지 못했습니다." /> : null}
      {isPending ? <p className="m-0 py-6 text-center text-muted">처방 목록을 읽는 중입니다.</p> : null}
      {data ? (
        data.entries.length === 0 ? (
          <p className="m-0 py-6 text-center text-muted">저장한 처방이 없습니다.</p>
        ) : (
          <div className="max-h-[360px] overflow-y-auto">
            <table className="w-full border-separate border-spacing-0 text-strong">
              <thead>
                <tr className="text-left text-caption text-muted">
                  <th className="py-2 pl-3.5 font-normal">처방일</th>
                  <th className="py-2 font-normal">처방명</th>
                  <th className="py-2">
                    <span className="sr-only">열기</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data.entries.map((entry) => (
                  <tr key={entry.id} className="h-13 hover:bg-surface-soft">
                    <td className="rounded-l-chip pl-3.5 font-mono text-muted">{entry.date}</td>
                    <td>{entry.formula_name || <span className="text-muted">—</span>}</td>
                    <td className="rounded-r-chip pr-2 text-right whitespace-nowrap">
                      <CompareToggle
                        pick={{ kind: "prescription", id: entry.id }}
                        name={[entry.date, entry.formula_name].filter(Boolean).join(" ")}
                      />
                      <Button
                        variant="soft"
                        aria-label={`${[entry.date, entry.formula_name].filter(Boolean).join(" ")} 처방 열기`}
                        onClick={() => onOpen(entry.id)}
                      >
                        열기
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {data.total > data.entries.length ? (
              <p className="m-0 mt-3 text-small text-muted">
                최근 {data.entries.length}건만 보입니다(모두 {data.total}건).
              </p>
            ) : null}
          </div>
        )
      ) : null}
    </ConfirmDialog>
  );
}
