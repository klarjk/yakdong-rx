// 미리보기 숫자 — 사양서 2-8. 입력칸이 아니라 글자다. 앞에 `≈ `를 붙인다.
// 값은 서버가 `format_display`로 만든 문자열이다 — 이 부품은 숫자를 계산·반올림·서식하지 않는다.
import { useEffect, useState } from "react";

/** 갱신 대기 표시를 미루는 시간 — 이보다 빨리 반영되면 색을 바꾸지 않는다(깜빡임 방지). */
export const PENDING_DELAY_MS = 150;

type Props = {
  /** 서버가 준 표시 문자열. 계산할 수 없거나 입력이 비었으면 null → `—`. */
  value: string | null;
  unit?: string;
  /** 요청이 나가 있고 아직 반영되지 않았다(ADR-002 3-2 revision 대조). */
  pending?: boolean;
  /** 약재총량처럼 크게 보일 때. */
  emphasis?: "normal" | "title" | "total";
  className?: string;
};

export function PreviewNumber({ value, unit, pending = false, emphasis = "normal", className = "" }: Props) {
  const [showPending, setShowPending] = useState(false);
  useEffect(() => {
    if (!pending) {
      setShowPending(false);
      return;
    }
    const timer = window.setTimeout(() => setShowPending(true), PENDING_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [pending]);

  const size =
    emphasis === "total"
      ? "text-total font-extrabold"
      : emphasis === "title"
        ? "text-title font-extrabold"
        : "text-data";
  if (value === null) {
    return <span className={`tabular text-faint ${size} ${className}`}>—</span>;
  }
  const color = showPending ? "text-faint" : emphasis === "total" ? "text-ink" : "text-muted";
  return (
    <span
      className={`tabular ${size} ${color} ${className}`}
      data-pending={showPending || undefined}
      aria-busy={showPending || undefined}
    >
      ≈ {value}
      {unit ? ` ${unit}` : null}
    </span>
  );
}
