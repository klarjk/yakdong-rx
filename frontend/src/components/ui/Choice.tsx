// 고르는 부품 — 약종 선택(사양서 2-4) · 태그(2-5) · 체크 상자(3-4 설정 · 가져오기 덮어쓰기 목록).
import { Checkbox } from "@base-ui/react/checkbox";
import { Radio } from "@base-ui/react/radio";
import { RadioGroup } from "@base-ui/react/radio-group";
import { Toggle } from "@base-ui/react/toggle";
import type { ReactNode } from "react";

/** 약종 이름이 이 글자 수를 넘으면 작은 글씨로 두 줄까지 쓴다(다섯 칸 너비에 큰 글씨는 네 자 남짓). */
const LONG_LABEL = 4;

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
          title={option.label}
          // 꺼짐은 카드 면 + 선 색 테두리, 켜짐은 주 단추 색.
          className={
            "flex h-12 min-w-0 flex-1 cursor-pointer items-center justify-center rounded-chip border px-2 " +
            "border-line-strong bg-surface text-ink " +
            "data-checked:border-primary data-checked:bg-primary data-checked:font-bold data-checked:text-on-primary"
          }
        >
          {/* 긴 이름은 자르지 않고 글씨를 줄여 두 줄까지 보인다. 그보다 길면 두 줄 끝에서 줄인다. */}
          <span
            className={
              "line-clamp-2 text-center " +
              (option.label.length > LONG_LABEL ? "text-small leading-tight" : "text-strong")
            }
          >
            {option.label}
          </span>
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
        "h-8.5 cursor-pointer rounded-chip border px-3.5 text-small " +
        "border-line-strong bg-surface font-normal text-muted " +
        "data-pressed:border-primary data-pressed:bg-ok-soft data-pressed:font-bold data-pressed:text-ok"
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

/**
 * 체크 상자 하나. 혼합(`indeterminate`)이면 가로 막대를 그리고 읽기 프로그램에 mixed로 알린다.
 * 이름표는 감싼 `label`이 주거나 `aria-label`로 준다.
 */
export function Check({
  checked,
  indeterminate = false,
  disabled = false,
  onChange,
  "aria-label": ariaLabel,
  className = "",
}: {
  checked: boolean;
  indeterminate?: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
  "aria-label"?: string;
  className?: string;
}) {
  return (
    <Checkbox.Root
      checked={checked}
      indeterminate={indeterminate}
      disabled={disabled}
      aria-label={ariaLabel}
      onCheckedChange={(next) => onChange(next)}
      className={
        "flex size-6 shrink-0 cursor-pointer items-center justify-center rounded-chip border-2 " +
        "border-line-strong bg-sunken data-checked:border-primary data-checked:bg-primary " +
        "data-indeterminate:border-primary data-indeterminate:bg-primary data-disabled:cursor-default " +
        "data-disabled:opacity-50 " +
        className
      }
    >
      <Checkbox.Indicator className="text-on-primary">
        <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
          {indeterminate ? (
            <path d="M3.5 8h9" fill="none" stroke="currentColor" strokeWidth="2.25" />
          ) : (
            <path d="M3 8.5l3.2 3L13 4.5" fill="none" stroke="currentColor" strokeWidth="2.25" />
          )}
        </svg>
      </Checkbox.Indicator>
    </Checkbox.Root>
  );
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
      <Check checked={checked} onChange={onChange} className="mt-0.5" />
      <span className="flex flex-col">
        <span className="text-body font-bold">{label}</span>
        {description ? <span className="text-small text-muted">{description}</span> : null}
      </span>
    </label>
  );
}
