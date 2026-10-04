// 입력칸 — 사양서 2-3·2-1(오류). 이름표는 칸 위, 오류 문장은 칸 아래.
// **화면은 입력값을 다듬지 않는다**(ADR-002 3-5) — onChange는 사용자가 친 문자열 그대로다.
import { Field } from "@base-ui/react/field";
import type { InputHTMLAttributes } from "react";

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange" | "size"> & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** 숫자 칸 — 오른쪽 정렬, 고정폭 숫자, inputMode="decimal". 값은 여전히 문자열이다. */
  numeric?: boolean;
  /** 사람이 덮어쓴 값(직접 입력 중인 총물량) — 주황 2px 테두리(사양서 2-8). */
  manual?: boolean;
  /** 서버가 준 칸별 사유. 있으면 빨간 테두리와 문장(사양서 2-1). */
  error?: string | null;
  /** 이름표를 눈에 보이지 않게 둔다(표 안의 칸). 읽기 프로그램에는 남는다. */
  hideLabel?: boolean;
  inputClassName?: string;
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
  ...rest
}: Props) {
  const border = error
    ? "border-2 border-danger"
    : manual
      ? "border-2 border-manual text-title font-bold"
      : "border border-field-border";
  return (
    <Field.Root invalid={Boolean(error)} className={`flex flex-col gap-1.5 ${className}`}>
      <Field.Label className={hideLabel ? "sr-only" : "text-caption text-muted"}>{label}</Field.Label>
      <Field.Control
        value={value}
        onValueChange={(next) => onChange(next)}
        inputMode={numeric ? "decimal" : rest.inputMode}
        aria-invalid={error ? true : undefined}
        // Field가 붙이는 aria-labelledby(보이는 이름표)가 aria-label보다 앞서므로, aria-label을 주면 끊는다
        aria-labelledby={rest["aria-label"] ? undefined : rest["aria-labelledby"]}
        className={
          `h-11.5 px-3 rounded-field bg-surface text-ink ${border} ` +
          (numeric ? "text-right tabular text-data " : "text-body ") +
          inputClassName
        }
        {...rest}
      />
      {error ? (
        <Field.Error match className="text-small font-bold text-danger">
          {error}
        </Field.Error>
      ) : null}
    </Field.Root>
  );
}
