// 환자 찾기·등록 대화상자 — 사양서 3-1(2-11 대화상자 틀). 차트번호가 키다.
//
// - 차트번호로 찾는다. 이름을 함께 쳤는데 등록된 이름과 다르면 확정하지 않고 등록된 이름을 보여 고르게
//   한다 — 이름만으로 환자를 정하지 않는다(ADR-001 §2-1-2).
// - 없는 차트번호면 친 이름으로 새로 등록할지 묻는다. 묻지 않고 만들지 않는다.
// - 차트번호 없이 이름만 치면 이름으로 찾아 후보를 보이고 사람이 고른다. 새 등록은 차트번호가 있어야 한다.
// - 차트번호 칸은 글자 입력칸이다(`type="number"`는 앞의 0을 벗긴다, ADR-002 3-5).
import { useState } from "react";

import { api } from "@/api/client";
import { Button, ConfirmDialog, TextField } from "@/components/ui";

import type { PatientRef } from "./draft";

type Step =
  | { kind: "ask" }
  | { kind: "register" }
  | { kind: "mismatch"; patient: PatientRef }
  | { kind: "choose"; patients: PatientRef[]; more: boolean };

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
      if (chartNo.trim() === "") {
        if (name.trim() === "") {
          setMessage("차트번호나 이름을 넣어 주세요.");
          return;
        }
        const { data } = await api.GET("/api/patients", { params: { query: { q: name } } });
        if (!data) {
          setMessage("환자를 찾지 못했습니다. 잠시 뒤 다시 해 주세요.");
        } else if (data.patients.length === 0) {
          setMessage("이 이름으로 등록된 환자가 없습니다. 새 환자면 차트번호를 넣어 주세요.");
        } else {
          setStep({ kind: "choose", patients: data.patients.map((row) => row.patient), more: data.more });
        }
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
            이름만 넣으면 이름으로 찾습니다. 차트번호와 이름을 모두 넣고 찾았는데 등록된 환자가 없으면, 한 번 더
            확인한 뒤 새 환자로 등록합니다.
          </p>
        ) : null}
        {step.kind === "register" ? (
          <p className="m-0 text-small">
            등록되지 않은 차트번호입니다. 위 이름으로 새로 등록할까요?
          </p>
        ) : null}
        {step.kind === "choose" ? (
          <div className="flex flex-col gap-2">
            <p className="m-0 text-small">이 이름으로 찾은 환자입니다. 고르세요.</p>
            <ul className="m-0 flex max-h-60 list-none flex-col gap-1 overflow-y-auto p-0">
              {step.patients.map((patient) => (
                <li key={patient.id}>
                  <Button variant="outline" className="w-full" onClick={() => pick(patient)}>
                    <span className="tabular">{patient.chart_no}</span> <span>{patient.name}</span>
                  </Button>
                </li>
              ))}
            </ul>
            {step.more ? (
              <p className="m-0 text-small text-muted">더 있습니다. 찾는 환자가 없으면 차트번호로 찾아 주세요.</p>
            ) : null}
          </div>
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
