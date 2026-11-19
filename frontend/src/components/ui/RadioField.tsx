// 한 줄 고르기 — 확장 사양서 5-1. role="radiogroup", 줄바꿈 배치.
// 꺼짐 field-border 1px, 켜짐 primary 2px + primary 글자 700. 값은 서버가 준 문자열 그대로다.
import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import { useId } from "react";

type Props = {
  label: string;
  value: string;
  options: ReadonlyArray<{ value: string; label: string }>;
  onChange: (value: string) => void;
  error?: string | null;
  className?: string;
  "data-field"?: string;
};

export function RadioField({ label, value, options, onChange, error = null, className = "", ...rest }: Props) {
  const labelId = useId();
  const errorId = useId();
  return (
    <div className={`flex flex-col gap-1.5 ${className}`}>
      <span id={labelId} className="text-caption text-muted">
        {label}
      </span>
      <RadioGroup
        {...rest}
        aria-labelledby={labelId}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        value={value === "" ? null : value}
        onValueChange={(next) => onChange(String(next))}
        className="flex flex-wrap gap-2"
      >
        {options.map((option) => (
          <Radio.Root
            key={option.value}
            value={option.value}
            className={
              "flex h-11 cursor-pointer items-center rounded-field border bg-surface px-4 text-body text-ink " +
              "border-field-border data-checked:border-2 data-checked:border-primary data-checked:font-bold " +
              "data-checked:text-primary"
            }
          >
            {option.label}
          </Radio.Root>
        ))}
      </RadioGroup>
      {error ? (
        <p id={errorId} className="m-0 text-small font-bold text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}
