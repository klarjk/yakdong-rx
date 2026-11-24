// 입력칸 — 사양서 2-3·2-1(오류). 이름표는 칸 위, 오류 문장은 칸 아래.
// 모양은 console-look 사양서 5절 — 가라앉힌 면, 테두리 없음, 포커스 때 초록 2px 테(styles/index.css).
// **화면은 입력값을 다듬지 않는다**(ADR-002 3-5) — onChange는 사용자가 친 문자열 그대로다.
import { Field } from "@base-ui/react/field";
import { useRef, type InputHTMLAttributes } from "react";

// 달력이 받는 값은 yyyy-mm-dd뿐이다. 다른 모양은 달력을 빈 채로 열고, 글 칸 값은 건드리지 않는다.
const PICKER_VALUE = /^\d{4}-\d{2}-\d{2}$/;

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "size"> & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** 숫자 칸 — 오른쪽 정렬, 고정폭 숫자, inputMode="decimal". 값은 여전히 문자열이다. */
  numeric?: boolean;
  /** 사람이 덮어쓴 값(직접 입력 중인 총물량) — 주의색 2px 테두리(사양서 2-8). */
  manual?: boolean;
  /** 서버가 준 칸별 사유. 있으면 오류색 테두리와 문장(사양서 2-1). */
  error?: string | null;
  /** 이름표를 눈에 보이지 않게 둔다(표 안의 칸). 읽기 프로그램에는 남는다. */
  hideLabel?: boolean;
  inputClassName?: string;
  /** 날짜 칸 — 칸 안 오른쪽에 달력 그림 단추. 고른 값은 브라우저가 주는 yyyy-mm-dd 그대로 onChange로 간다. */
  calendar?: boolean;
};

export function TextField({
  label,
  value,
  onChange,
  numeric = false,
  manual = false,
  error = null,
  hideLabel = false,
  className = "",
  inputClassName = "",
  calendar = false,
  ...rest
}: Props) {
  const picker = useRef<HTMLInputElement>(null);
  const border = error
    ? "border-2 border-danger-dot"
    : manual
      ? "border-2 border-warn text-title font-bold"
      : "border-0";
  return (
    <Field.Root invalid={Boolean(error)} className={`flex flex-col gap-1.5 ${className}`}>
      <Field.Label className={hideLabel ? "sr-only" : "text-caption text-muted"}>{label}</Field.Label>
      <div className="relative">
        <Field.Control
          value={value}
          onValueChange={(next) => onChange(next)}
          inputMode={numeric ? "decimal" : rest.inputMode}
          aria-invalid={error ? true : undefined}
          // Field가 붙이는 aria-labelledby(보이는 이름표)가 aria-label보다 앞서므로, aria-label을 주면 끊는다
          aria-labelledby={rest["aria-label"] ? undefined : rest["aria-labelledby"]}
          className={
            `block h-12 w-full px-4 rounded-chip bg-sunken text-ink placeholder:text-faint ${border} ` +
            (numeric ? "text-right tabular text-strong " : "text-strong ") +
            (calendar ? "pr-11 " : "") +
            inputClassName
          }
          {...rest}
        />
        {calendar ? (
          // 달력은 단추 자리에 겹친 날짜 칸이 띄운다
          <span className="absolute inset-y-0 right-1.5 flex items-center">
            <button
              type="button"
              aria-label={`${label} 달력에서 고르기`}
              disabled={rest.disabled}
              onClick={() => picker.current?.showPicker?.()}
              className="flex h-8 w-8 items-center justify-center rounded-chip text-muted hover:bg-surface-soft disabled:opacity-40"
            >
              <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
                <rect x="3" y="5" width="18" height="16" rx="2" />
                <path d="M3 10h18M8 3v4M16 3v4" strokeLinecap="round" />
              </svg>
            </button>
            <input
              ref={picker}
              type="date"
              tabIndex={-1}
              aria-hidden
              value={PICKER_VALUE.test(value) ? value : ""}
              onChange={(event) => onChange(event.target.value)}
              className="pointer-events-none absolute inset-0 opacity-0"
            />
          </span>
        ) : null}
      </div>
      {error ? (
        <Field.Error match className="text-small font-bold text-danger">
          {error}
        </Field.Error>
      ) : null}
    </Field.Root>
  );
}
