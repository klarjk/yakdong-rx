// 커스텀 단추 자리 — 상단 띠 오른쪽(사양서 4절, ADR-004 §4-3).
//
// 처방전 화면에서만 그린다. 대상은 처방전 화면이 알린 `useExtTarget()`이고, 번호만 서버로 보낸다.
// 막힌 단추는 `disabled`를 쓰지 않는다 — 포커스를 받고 이유를 읽힐 수 있어야 한다.
import { useId, useRef, useState } from "react";
import { useLocation } from "react-router";

import { useExtTarget, type ExtTarget } from "@/app/session";

import { ExtDialog } from "./ExtDialog";
import { MAX_ACTIONS, useSlots, type ExtAction } from "./slots";

const NEED_PATIENT = "환자를 고른 뒤 쓸 수 있습니다";
const NEED_SAVE = "저장한 뒤 쓸 수 있습니다";

/** 막힌 이유. 환자 없음이 먼저다(사양서 4절). */
function blockedBy(action: ExtAction, target: ExtTarget): string | null {
  if (action.needs === "none") return null;
  if (target.patientId === null && target.pickId === null) return NEED_PATIENT;
  if (action.needs === "prescription" && (target.prescriptionId === null || !target.saved)) return NEED_SAVE;
  return null;
}

export function ExtActions({ divider }: { divider: boolean }) {
  const { pathname } = useLocation();
  const { actions } = useSlots();
  const { target } = useExtTarget();
  const [open, setOpen] = useState<{ action: ExtAction; target: ExtTarget } | null>(null);
  const reasonId = useId();
  const opener = useRef<HTMLButtonElement | null>(null);

  if (pathname !== "/prescription" || actions.length === 0) return null;
  const shown = actions.slice(0, MAX_ACTIONS);
  const reasons = shown.map((action) => blockedBy(action, target));
  const reason = reasons.includes(NEED_PATIENT) ? NEED_PATIENT : reasons.find((r) => r !== null) ?? null;

  return (
    <>
      {reason ? (
        <span id={reasonId} className="min-w-0 truncate text-caption text-on-primary-muted">
          {reason}
        </span>
      ) : null}
      {shown.map((action, index) => {
        const blocked = reasons[index] !== null;
        return (
          <button
            key={`${action.ext_id}/${action.action_id}`}
            type="button"
            aria-disabled={blocked ? true : undefined}
            aria-describedby={blocked && reason ? reasonId : undefined}
            title={blocked ? (reasons[index] ?? undefined) : undefined}
            onClick={(event) => {
              if (blocked) return;
              opener.current = event.currentTarget;
              setOpen({ action, target });
            }}
            className={
              "flex h-10 shrink-0 items-center rounded-pill border-[1.5px] border-white/55 bg-transparent px-4 " +
              "text-small font-bold text-white " +
              (blocked ? "cursor-default opacity-50" : "cursor-pointer active:bg-primary-ink")
            }
          >
            <span className="max-w-[6em] truncate">{action.label}</span>
          </button>
        );
      })}
      {divider ? <span aria-hidden="true" className="h-7 w-px shrink-0 bg-white/30" /> : null}
      {open ? (
        <ExtDialog
          action={open.action}
          target={open.target}
          onClose={() => {
            setOpen(null);
            opener.current?.focus();
          }}
        />
      ) : null}
    </>
  );
}
