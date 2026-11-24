// 여러 줄 칸 — 확장 사양서 5-1. 입력칸(TextField)과 같은 테두리·모서리·오류 표현.
// 화면은 입력값을 다듬지 않는다 — onChange는 친 문자열 그대로다.
import { Field } from "@base-ui/react/field";
import type { TextareaHTMLAttributes } from "react";

type Props = Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "onChange"> & {
  label: string;
  value: string;
  onChange: (value: string) => void;
  error?: string | null;
};

export function Textarea({ label, value, onChange, error = null, className = "", ...rest }: Props) {
  return (
    <Field.Root invalid={Boolean(error)} className={`flex flex-col gap-1.5 ${className}`}>
      <Field.Label className="text-caption text-muted">{label}</Field.Label>
      <Field.Control
        render={<textarea rows={3} {...rest} />}
        value={value}
        onValueChange={(next) => onChange(String(next))}
        aria-invalid={error ? true : undefined}
        className={
          "block max-h-50 min-h-18 w-full resize-y rounded-chip bg-sunken px-4 py-2.5 text-body text-ink placeholder:text-faint " +
          (error ? "border-2 border-danger-dot" : "border-0")
        }
      />
      {error ? (
        <Field.Error match className="text-small font-bold text-danger">
          {error}
        </Field.Error>
      ) : null}
    </Field.Root>
  );
}
