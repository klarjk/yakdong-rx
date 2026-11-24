// 확인 대화상자 틀 — 사양서 2-11(경고 확인). 환자 찾기·등록 대화상자도 이 틀을 쓴다(사양서 3-1·3-3).
// 모양은 console-look 사양서 5절 — 카드 면, 모서리 10, 대화상자 그림자, 뒤는 검은 반투명.
// 빨강을 쓰지 않는다 — 정상 처방의 경고가 오류처럼 보이면 안 된다. Esc는 「돌아가 고치기」와 같다.
import { Dialog } from "@base-ui/react/dialog";
import { useRef, type ReactNode } from "react";

import { Button } from "./Button";

type Props = {
  open: boolean;
  title: string;
  children: ReactNode;
  /** 왼쪽(처음 포커스) 단추 글자 — 닫기와 같다. */
  cancelLabel: string;
  confirmLabel: string;
  onCancel: () => void;
  onConfirm: () => void;
  /** 확인 요청이 도는 중 — 단추를 막는다. */
  busy?: boolean;
};

export function ConfirmDialog({
  open,
  title,
  children,
  cancelLabel,
  confirmLabel,
  onCancel,
  onConfirm,
  busy = false,
}: Props) {
  const cancelRef = useRef<HTMLButtonElement>(null);
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        // 요청이 도는 중에는 Esc·바깥 누름으로 닫지 않는다 — 단추를 막은 것과 같다.
        if (!next && !busy) onCancel();
      }}
    >
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 bg-scrim" />
        <Dialog.Viewport className="fixed inset-0 flex items-center justify-center">
          <Dialog.Popup
            initialFocus={cancelRef}
            className="w-[480px] rounded-card bg-surface p-6 shadow-dialog outline-none"
          >
            <Dialog.Title className="m-0 mb-3 text-strong font-bold">{title}</Dialog.Title>
            <div className="text-body">{children}</div>
            <div className="mt-6 flex justify-end gap-3">
              <Button ref={cancelRef} variant="outline" dialog onClick={onCancel} disabled={busy}>
                {cancelLabel}
              </Button>
              <Button variant="primary" dialog onClick={onConfirm} disabled={busy}>
                {confirmLabel}
              </Button>
            </div>
          </Dialog.Popup>
        </Dialog.Viewport>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
