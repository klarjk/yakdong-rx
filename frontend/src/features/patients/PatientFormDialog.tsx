// 환자 등록·고치기 대화상자 — 사양서 3-3의 5(2-11 대화상자 틀). 차트번호·이름 두 칸.
//
// - 칸 값은 사람이 친 그대로 보낸다. 다듬기·검사는 서버가 한다(ADR-002 3-5) — 거절 사유는 서버가 정한
//   칸 아래에 문장으로 단다(사양서 2-1).
// - 차트번호 칸은 글자 입력칸이다(`type="number"`는 앞의 0을 벗긴다, ADR-001 §2-2).
// - 서버 응답 전에는 닫지 않는다(ADR-002 3-7).
import { useState } from "react";

import { api } from "@/api/client";
import { ConfirmDialog, TextField } from "@/components/ui";

import type { PatientRef } from "./types";

type FieldError = { field: "chart_no" | "name" | null; message: string };

export function PatientFormDialog({
  editing,
  onCancel,
  onDone,
}: {
  /** 고칠 환자. null이면 새 환자 등록이다. */
  editing: PatientRef | null;
  onCancel: () => void;
  onDone: (patient: PatientRef) => void;
}) {
  const [chartNo, setChartNo] = useState(editing?.chart_no ?? "");
  const [name, setName] = useState(editing?.name ?? "");
  const [error, setError] = useState<FieldError | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { chart_no: chartNo, name };
      const { data, error: failure } =
        editing === null
          ? await api.POST("/api/patients", { body })
          : await api.PUT("/api/patients/{patient_id}", {
              params: { path: { patient_id: editing.id } },
              body,
            });
      if (data) {
        onDone(data);
      } else if (failure && "message" in failure) {
        setError({ field: failure.field ?? null, message: failure.message });
      } else {
        setError({ field: null, message: editing ? "고치지 못했습니다." : "등록하지 못했습니다." });
      }
    } catch {
      setError({ field: null, message: "서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <ConfirmDialog
      open
      title={editing ? "환자 고치기" : "새 환자 등록"}
      cancelLabel="취소"
      confirmLabel={editing ? "고치기" : "등록"}
      onCancel={() => {
        // 요청 중의 Esc·바깥 누름은 무시한다 — 닫힌 뒤 저장되면 "취소했는데 저장됨"이 된다.
        if (!busy) onCancel();
      }}
      onConfirm={() => void submit()}
      busy={busy}
    >
      <div className="flex flex-col gap-3">
        <div className="flex items-start gap-3">
          <TextField
            label="차트번호"
            value={chartNo}
            inputMode="numeric"
            autoComplete="off"
            className="flex-1"
            error={error?.field === "chart_no" ? error.message : null}
            onChange={setChartNo}
          />
          <TextField
            label="이름"
            value={name}
            autoComplete="off"
            className="flex-1"
            error={error?.field === "name" ? error.message : null}
            onChange={setName}
          />
        </div>
        {editing ? (
          <p className="m-0 text-small text-muted">
            이미 저장한 처방에는 그때의 차트번호·이름이 그대로 남습니다.
          </p>
        ) : null}
        {error && error.field === null ? (
          <p role="alert" className="m-0 text-small font-bold text-danger">
            {error.message}
          </p>
        ) : null}
      </div>
    </ConfirmDialog>
  );
}
