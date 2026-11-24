// 자유 입력 + 후보 — 약재 이름 칸(사양서 3-1). Base UI Autocomplete를 `mode="none"`으로 쓴다:
// **후보 거르기를 화면이 하지 않는다** — 후보는 서버 조회 API가 정규화를 거쳐 걸러 준 목록이다
// (ADR-002 3-5). 고른 후보도 입력칸 문자열이 될 뿐이고, 이명을 바꿔 넣지 않는다.
//
// **한글 조합 중 후보 클릭(Base UI #5574, 001-N18 재현).** 조합 중인 글자가 남은 채 마우스로 후보를
// 고르면 값은 후보로 바뀌는데 칸에는 조합 중 글자가 남는다. 후보를 누르는 순간(pointerdown) 조합 중이면
// 입력칸에서 포커스를 뺐다가 돌려 조합을 먼저 끝낸다 — 그 뒤의 클릭이 후보 값으로 덮는다.
import { Autocomplete } from "@base-ui/react/autocomplete";
import { useRef } from "react";

type Props = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  /** 서버가 준 후보. 비어 있으면 목록을 열지 않는다(새 사용자는 후보가 없다 — 결정 8). */
  suggestions: ReadonlyArray<string>;
  hideLabel?: boolean;
  className?: string;
  inputClassName?: string;
  /** 친 글자가 있는데 후보가 없을 때 목록에 보일 문장. 없으면 목록을 닫는다. */
  emptyText?: string;
};

export function SuggestField({
  label,
  value,
  onChange,
  suggestions,
  hideLabel = false,
  className = "",
  inputClassName = "",
  emptyText,
}: Props) {
  const showEmpty = emptyText !== undefined && value !== "";
  const inputRef = useRef<HTMLInputElement>(null);
  const composingRef = useRef(false);
  const finishComposition = () => {
    const input = inputRef.current;
    if (!composingRef.current || input === null) return;
    input.blur();
    input.focus();
  };
  return (
    <Autocomplete.Root
      items={suggestions as string[]}
      value={value}
      onValueChange={(next) => onChange(next)}
      mode="none"
    >
      <label className={`flex flex-col gap-1.5 ${className}`}>
        <span className={hideLabel ? "sr-only" : "text-caption text-muted"}>{label}</span>
        <Autocomplete.Input
          ref={inputRef}
          onCompositionStart={() => {
            composingRef.current = true;
          }}
          onCompositionEnd={() => {
            composingRef.current = false;
          }}
          className={
            "h-12 rounded-chip border-0 bg-sunken px-4 text-strong text-ink placeholder:text-faint " +
            inputClassName
          }
        />
      </label>
      <Autocomplete.Portal>
        <Autocomplete.Positioner sideOffset={4}>
          <Autocomplete.Popup
            className={
              "w-(--anchor-width) rounded-field border border-line-strong bg-surface py-1 " + (showEmpty ? "" : "data-empty:hidden")
            }
          >
            {showEmpty ? (
              <Autocomplete.Empty className="px-3 py-2 text-body text-muted">{emptyText}</Autocomplete.Empty>
            ) : null}
            <Autocomplete.List>
              {(item: string) => (
                <Autocomplete.Item
                  key={item}
                  value={item}
                  onPointerDown={finishComposition}
                  className="cursor-pointer px-3 py-2 text-strong data-highlighted:bg-surface-soft"
                >
                  {item}
                </Autocomplete.Item>
              )}
            </Autocomplete.List>
          </Autocomplete.Popup>
        </Autocomplete.Positioner>
      </Autocomplete.Portal>
    </Autocomplete.Root>
  );
}
