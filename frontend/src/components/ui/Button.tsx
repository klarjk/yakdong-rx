// 단추 — 사양서 2-2. 모든 누르는 것은 진짜 <button>이다.
import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";

export type ButtonVariant =
  | "primary" // 큰 주 단추 — 저장
  | "ink" // 큰 먹 단추 — 발행
  | "outline" // 테두리 단추 — 서식 불러오기
  | "soft" // 약한 단추 — 약재 추가, 자동으로 되돌리기
  | "round" // 둥근 흰 단추 — 환자 바꾸기
  | "icon"; // 아이콘 단추 — 약재 줄 지우기 (aria-label 필수)

const base =
  "inline-flex items-center justify-center gap-2 select-none cursor-pointer " +
  "disabled:opacity-45 disabled:cursor-default";

const variants: Record<ButtonVariant, string> = {
  primary:
    "h-14 px-6 rounded-cta bg-primary text-white text-data font-extrabold enabled:active:bg-primary-ink",
  ink: "h-14 px-6 rounded-cta bg-ink text-white text-data font-extrabold enabled:active:bg-primary-ink",
  outline:
    "h-11.5 px-5 rounded-field bg-surface text-primary border-2 border-primary text-strong font-bold enabled:active:bg-surface-soft",
  soft: "h-9 px-4 rounded-pill bg-surface-soft text-primary text-small font-bold enabled:active:bg-line-strong",
  round:
    "h-10 px-4 rounded-pill bg-surface text-ink border border-field-border text-small enabled:active:bg-surface-soft",
  icon: "size-10 rounded-pill text-faint enabled:active:bg-surface-soft",
};

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  children: ReactNode;
  ref?: Ref<HTMLButtonElement>;
};

export function Button({ variant = "soft", className = "", type = "button", ...rest }: Props) {
  return <button type={type} className={`${base} ${variants[variant]} ${className}`} {...rest} />;
}

/** 순환 단추 — 결제수단. 누를 때마다 다음 값으로 간다. 값의 순서는 호출자가 쥔다. */
export function CycleButton({
  label,
  value,
  placeholder,
  onCycle,
  className = "",
}: {
  label: string;
  /** 지금 값. 미지정이면 null — placeholder를 muted 400으로 보인다. */
  value: string | null;
  placeholder: string;
  onCycle: () => void;
  className?: string;
}) {
  const shown = value ?? placeholder;
  return (
    <button
      type="button"
      onClick={onCycle}
      aria-label={`${label}: ${shown} (누르면 바뀜)`}
      className={
        `${base} h-11 px-3 rounded-field bg-surface border-2 border-ink text-body ` +
        (value === null ? "font-normal text-muted " : "font-extrabold text-ink ") +
        className
      }
    >
      {shown}
    </button>
  );
}
