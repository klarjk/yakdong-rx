// 지면 — 엑셀 처방전 서식 A1:I35를 9열×35행 격자로 그린다(console-look 사양서 3-2, 시안 `.pf-table`).
//
// - 선은 칸 테두리가 아니라 선 요소다(굵기 셋). 지면 안에는 화면 색을 쓰지 않는다.
// - 화면은 계산하지 않는다 — 그램·약재총량·총물량은 서버 미리보기 글자다. 값이 없거나 0이면 빈칸이고
//   `≈`·단위를 붙이지 않는다(P8).
// - 약재 줄은 번호 붙은 30줄 고정이다(P6). 줄 지우기는 번호 칸에 올렸을 때만 보이고 Tab 순서 밖이다(P5).
// - 차트번호·이름은 표시다. 「등록 전」 환자만 이름 칸이 입력칸이다(P15).
// - 칸 사이 방향키·Enter 이동은 `nav.ts`가 `data-nav`(첫 행,끝 행,열)로 한다(P4).
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Fragment, useEffect, useId, useRef, useState, type Dispatch } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { PrescriptionDraft } from "@/contracts/formula";

import type { Action, KindOption, PatientRef, PendingPatient, TidyField } from "./draft";
import { onPaperKeyDown } from "./nav";
import "./paper.css";
import type { PreviewOut } from "./usePreview";

type TagOption = components["schemas"]["TagOption"];

/** 약재 줄 수 — 서식의 5~34행. 서버(`sheetmap.ITEM_ROW_COUNT`)가 저장 때 같은 수로 막는다. */
export const ITEM_ROWS = 30;

/** 약재 자동완성 지연(P7). */
export const HERB_DELAY_MS = 200;

const ROWS = Array.from({ length: ITEM_ROWS }, (_, index) => index);

// 시안의 선 요소 그대로: [굵기-변, 격자 자리]. 약재 줄 사이·오른쪽 계산 줄 사이의 점선은 아래에서 돌려 그린다.
const LINES: ReadonlyArray<readonly [string, string]> = [
  ["thin-left", "1/1/35/2"],
  ["thin-right", "1/1/4/2"],
  ["hair-right", "4/1/35/2"],
  ["hair-right", "4/2/35/3"],
  ["hair-right", "4/3/35/4"],
  ["hair-right", "4/4/35/5"],
  ["thin-right", "1/5/4/6"],
  ["hair-right", "4/5/35/6"],
  ["thin-right", "1/6/35/7"],
  ["thin-right", "12/7/15/8"],
  ["thin-right", "16/7/17/8"],
  ["thin-right", "24/7/31/8"],
  ["thin-right", "34/7/35/8"],
  ["thin-right", "1/9/5/10"],
  ["thick-right", "5/9/12/10"],
  ["thin-right", "12/9/35/10"],
  ["thin-top", "1/1/2/10"],
  ["thin-bottom", "1/1/2/10"],
  ["thin-bottom", "2/1/3/10"],
  ["thin-bottom", "3/1/4/10"],
  ["thin-bottom", "34/1/35/10"],
  ["thin-bottom", "4/7/5/10"],
  ["thin-bottom", "5/7/6/10"],
  ["thick-bottom", "11/7/12/10"],
  ["thick-bottom", "14/7/15/8"],
  ["thin-bottom", "14/8/15/10"],
  ["thin-bottom", "15/7/16/8"],
  ["thin-bottom", "16/7/17/10"],
  ["thin-bottom", "22/7/23/10"],
  ["thin-bottom", "23/7/24/10"],
  ["thin-bottom", "30/7/31/10"],
  ["thin-bottom", "33/7/34/10"],
  ...Array.from({ length: 30 }, (_, i) => ["hair-bottom", `${i + 4}/2/${i + 5}/7`] as const),
  ...Array.from({ length: 6 }, (_, i) => ["hair-bottom", `${i + 24}/7/${i + 25}/10`] as const),
];

// 복용주의 9개의 서식 자리(줄·칸 그대로, P13) — [키, 차지하는 칸 수]. 문구는 서버가 준다.
const CAUTION_LAYOUT: ReadonlyArray<readonly [string, number]> = [
  ["alcohol", 1],
  ["coffee", 1],
  ["tobacco", 1],
  ["chicken", 2],
  ["pork", 1],
  ["flour", 2],
  ["raw_radish", 1],
  ["spicy_salty", 3],
  ["cold_food", 3],
];

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

const at = (gridArea: string) => ({ gridArea });

function HerbName({ index, value, dispatch }: { index: number; value: string; dispatch: Dispatch<Action> }) {
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const composing = useRef(false);
  const timer = useRef<number | undefined>(undefined);
  /** 서버에 물은 글자. null이면 목록을 닫는다. */
  const [asked, setAsked] = useState<string | null>(null);
  const [active, setActive] = useState(-1);
  const { data } = useQuery({
    queryKey: ["prescription", "herbs", asked],
    queryFn: async () => {
      const { data } = await api.GET("/api/prescription/herbs", { params: { query: { q: asked ?? "" } } });
      return data?.names ?? [];
    },
    enabled: asked !== null && asked !== "",
    staleTime: 30_000,
    placeholderData: keepPreviousData,
  });
  const names = asked === null || asked === "" ? [] : (data ?? []);
  useEffect(() => () => window.clearTimeout(timer.current), []);

  const close = () => {
    window.clearTimeout(timer.current);
    setAsked(null);
    setActive(-1);
  };
  // 멎고 200ms 뒤에 묻는다. 한글 조합 중에는 묻지 않는다(조합이 끝나면 다시 잰다).
  const ask = (text: string) => {
    window.clearTimeout(timer.current);
    if (composing.current) return;
    timer.current = window.setTimeout(() => {
      setAsked(text);
      setActive(-1);
    }, HERB_DELAY_MS);
  };
  // 고른 후보는 입력칸 문자열이 될 뿐이다 — 이명을 바꿔 넣지 않는다. 고른 직후 목록을 다시 열지 않는다.
  const pick = (name: string) => {
    close();
    dispatch({ type: "item", index, field: "herb_name", value: name });
  };

  return (
    <div className="pf-item-cell pf-item-herb">
      <input
        ref={input}
        className="pf-input"
        type="text"
        role="combobox"
        aria-label={`약재 ${index + 1} 이름`}
        aria-autocomplete="list"
        aria-expanded={names.length > 0}
        aria-controls={names.length > 0 ? listId : undefined}
        aria-activedescendant={active >= 0 ? `${listId}-${active}` : undefined}
        autoComplete="off"
        data-nav={`${index + 5},${index + 5},3`}
        value={value}
        onChange={(event) => {
          dispatch({ type: "item", index, field: "herb_name", value: event.target.value });
          ask(event.target.value);
        }}
        onCompositionStart={() => {
          composing.current = true;
        }}
        onCompositionEnd={(event) => {
          composing.current = false;
          ask(event.currentTarget.value);
        }}
        onBlur={close}
        onKeyDown={(event) => {
          if (names.length === 0 || event.nativeEvent.isComposing) return;
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            // 끝에서 처음으로 돈다
            const step = event.key === "ArrowDown" ? 1 : -1;
            setActive((active + step + names.length + (active < 0 && step < 0 ? 1 : 0)) % names.length);
            event.preventDefault();
          } else if (event.key === "Enter" && active >= 0) {
            // 화살표로 고른 후보가 있을 때만 선택이다. 없으면 아래 칸으로 간다(nav.ts).
            pick(names[active]!);
            event.preventDefault();
          } else if (event.key === "Escape") {
            close();
            event.preventDefault();
          }
        }}
      />
      {names.length > 0 ? (
        <ul id={listId} role="listbox" className="herb-suggest-list">
          {names.map((name, order) => (
            <li
              key={name}
              id={`${listId}-${order}`}
              role="option"
              aria-selected={order === active}
              className="herb-suggest-item"
              onMouseDown={(event) => {
                // 포커스를 칸에 둔 채 고른다. 조합 중이면 포커스를 뺐다 돌려 조합을 먼저 끝낸다 —
                // 그러지 않으면 값은 후보로 바뀌는데 칸에 조합 중 글자가 남는다.
                event.preventDefault();
                if (composing.current) {
                  input.current?.blur();
                  input.current?.focus();
                }
                pick(name);
              }}
            >
              {name}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

function Tag({
  label,
  checked,
  span,
  onChange,
}: {
  label: string;
  checked: boolean;
  span?: number;
  onChange: (on: boolean) => void;
}) {
  return (
    <label className="pf-tag" style={span ? { gridColumn: `span ${span}` } : undefined}>
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>{label}</span>
    </label>
  );
}

export function Paper({
  draft,
  patient,
  pending,
  nameError,
  preview,
  previewPending,
  kinds,
  cautionItems,
  referenceItems,
  liquid2Enabled,
  paymentPrint,
  monoPrint,
  switching,
  hint,
  unexported,
  dispatch,
  onManual,
  onLeave,
}: {
  draft: PrescriptionDraft;
  patient: PatientRef | null;
  pending: PendingPatient | null;
  /** 저장 거절이 가리킨 「등록 전」 이름 칸의 사유. */
  nameError: string | null;
  preview: PreviewOut | null;
  previewPending: boolean;
  kinds: ReadonlyArray<KindOption>;
  cautionItems: ReadonlyArray<TagOption>;
  referenceItems: ReadonlyArray<TagOption>;
  /** 설정의 둘째 식 사용. 끄면 둘째 총물량 칸을 값·단위째 비운다(값은 편집 상태에 그대로 둔다). */
  liquid2Enabled: boolean;
  /** 설정의 결제 정보 인쇄. 끄면 앱 안 인쇄에서 결제일·결제수단이 서식의 빈 틀로 나간다(발행과 같다). 화면은 그대로다. */
  paymentPrint: boolean;
  /** 설정의 흑백 인쇄. 켜면 앱 안 인쇄에서 고른 복용주의·참고가 빨강 대신 검정 밑줄로 나간다(발행과 같다). */
  monoPrint: boolean;
  /** 자동 → 직접 입력 전환이 도는 중. */
  switching: boolean;
  /** 지면 아래 안내 줄(직접 입력으로 바꿨는데 빈 칸이 된 사유 등). */
  hint: string | null;
  /** 저장된 처방이 아직 발행되지 않았다(서버 판정). */
  unexported: boolean;
  dispatch: Dispatch<Action>;
  onManual: () => void;
  /** 처방일·금액 칸이 포커스를 잃었다 — 정리 문자열을 받을 차례다(ADR-004 결정 17-3). */
  onLeave: (field: TidyField) => void;
}) {
  const kindId = useId();
  const manual = draft.liquid_source === "manual";
  const text = (field: "pres_date" | "formula_name" | "formula_source" | "reference", label: string, nav: string, className: string) => (
    <input
      className={`pf-input ${className}`}
      type="text"
      aria-label={label}
      autoComplete="off"
      data-nav={nav}
      data-field={field}
      value={draft[field]}
      onChange={(event) => dispatch({ type: "field", field, value: event.target.value })}
      onBlur={field === "pres_date" ? () => onLeave("pres_date") : undefined}
    />
  );
  const number = (field: "chub_count" | "dose_cc" | "po_count" | "don_to_gram", label: string, row: number, unit: string, name: string) => (
    <>
      <div className="pf-label" style={at(`${row} / 7 / ${row + 1} / 8`)}>
        {name}
      </div>
      <div className="pf-cell pf-value" style={at(`${row} / 8 / ${row + 1} / 9`)}>
        <input
          className="pf-input pf-input-num"
          type="text"
          inputMode="decimal"
          aria-label={label}
          autoComplete="off"
          data-nav={`${row},${row},8`}
          value={draft[field]}
          onChange={(event) => dispatch({ type: "field", field, value: event.target.value })}
        />
      </div>
      <div className="pf-unit" style={at(`${row} / 9 / ${row + 1} / 10`)}>
        {unit}
      </div>
    </>
  );
  const liquid = (line: 0 | 1, row: number, label: string, shown: string | undefined) => (
    <>
      <div className="pf-cell pf-value" style={at(`${row} / 8 / ${row + 1} / 9`)}>
        {manual ? (
          <input
            className="pf-input pf-input-num"
            type="text"
            inputMode="decimal"
            aria-label={label}
            autoComplete="off"
            data-nav={`${row},${row},8`}
            value={draft.liquid_manual[line]}
            onChange={(event) => dispatch({ type: "manualValue", line, value: event.target.value })}
          />
        ) : (
          <span className="pf-calc" aria-label={label}>
            {shown}
          </span>
        )}
      </div>
      <div className="pf-unit" style={at(`${row} / 9 / ${row + 1} / 10`)}>
        cc
      </div>
    </>
  );
  const payDate = ISO_DATE.test(draft.payment_date) ? draft.payment_date : "";
  const auto1 = preview?.total_liquid_cc_1 || "";
  const auto2 = preview?.total_liquid_cc_2 || "";
  const warnings = preview?.warnings ?? [];

  return (
    <form className="pf-form" aria-label="처방전 지면" onSubmit={(event) => event.preventDefault()} onKeyDown={onPaperKeyDown}>
      <div
        className="pf-sheet"
        data-pending={previewPending || undefined}
        data-print-payment={paymentPrint ? undefined : "off"}
        data-print-mono={monoPrint || undefined}
      >
        {/* 종이 머리 제목 — 인쇄에서만 보인다(시안 `.pf-title`) */}
        <div className="pf-title" aria-hidden="true">
          처방전
        </div>
        <div className="pf-table">
          {LINES.map(([kind, area]) => (
            <i key={`${kind}-${area}`} className={`pf-line pf-${kind}`} style={at(area)} />
          ))}

          {/* 머리 3행 */}
          <div className="pf-label pf-label-lg" style={at("1 / 1 / 2 / 2")}>
            차트번호
          </div>
          <div className="pf-cell" style={at("1 / 2 / 2 / 6")}>
            <span className="pf-shown pf-input-head">{pending?.chartNo ?? patient?.chart_no ?? ""}</span>
          </div>
          <div className="pf-label pf-label-lg" style={at("1 / 6 / 2 / 7")}>
            날짜
          </div>
          <div className="pf-cell" style={at("1 / 7 / 2 / 10")}>
            {text("pres_date", "처방일", "1,1,7", "pf-input-head")}
          </div>

          <div className="pf-label pf-label-lg" style={at("2 / 1 / 3 / 2")}>
            이름
          </div>
          <div className="pf-cell" style={at("2 / 2 / 3 / 6")}>
            {pending ? (
              <input
                className="pf-input pf-input-head"
                type="text"
                aria-label="이름"
                aria-invalid={nameError ? true : undefined}
                title={nameError ?? undefined}
                autoComplete="off"
                data-nav="2,2,2"
                value={pending.name}
                onChange={(event) => dispatch({ type: "pendingName", name: event.target.value })}
              />
            ) : (
              <span className="pf-shown pf-input-head">{patient?.name ?? ""}</span>
            )}
          </div>
          <div className="pf-cell" style={at("2 / 7 / 3 / 10")}>
            {text("formula_source", "출전", "2,2,7", "pf-input-head")}
          </div>

          <div className="pf-label pf-label-lg" style={at("3 / 1 / 4 / 2")}>
            참고
          </div>
          {/* 참고는 글자 칸 위에 태그가 얹힌 모양이고 언제나 입력칸이다(P13) */}
          <div className="pf-cell pf-overlay-cell" style={at("3 / 2 / 4 / 6")}>
            {text("reference", "참고", "3,3,2", "pf-input-under")}
            <div className="pf-ref-tags">
              {referenceItems.map((item) => (
                <Tag
                  key={item.key}
                  label={item.label}
                  checked={draft.reference_tags.includes(item.key)}
                  onChange={(on) => dispatch({ type: "tag", group: "reference_tags", key: item.key, on })}
                />
              ))}
            </div>
          </div>
          <div className="pf-label pf-label-lg" style={at("3 / 6 / 4 / 7")}>
            Code
          </div>
          <div className="pf-cell" style={at("3 / 7 / 4 / 10")}>
            {text("formula_name", "처방명", "3,3,7", "pf-input-head")}
          </div>

          {/* 약재 30줄 */}
          <div className="pf-side-label" style={at("4 / 1 / 35 / 2")}>
            <span>처 방</span>
            <span>&nbsp;</span>
            <span>내 용</span>
          </div>
          <div className="pf-label pf-label-no" style={at("4 / 2 / 5 / 3")}>
            No.
          </div>
          <div className="pf-label pf-label-lg" style={at("4 / 3 / 5 / 4")}>
            약재명
          </div>
          <div className="pf-label pf-label-lg" style={at("4 / 4 / 5 / 5")}>
            수치
          </div>
          <div className="pf-label pf-label-lg" style={at("4 / 5 / 5 / 6")}>
            돈
          </div>
          <div className="pf-label pf-label-lg" style={at("4 / 6 / 5 / 7")}>
            그램
          </div>
          <div className="pf-items">
            {ROWS.map((index) => {
              const item = draft.items[index];
              const gram = preview?.grams[index];
              return (
                <Fragment key={index}>
                  <div className="pf-item-no">
                    {item ? (
                      <button
                        type="button"
                        className="pf-row-delete"
                        tabIndex={-1}
                        aria-label={`약재 ${index + 1} 줄 지우기`}
                        onClick={() => dispatch({ type: "removeItem", index })}
                      >
                        ×
                      </button>
                    ) : null}
                    {index + 1}
                  </div>
                  <HerbName index={index} value={item?.herb_name ?? ""} dispatch={dispatch} />
                  <div className="pf-item-cell">
                    <input
                      className="pf-input"
                      type="text"
                      aria-label={`약재 ${index + 1} 수치`}
                      autoComplete="off"
                      data-nav={`${index + 5},${index + 5},4`}
                      value={item?.processing ?? ""}
                      onChange={(event) => dispatch({ type: "item", index, field: "processing", value: event.target.value })}
                    />
                  </div>
                  <div className="pf-item-cell">
                    <input
                      className="pf-input"
                      type="text"
                      inputMode="decimal"
                      aria-label={`약재 ${index + 1} 돈수`}
                      autoComplete="off"
                      data-nav={`${index + 5},${index + 5},5`}
                      value={item?.don ?? ""}
                      onChange={(event) => dispatch({ type: "item", index, field: "don", value: event.target.value })}
                    />
                  </div>
                  <div className="pf-item-gram">
                    <span className="pf-calc" aria-label={`약재 ${index + 1} 그램`}>
                      {gram && gram !== "0" ? gram : ""}
                    </span>
                  </div>
                </Fragment>
              );
            })}
          </div>

          {/* 오른쪽 — 복용주의·기타주의·메모 */}
          <div className="pf-label" style={at("5 / 7 / 6 / 10")}>
            복용주의
          </div>
          <div className="pf-caution" style={at("6 / 7 / 12 / 10")}>
            {CAUTION_LAYOUT.map(([key, span]) => {
              const item = cautionItems.find((each) => each.key === key);
              return item ? (
                <Tag
                  key={key}
                  label={item.label}
                  span={span}
                  checked={draft.caution_tags.includes(key)}
                  onChange={(on) => dispatch({ type: "tag", group: "caution_tags", key, on })}
                />
              ) : null;
            })}
          </div>
          <div className="pf-label" style={at("12 / 7 / 15 / 8")}>
            기타주의
          </div>
          <div className="pf-cell" style={at("12 / 8 / 15 / 10")}>
            <textarea
              className="pf-textarea"
              aria-label="기타주의"
              data-nav="12,14,8"
              value={draft.etc_caution}
              onChange={(event) => dispatch({ type: "field", field: "etc_caution", value: event.target.value })}
            />
          </div>
          <div className="pf-label" style={at("16 / 7 / 17 / 8")}>
            메모
          </div>
          <div className="pf-cell" style={at("17 / 7 / 23 / 10")}>
            <textarea
              className="pf-textarea"
              aria-label="메모"
              data-nav="17,22,7"
              value={draft.memo}
              onChange={(event) => dispatch({ type: "field", field: "memo", value: event.target.value })}
            />
          </div>

          {/* 오른쪽 — 계산 영역. 단위는 옆 칸의 글자다 */}
          {number("chub_count", "첩수", 24, "貼", "첩수")}
          {number("dose_cc", "용량 cc", 25, "CC", "용량")}
          {number("po_count", "포수", 26, "포", "포수")}
          <div className="pf-label" style={at("28 / 7 / 29 / 8")}>
            약재총량
          </div>
          <div className="pf-cell pf-value" style={at("28 / 8 / 29 / 9")}>
            <span className="pf-calc" aria-label="약재총량 g">
              {preview?.total_herb_g ?? ""}
            </span>
          </div>
          <div className="pf-unit" style={at("28 / 9 / 29 / 10")}>
            g
          </div>
          <div className="pf-label" style={at("30 / 7 / 31 / 8")}>
            총물량
          </div>
          {liquid(0, 30, "총물량 첫 줄 cc", auto1)}
          {liquid2Enabled ? liquid(1, 31, "총물량 둘째 줄 cc", auto2) : null}
          {number("don_to_gram", "1돈 g", 34, "g", "환산 1돈 =")}

          {/* 35행 — 결제 */}
          <div className="pf-label pf-label-lg pf-align-center" style={at("35 / 1 / 36 / 2")}>
            결제일 :
          </div>
          <label className="pf-label pf-label-lg pf-align-right pf-paydate" style={at("35 / 2 / 36 / 4")}>
            {/* 날짜 칸의 값(yyyy-mm-dd)에서 월·일 글자만 잘라 보인다. 종이의 표기는 발행이 만든다 */}
            <span aria-hidden="true" className="pf-paydate-text">
              {payDate ? `${payDate.slice(5, 7).replace(/^0/, "")}월  ${payDate.slice(8, 10).replace(/^0/, "")}일` : "월        일"}
            </span>
            {/* 결제 정보 인쇄를 끈 동안 종이에 나갈 서식의 빈 틀 — 화면에서는 숨고 인쇄에서 위 글자와 자리를 바꾼다 */}
            {paymentPrint ? null : (
              <span aria-hidden="true" className="pf-paydate-blank">
                {"월        일"}
              </span>
            )}
            <input
              type="date"
              aria-label="결제일"
              value={payDate}
              onChange={(event) => dispatch({ type: "field", field: "payment_date", value: event.target.value })}
              onClick={(event) => event.currentTarget.showPicker?.()}
            />
          </label>
          <div className="pf-label pf-label-lg pf-align-center" style={at("35 / 5 / 36 / 6")}>
            결제:{" "}
          </div>
          <div className="pf-cell" style={at("35 / 6 / 36 / 8")}>
            <input
              className="pf-input pf-input-pay"
              type="text"
              aria-label="금액"
              autoComplete="off"
              data-nav="35,35,6"
              data-field="payment_amount"
              value={draft.payment_amount}
              onChange={(event) => dispatch({ type: "field", field: "payment_amount", value: event.target.value })}
              onBlur={() => onLeave("payment_amount")}
            />
          </div>
          <button
            type="button"
            className="pf-label pf-method"
            style={at("35 / 8 / 36 / 10")}
            data-picked={draft.payment_method ?? undefined}
            aria-label={`결제수단: ${draft.payment_method === "cash" ? "현금" : draft.payment_method === "card" ? "카드" : "현금 / 카드"} (누르면 바뀜)`}
            onClick={() => dispatch({ type: "cyclePayment" })}
          >
            <span data-on={draft.payment_method === "cash" || undefined}>현금</span>
            <span> / </span>
            <span data-on={draft.payment_method === "card" || undefined}>카드</span>
          </button>
        </div>
      </div>

      {/* 지면 아래(종이 밖) — 약종, 총물량 직접 입력 */}
      <div className="pf-kind">
        <label htmlFor={kindId}>약종</label>
        <select
          id={kindId}
          className="pf-kind-select"
          value={draft.medicine_kind_slot === null ? "" : String(draft.medicine_kind_slot)}
          onChange={(event) =>
            dispatch({ type: "kind", kind: kinds.find((kind) => String(kind.slot) === event.target.value) ?? null })
          }
        >
          <option value="">고르지 않음</option>
          {/* 설정에서 지운 약종으로 저장된 처방 — 목록에 없는 번호라 빈 선택처럼 보이지 않게 자리를 둔다. 다시 고를 수는 없다. */}
          {draft.medicine_kind_slot !== null && !kinds.some((kind) => kind.slot === draft.medicine_kind_slot) ? (
            <option value={String(draft.medicine_kind_slot)} disabled>
              지운 약종 — 다시 고르세요
            </option>
          ) : null}
          {kinds.map((kind) => (
            <option key={kind.slot} value={String(kind.slot)}>
              {kind.name}
            </option>
          ))}
        </select>
        {kinds.length === 0 ? <span className="pf-kind-note">설정에서 약종을 채우면 여기서 고를 수 있습니다.</span> : null}
        <span className="pf-kind-spacer" />
        {manual ? (
          <>
            <span className="pf-kind-note">
              자동 계산이라면 {auto1 || "—"}
              {liquid2Enabled ? ` / ${auto2 || "—"}` : null}
            </span>
            <button type="button" className="pf-kind-btn" onClick={() => dispatch({ type: "toAuto" })}>
              자동으로 되돌리기
            </button>
          </>
        ) : (
          <button type="button" className="pf-kind-btn" disabled={switching} onClick={onManual}>
            총물량 직접 입력
          </button>
        )}
      </div>
      {/* 안내·계산 경고·미발행 표시 — 지면 아래(종이 밖)에 놓여 어떤 줄도 가리지 않는다. 인쇄에서는 숨는다. */}
      <div className="pf-notices">
        {nameError ? <p role="alert">{nameError}</p> : null}
        {hint ? <p role="status">{hint}</p> : null}
        {warnings.length > 0 ? (
          <div role="status" aria-label="계산 경고" className="pf-warnings">
            {warnings.map((warning, index) => (
              <div key={index}>{warning}</div>
            ))}
          </div>
        ) : null}
        {unexported ? <p className="pf-export-badge">아직 발행 안 됨</p> : null}
      </div>
    </form>
  );
}
