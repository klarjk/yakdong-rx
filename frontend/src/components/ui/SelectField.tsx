// 고르기 칸 — 확장 사양서 5-1. Base UI Select. 닫힌 모습은 입력칸(높이 46) + 오른쪽 꺾쇠.
// 값과 선택지는 서버가 준 문자열 그대로다.
import { Field } from "@base-ui/react/field";
import { Select } from "@base-ui/react/select";

type Option = { value: string; label: string };

type Props = {
  label: string;
  value: string;
  options: ReadonlyArray<Option>;
  onChange: (value: string) => void;
  error?: string | null;
  className?: string;
  id?: string;
  "data-field"?: string;
};

export function SelectField({ label, value, options, onChange, error = null, className = "", ...rest }: Props) {
  return (
    <Field.Root invalid={Boolean(error)} className={`flex flex-col gap-1.5 ${className}`}>
      <Select.Root
        items={options as Option[]}
        value={value === "" ? null : value}
        onValueChange={(next) => onChange(next === null ? "" : String(next))}
      >
        <Field.Label className="text-caption text-muted">{label}</Field.Label>
        <Select.Trigger
          {...rest}
          aria-invalid={error ? true : undefined}
          className={
            "flex h-11.5 w-full items-center justify-between gap-2 rounded-field bg-surface px-3 text-left text-body text-ink " +
            (error ? "border-2 border-danger" : "border border-field-border")
          }
        >
          <Select.Value className="truncate data-placeholder:text-faint" placeholder="고르세요" />
          <Select.Icon className="text-faint">
            <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
              <path d="M4 6l4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </Select.Icon>
        </Select.Trigger>
        <Select.Portal>
          <Select.Positioner sideOffset={4} alignItemWithTrigger={false} className="z-50">
            <Select.Popup className="min-w-(--anchor-width) rounded-option bg-surface py-1 shadow-dialog outline-none">
              <Select.List className="max-h-[min(var(--available-height),320px)] overflow-y-auto">
                {options.map((option) => (
                  <Select.Item
                    key={option.value}
                    value={option.value}
                    className={
                      "flex h-11 cursor-pointer items-center px-3 text-body outline-none " +
                      "data-highlighted:bg-surface-soft data-selected:bg-surface-soft data-selected:font-bold"
                    }
                  >
                    <Select.ItemText>{option.label}</Select.ItemText>
                  </Select.Item>
                ))}
              </Select.List>
            </Select.Popup>
          </Select.Positioner>
        </Select.Portal>
      </Select.Root>
      {error ? (
        <Field.Error match className="text-small font-bold text-danger">
          {error}
        </Field.Error>
      ) : null}
    </Field.Root>
  );
}
