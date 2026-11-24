// 확장 단추 자리 — 본체가 단추의 needs로 자리를 정한다(console-look 사양서 3-5, ADR-004 결정 16-2).
//
// patient는 환자 카드의 [환자 바꾸기] 옆, prescription은 [발행] 옆, none은 환자 카드 줄 끝. 확장이 자리를 고르지 않는다.
// 대상은 처방전 화면이 알린 useExtTarget()이고, 번호만 서버로 보낸다.
// 막힌 단추는 disabled를 쓰지 않는다 — 포커스를 받고 이유를 읽힐 수 있어야 한다. 누르려 하면 onBlocked로 이유를 알린다.
import { useId, useRef, useState } from "react";

import { useExtTarget, type ExtTarget } from "@/app/session";
import { Button } from "@/components/ui";

import { ExtDialog } from "./ExtDialog";
import { MAX_ACTIONS, useSlots, type ExtAction } from "./slots";

const NEED_PATIENT = "환자를 고른 뒤 쓸 수 있습니다";
const NEED_SAVE = "저장한 뒤 쓸 수 있습니다";

/** 막힌 이유. 환자 없음이 먼저다(사양서 3-5). */
function blockedBy(action: ExtAction, target: ExtTarget): string | null {
  if (action.needs === "none") return null;
  if (target.patientId === null && target.pickId === null) return NEED_PATIENT;
  if (action.needs === "prescription" && (target.prescriptionId === null || !target.saved)) return NEED_SAVE;
  return null;
}

export function ExtActions({
  needs,
  big = false,
  onBlocked,
}: {
  /** 이 자리에 붙는 단추의 needs. */
  needs: ExtAction["needs"];
  /** [발행] 옆 — 큰 단추 모양. */
  big?: boolean;
  /** 막힌 단추를 누르려 할 때 — 결과 자리 한 줄로 알린다. */
  onBlocked: (reason: string) => void;
}) {
  const { actions } = useSlots();
  const { target } = useExtTarget();
  const [open, setOpen] = useState<{ action: ExtAction; target: ExtTarget } | null>(null);
  const reasonId = useId();
  const opener = useRef<HTMLButtonElement | null>(null);

  // 앱 전체 상한(1-6)을 먼저 자르고 자리로 나눈다 — 자리마다 3개가 되지 않게.
  const shown = actions.slice(0, MAX_ACTIONS).filter((action) => action.needs === needs);
  if (shown.length === 0) return null;

  return (
    <>
      {shown.map((action, index) => {
        const reason = blockedBy(action, target);
        const id = reasonId + "-" + index;
        return (
          <span key={action.ext_id + "/" + action.action_id} className="contents">
            <Button
              variant={big ? "ink" : "soft"}
              className={(big ? "min-w-0! px-5 " : "") + (reason ? "opacity-45" : "")}
              aria-disabled={reason ? true : undefined}
              aria-describedby={reason ? id : undefined}
              title={reason ?? undefined}
              onClick={(event) => {
                if (reason) {
                  onBlocked(reason);
                  return;
                }
                opener.current = event.currentTarget;
                setOpen({ action, target });
              }}
            >
              <span className="max-w-[6em] truncate">{action.label}</span>
            </Button>
            {reason ? (
              <span id={id} className="sr-only">
                {reason}
              </span>
            ) : null}
          </span>
        );
      })}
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
