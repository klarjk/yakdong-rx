// 환자 찾기·등록 대화상자 — 사양서 3-1(2-11 대화상자 틀). 차트번호가 키다.
//
// - 차트번호로 찾는다. 이름을 함께 쳤는데 등록된 이름과 다르면 확정하지 않고 등록된 이름을 보여 고르게
//   한다 — 이름만으로 환자를 정하지 않는다(ADR-001 §2-1-2).
// - 없는 차트번호면 친 이름으로 새로 등록할지 묻는다. 묻지 않고 만들지 않는다.
// - 차트번호 칸은 글자 입력칸이다(`type="number"`는 앞의 0을 벗긴다, ADR-002 3-5).
import { useState } from "react";

import { api } from "@/api/client";
import { ConfirmDialog, TextField } from "@/components/ui";

import type { PatientRef } from "./draft";

type Step =
  | { kind: "ask" }
  | { kind: "register" }
  | { kind: "mismatch"; patient: PatientRef };

export function PatientDialog({
  open,
  onCancel,
  onPick,
}: {
  open: boolean;
  onCancel: () => void;
  onPick: (patient: PatientRef) => void;
}) {
  const [chartNo, setChartNo] = useState("");
  const [name, setName] = useState("");
  const [step, setStep] = useState<Step>({ kind: "ask" });
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const reset = () => {
    setChartNo("");
    setName("");
    setStep({ kind: "ask" });
    setMessage(null);
  };
  const close = () => {
    reset();
    onCancel();
  };
  const pick = (patient: PatientRef) => {
    reset();
    onPick(patient);
  };

  const confirm = async () => {
    setBusy(true);
    setMessage(null);
    try {
      if (step.kind === "mismatch") {
        pick(step.patient);
        return;
      }
      if (step.kind === "register") {
        const { data, error } = await api.POST("/api/patients", {
          body: { chart_no: chartNo, name },
        });
        if (data) pick(data);
        else setMessage(error && "message" in error ? error.message : "등록하지 못했습니다.");
        return;
      }
      const { data } = await api.GET("/api/patients/lookup", {
        params: { query: { chart_no: chartNo, name } },
      });
      if (!data) {
        setMessage("환자를 찾지 못했습니다. 잠시 뒤 다시 해 주세요.");
      } else if (data.status === "found" && data.patient) {
        pick(data.patient);
      } else if (data.status === "name_mismatch" && data.patient) {
        setStep({ kind: "mismatch", patient: data.patient });
      } else {
        setStep({ kind: "register" });
      }
    } catch {
      setMessage("서버에 닿지 못했습니다. 잠시 뒤 다시 해 주세요.");
    } finally {
      setBusy(false);
    }
  };

  const confirmLabel =
    step.kind === "register" ? "새로 등록" : step.kind === "mismatch" ? "이 환자로" : "찾기";
  return (
    <ConfirmDialog
      open={open}
      title="환자 찾기"
      cancelLabel="닫기"
      confirmLabel={confirmLabel}
      onCancel={close}
      onConfirm={() => void confirm()}
      busy={busy}
    >
      <div className="flex flex-col gap-3">
        <div className="flex gap-3">
          <TextField
            label="차트번호"
            value={chartNo}
            inputMode="numeric"
            className="w-40"
            onChange={(value) => {
              setChartNo(value);
              setStep({ kind: "ask" });
            }}
          />
          <TextField
            label="이름"
            value={name}
            className="flex-1"
            onChange={(value) => {
              setName(value);
              setStep({ kind: "ask" });
            }}
          />
        </div>
        {step.kind === "ask" ? (
          <p className="m-0 text-small text-muted">
            차트번호와 이름을 모두 넣고 찾았는데 등록된 환자가 없으면, 한 번 더 확인한 뒤 새 환자로 등록합니다.
          </p>
        ) : null}
        {step.kind === "register" ? (
          <p className="m-0 text-small">
            등록되지 않은 차트번호입니다. 위 이름으로 새로 등록할까요?
          </p>
        ) : null}
        {step.kind === "mismatch" ? (
          <p className="m-0 text-small">
            이 차트번호에 등록된 이름은 <b>{step.patient.name}</b>입니다. 이 환자로 할까요?
          </p>
        ) : null}
        {message ? <p className="m-0 text-small font-bold text-danger">{message}</p> : null}
      </div>
    </ConfirmDialog>
  );
}
