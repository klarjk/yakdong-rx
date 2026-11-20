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

// 색·테두리
const looks: Record<ButtonVariant, string> = {
  primary: "bg-primary text-white enabled:active:bg-primary-ink",
  ink: "bg-ink text-white enabled:active:bg-primary-ink",
  outline: "bg-surface text-primary border-2 border-primary enabled:active:bg-surface-soft",
  soft: "bg-surface-soft text-primary enabled:active:bg-line-strong",
  round: "bg-surface text-ink border border-field-border enabled:active:bg-surface-soft",
  icon: "text-faint enabled:active:bg-surface-soft",
};

// 크기·모서리·글자
const sizes: Record<ButtonVariant, string> = {
  primary: "h-14 px-6 rounded-cta text-data font-extrabold",
  ink: "h-14 px-6 rounded-cta text-data font-extrabold",
  outline: "h-11.5 px-5 rounded-field text-strong font-bold",
  soft: "h-9 px-4 rounded-pill text-small font-bold",
  round: "h-10 px-4 rounded-pill text-small",
  icon: "size-10 rounded-pill",
};

// 대화상자 아래 확인·취소 단추 — 색과 상관없이 크기 한 벌
const dialogSize = "h-11.5 min-w-30 px-5 rounded-field text-strong font-bold";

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
