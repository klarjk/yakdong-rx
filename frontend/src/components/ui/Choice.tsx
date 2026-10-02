// 고르는 부품 — 약종 선택(사양서 2-4) · 태그(2-5) · 체크 상자(3-4 설정).
import { Checkbox } from "@base-ui/react/checkbox";
import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import { Toggle } from "@base-ui/react/toggle";
import type { ReactNode } from "react";

/**
 * 약종 선택 — 한 줄에 같은 너비로 나란히(role="radiogroup"). 이름이 빈 칸은 호출자가 빼고 넘긴다.
 * 값은 약종의 식별자 문자열이다. 고른 뒤 첩수·용량·포수를 채우는 것은 서버가 준 문자열이다(ADR-002 3-4).
 */
export function OptionGroup({
  label,
  options,
  value,
  onChange,
}: {
  label: string;
  options: ReadonlyArray<{ value: string; label: string }>;
  value: string | null;
  onChange: (value: string) => void;
}) {
  return (
    <RadioGroup
      aria-label={label}
      value={value}
      onValueChange={(next) => onChange(String(next))}
      className="flex gap-2"
    >
      {options.map((option) => (
        <Radio.Root
          key={option.value}
          value={option.value}
          className={
            "h-12 min-w-0 flex-1 cursor-pointer truncate rounded-option border-2 px-2 text-strong " +
            "border-line-strong bg-surface font-normal text-ink " +
            "data-checked:border-primary data-checked:bg-primary data-checked:font-bold data-checked:text-white"
          }
        >
          {option.label}
        </Radio.Root>
      ))}
    </RadioGroup>
  );
}

/**
 * 태그 — 켜짐/꺼짐을 바탕색과 굵기 두 겹으로 가른다(aria-pressed).
 * 문구는 서식의 판독 키라 화면용으로 줄이거나 바꾸지 않는다 — 호출자가 sheetmap 문구를 그대로 넘긴다.
 */
export function TagToggle({
  pressed,
  onChange,
  children,
}: {
  pressed: boolean;
  onChange: (pressed: boolean) => void;
  children: ReactNode;
}) {
  return (
    <Toggle
      pressed={pressed}
      onPressedChange={(next) => onChange(next)}
      className={
        "h-8.5 cursor-pointer rounded-pill border-2 px-3.5 text-small " +
        "border-line-strong bg-surface font-normal text-muted " +
        "data-pressed:border-ink data-pressed:bg-ink data-pressed:font-bold data-pressed:text-white"
      }
    >
      {children}
    </Toggle>
  );
}

/** 태그 묶음 — 줄바꿈 배치, 사이 6px. 누르는 자리 44px을 위해 위아래로 여백을 둔다. */
export function TagGroup({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap gap-1.5 py-1">{children}</div>;
}

/** 체크 상자와 설명 한 줄(설정 화면). */
export function CheckboxField({
  label,
  description,
  checked,
  onChange,
}: {
  label: string;
  description?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-start gap-3">
      <Checkbox.Root
        checked={checked}
        onCheckedChange={(next) => onChange(next)}
        className={
          "mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-field border-2 " +
          "border-field-border bg-surface data-checked:border-primary data-checked:bg-primary"
        }
      >
        <Checkbox.Indicator className="text-white">
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
            <path d="M3 8.5l3.2 3L13 4.5" fill="none" stroke="currentColor" strokeWidth="2.25" />
          </svg>
        </Checkbox.Indicator>
      </Checkbox.Root>
      <span className="flex flex-col">
        <span className="text-body font-bold">{label}</span>
        {description ? <span className="text-small text-muted">{description}</span> : null}
      </span>
    </label>
  );
}
