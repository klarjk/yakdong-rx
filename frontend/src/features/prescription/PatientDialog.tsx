// 환자 찾기·등록 대화상자 — 사양서 3-1(2-11 대화상자 틀). 차트번호가 키다.
//
// - 차트번호로 찾는다. 이름을 함께 쳤는데 등록된 이름과 다르면 확정하지 않고 등록된 이름을 보여 고르게
//   한다 — 이름만으로 환자를 정하지 않는다(ADR-001 §2-1-2).
// - 없는 차트번호면 친 이름으로 새로 등록할지 묻는다. 묻지 않고 만들지 않는다.
// - 차트번호 없이 이름만 치면 이름으로 찾아 후보를 보이고 사람이 고른다. 새 등록은 차트번호가 있어야 한다.
// - 차트번호 칸은 글자 입력칸이다(`type="number"`는 앞의 0을 벗긴다, ADR-002 3-5).
//
// 확장 목록에서 고른 줄이 `ambiguous`·`mismatch`면(ADR-004 §5-2) `preset`으로 그 번호를 채워 열고 가족 번호
// 안내를 첫머리에 둔다. 이 앱은 한 번호에 한 사람만 둔다.
//
// 환자 카드의 찾기 칸에서 여럿이 걸리면 `choose`로 후보 단계부터, 아무도 없으면 `none`으로 안내와 함께 연다
// (console-look 사양서 3-4).
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { Button, ConfirmDialog, TextField } from "@/components/ui";

import type { PatientRef } from "./draft";

type Step =
  | { kind: "ask" }
  | { kind: "register" }
  | { kind: "mismatch"; patient: PatientRef }
  | { kind: "choose"; patients: PatientRef[]; more: boolean };

/**
 * 미리 채워 여는 길. 확장 목록에서 온 `ambiguous`는 번호를 채워 찾기부터, `mismatch`는 불일치 단계로 연다.
 * 환자 카드 찾기에서 온 `choose`는 후보 단계로, `none`은 못 찾았다는 안내와 함께 연다. `none`의 `term`은 카드에 친
 * 검색어다 — 숫자만이면 차트번호 칸에, 아니면 이름 칸에 채워 다시 치지 않게 한다(고쳐 넣지 않고 그대로 옮긴다).
 */
export type PatientPreset =
  | { kind: "ambiguous"; chartNo: string; registered: PatientRef | null }
  | { kind: "mismatch"; waitingName: string; registered: PatientRef }
  | { kind: "choose"; patients: PatientRef[]; more: boolean }
  | { kind: "none"; term: string };

export const NOT_FOUND = "찾지 못했습니다. 새 환자면 차트번호와 이름을 넣어 주세요.";

function FamilyNotice({ preset }: { preset: PatientPreset }) {
  if (preset.kind === "choose" || preset.kind === "none" || preset.registered === null) return null;
  const name = preset.registered.name;
  return (
    <div className="rounded-field bg-warn-soft px-4 py-3 text-small text-warn">
      {preset.kind === "mismatch" ? (
        <p className="m-0 mb-1 font-bold">
          대기실 이름 {preset.waitingName} · 등록된 이름 {name}
        </p>
      ) : null}
      <p className="m-0">
        이 번호는 {name}으로 등록돼 있습니다. 이 앱은 한 번호에 한 사람만 둡니다 — 열면 처방전에 {name}이
        찍힙니다.
      </p>
    </div>
  );
}

export function PatientDialog({
  open,
  onCancel,
  onPick,
  preset = null,
}: {
  open: boolean;
  onCancel: () => void;
  onPick: (patient: PatientRef) => void;
  preset?: PatientPreset | null;
}) {
  const [chartNo, setChartNo] = useState("");
  const [name, setName] = useState("");
  const [step, setStep] = useState<Step>({ kind: "ask" });
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open || preset === null) return;
    setMessage(null);
    setName("");
    if (preset.kind === "ambiguous") {
      setChartNo(preset.chartNo);
      setStep({ kind: "ask" });
    } else if (preset.kind === "choose") {
      setChartNo("");
      setStep({ kind: "choose", patients: preset.patients, more: preset.more });
    } else if (preset.kind === "none") {
      const chartLike = /^\d+$/.test(preset.term);
      setChartNo(chartLike ? preset.term : "");
      setName(chartLike ? "" : preset.term);
      setStep({ kind: "ask" });
      setMessage(NOT_FOUND);
    } else {
      setChartNo(preset.registered.chart_no);
      setStep({ kind: "mismatch", patient: preset.registered });
    }
  }, [open, preset]);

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
          setMessage("없는 이름입니다. 새 환자면 차트번호를 넣어 주세요.");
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

  const fromList = preset?.kind === "mismatch" && step.kind === "mismatch";
  const confirmLabel =
    step.kind === "register"
      ? "새로 등록"
      : fromList
        ? "그 환자로 열기"
        : step.kind === "mismatch"
          ? "이 환자로"
          : "찾기";
  return (
    <ConfirmDialog
      open={open}
      title="환자 찾기"
      cancelLabel={fromList ? "돌아가기" : "닫기"}
      confirmLabel={confirmLabel}
      onCancel={close}
      onConfirm={() => void confirm()}
      busy={busy}
    >
      <div className="flex flex-col gap-3">
        {preset ? <FamilyNotice preset={preset} /> : null}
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
            차트번호나 이름으로 찾습니다.
          </p>
        ) : null}
        {step.kind === "register" ? (
          <p className="m-0 text-small">
            없는 차트번호입니다. 새로 등록할까요?
          </p>
        ) : null}
        {step.kind === "choose" ? (
          <div className="flex flex-col gap-2">
            <p className="m-0 text-small">환자를 고르세요.</p>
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
              <p className="m-0 text-small text-muted">더 있습니다. 차트번호로 찾아 주세요.</p>
            ) : null}
          </div>
        ) : null}
        {step.kind === "mismatch" ? (
          <p className="m-0 text-small">
            등록된 이름은 <b>{step.patient.name}</b>입니다. 이 환자로 할까요?
          </p>
        ) : null}
        {message ? <p className="m-0 text-small font-bold text-danger">{message}</p> : null}
      </div>
    </ConfirmDialog>
  );
}
