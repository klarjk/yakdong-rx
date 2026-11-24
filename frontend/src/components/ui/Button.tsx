// 단추 — console-look 사양서 5절(큰 단추·글자 단추). 모든 누르는 것은 진짜 <button>이다.
import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";

export type ButtonVariant =
  | "primary" // 큰 주 단추 — 저장
  | "ink" // 큰 보조 단추 — 발행·인쇄
  | "outline" // 글자 단추(밝은 글씨)
  | "soft" // 글자 단추(보조 글씨)
  | "round" // 글자 단추(보조 글씨) — soft와 같은 모양
  | "icon"; // 아이콘 단추 — 줄 지우기 (aria-label 필수)

const base =
  "inline-flex items-center justify-center gap-2 select-none cursor-pointer " +
  "disabled:cursor-default disabled:text-faint";

// 색·테두리
const looks: Record<ButtonVariant, string> = {
  primary: "bg-primary text-on-primary enabled:hover:bg-primary-hover disabled:bg-sunken",
  ink: "bg-surface-soft text-ink enabled:hover:bg-line-strong disabled:bg-sunken",
  outline: "bg-surface-soft text-ink enabled:hover:bg-line-strong",
  soft: "bg-surface-soft text-muted enabled:hover:bg-line-strong",
  round: "bg-surface-soft text-muted enabled:hover:bg-line-strong",
  icon: "text-muted enabled:hover:bg-surface-soft",
};

// 크기·모서리·글자
const sizes: Record<ButtonVariant, string> = {
  primary: "h-14 min-w-[150px] px-6 rounded-field text-strong font-semibold",
  ink: "h-14 min-w-[150px] px-6 rounded-field text-strong",
  outline: "h-9 px-3.5 rounded-chip text-body whitespace-nowrap",
  soft: "h-9 px-3.5 rounded-chip text-body whitespace-nowrap",
  round: "h-9 px-3.5 rounded-chip text-body whitespace-nowrap",
  icon: "size-9 rounded-chip",
};

// 대화상자 아래 확인·취소 단추 — 색과 상관없이 글자 단추 크기 한 벌(확인만 주 단추 색)
const dialogSize = "h-9 min-w-24 px-3.5 rounded-chip text-body font-semibold whitespace-nowrap";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  /** 대화상자 아래 확인·취소 단추. 색은 variant를 따르고 크기는 모두 같다. */
  dialog?: boolean;
  children: ReactNode;
  ref?: Ref<HTMLButtonElement>;
};

export function Button({ variant = "soft", dialog = false, className = "", type = "button", ...rest }: Props) {
  const size = dialog ? dialogSize : sizes[variant];
  return <button type={type} className={`${base} ${looks[variant]} ${size} ${className}`} {...rest} />;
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
  /** 지금 값. 미지정이면 null — placeholder를 보조 글씨로 보인다. */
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
        `${base} h-9 px-3.5 rounded-chip bg-surface-soft text-body ` +
        (value === null ? "font-normal text-muted " : "font-bold text-ink ") +
        className
      }
    >
      {shown}
    </button>
  );
}
