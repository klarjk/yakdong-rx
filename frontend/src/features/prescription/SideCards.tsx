// 처방전 오른쪽 묶음 — 사양서 3-1. 약종 카드 · 총물량 카드(2-8) · 복용주의·참고 카드 · 메모 줄 · 결제 줄.
import { useRef, useState, type Dispatch } from "react";

import type { components } from "@/api/schema";
import {
  Button,
  Card,
  CycleButton,
  ManualBadge,
  OptionGroup,
  PreviewNumber,
  TagGroup,
  TagToggle,
  TextField,
} from "@/components/ui";
import type { PrescriptionDraft } from "@/contracts/formula";

import type { Action, KindOption } from "./draft";
import type { PreviewOut } from "./usePreview";

type TagOption = components["schemas"]["TagOption"];

const PAYMENT_TEXT = { cash: "현금", card: "카드" } as const;

export function KindCard({
  draft,
  kinds,
  dispatch,
}: {
  draft: PrescriptionDraft;
  kinds: ReadonlyArray<KindOption>;
  dispatch: Dispatch<Action>;
}) {
  const field = (key: "chub_count" | "dose_cc" | "po_count" | "don_to_gram", label: string) => (
    <TextField
      label={label}
      numeric
      value={draft[key]}
      onChange={(value) => dispatch({ type: "field", field: key, value })}
      className="min-w-0 flex-1"
    />
  );
  return (
    <Card title="약종">
      {kinds.length > 0 ? (
        <OptionGroup
          label="약종"
          options={kinds.map((kind) => ({ value: String(kind.slot), label: kind.name }))}
          value={draft.medicine_kind_slot === null ? null : String(draft.medicine_kind_slot)}
          onChange={(value) => {
            const kind = kinds.find((k) => String(k.slot) === value);
            if (kind) dispatch({ type: "kind", kind });
          }}
        />
      ) : (
        <p className="m-0 text-small text-muted">설정에서 약종을 채우면 여기서 고를 수 있습니다.</p>
      )}
      <div className="mt-3 flex gap-2">
        {field("chub_count", "첩수")}
        {field("dose_cc", "용량 cc")}
        {field("po_count", "포수")}
        {field("don_to_gram", "1돈 g")}
      </div>
    </Card>
  );
}

export function LiquidCard({
  draft,
  preview,
  pending,
  switching,
  notice,
  liquid2Enabled,
  onManual,
  dispatch,
}: {
  draft: PrescriptionDraft;
  preview: PreviewOut | null;
  pending: boolean;
  switching: boolean;
  /** 직접 입력으로 바꿨는데 계산할 수 없어 빈 칸이 된 사유. */
  notice: string | null;
  /** 설정의 둘째 식 사용. 끄면 둘째 줄을 값·단위째 숨긴다(값은 편집 상태에 그대로 둔다). */
  liquid2Enabled: boolean;
  onManual: () => void;
  dispatch: Dispatch<Action>;
}) {
  const manual = draft.liquid_source === "manual";
  const line1 = preview?.total_liquid_cc_1 || null;
  const line2 = preview?.total_liquid_cc_2 || null;
  return (
    <Card
      title="총물량"
      aside={
        manual ? (
          <ManualBadge />
        ) : (
          <Button variant="soft" onClick={onManual} disabled={switching}>
            직접 입력
          </Button>
        )
      }
    >
      {manual ? (
        <div className="flex flex-col gap-2">
          <div className="flex gap-2">
            <TextField
              label="총물량 첫 줄 cc"
              numeric
              manual
              value={draft.liquid_manual[0]}
              onChange={(value) => dispatch({ type: "manualValue", line: 0, value })}
              className="min-w-0 flex-1"
            />
            {liquid2Enabled ? (
              <TextField
                label="총물량 둘째 줄 cc"
                numeric
                manual
                value={draft.liquid_manual[1]}
                onChange={(value) => dispatch({ type: "manualValue", line: 1, value })}
                className="min-w-0 flex-1"
              />
            ) : null}
          </div>
          {notice ? <p className="m-0 text-small font-bold text-manual-ink">{notice}</p> : null}
          <div className="flex items-center justify-between gap-3">
            <span className="text-small text-muted">
              자동 계산이라면 {line1 ? `≈ ${line1}` : "—"}
              {liquid2Enabled ? ` / ${line2 ? `≈ ${line2}` : "—"}` : null}
            </span>
            <Button variant="soft" onClick={() => dispatch({ type: "toAuto" })}>
              자동으로 되돌리기
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-1">
          <PreviewNumber value={line1} unit="cc" pending={pending} emphasis="title" />
          {liquid2Enabled ? (
            <PreviewNumber value={line2} unit="cc" pending={pending} emphasis="title" />
          ) : null}
        </div>
      )}
    </Card>
  );
}

export function TagsCard({
  draft,
  cautionItems,
  referenceItems,
  dispatch,
}: {
  draft: PrescriptionDraft;
  cautionItems: ReadonlyArray<TagOption>;
  referenceItems: ReadonlyArray<TagOption>;
  dispatch: Dispatch<Action>;
}) {
  const tags = (group: "caution_tags" | "reference_tags", items: ReadonlyArray<TagOption>) =>
    items.map((item) => (
      <TagToggle
        key={item.key}
        pressed={draft[group].includes(item.key)}
        onChange={(on) => dispatch({ type: "tag", group, key: item.key, on })}
      >
        {item.label}
      </TagToggle>
    ));
  return (
    <Card title="복용주의 · 참고">
      <TagGroup>
        {tags("caution_tags", cautionItems)}
        {tags("reference_tags", referenceItems)}
      </TagGroup>
    </Card>
  );
}

export function MemoRow({ draft, dispatch }: { draft: PrescriptionDraft; dispatch: Dispatch<Action> }) {
  // 값이 하나라도 있으면 펼친 채로 연다(사양서 3-1).
  const [open, setOpen] = useState(Boolean(draft.reference || draft.etc_caution || draft.memo));
  // 참고는 복용주의·참고 카드의 단추로만 넣는다. 예전에 손으로 친 참고 글이 남은 처방만
  // 지울 수 있게 칸을 보인다 — 숨기면 보이지 않는 글이 그대로 인쇄된다. 지우는 도중 칸이
  // 사라지지 않게 펼침 상태처럼 처음 열 때 한 번만 정한다.
  const [legacyReference] = useState(draft.reference !== "");
  const field = (key: "reference" | "etc_caution" | "memo", label: string) => (
    <TextField
      label={label}
      value={draft[key]}
      onChange={(value) => dispatch({ type: "field", field: key, value })}
    />
  );
  return (
    <div className="flex flex-col gap-2">
      <Button variant="soft" aria-expanded={open} onClick={() => setOpen(!open)} className="self-start">
        {open ? "▾" : "▸"} 메모·기타주의
      </Button>
      {open ? (
        <div className="flex flex-col gap-2">
          {legacyReference ? field("reference", "참고(예전 입력)") : null}
          {field("etc_caution", "기타주의")}
          {field("memo", "메모")}
        </div>
      ) : null}
    </div>
  );
}

export function PaymentRow({ draft, dispatch }: { draft: PrescriptionDraft; dispatch: Dispatch<Action> }) {
  // 달력은 단추 자리에 겹친 날짜 칸이 띄운다. 고른 값은 브라우저가 주는 yyyy-mm-dd 그대로 넣는다.
  const picker = useRef<HTMLInputElement>(null);
  return (
    <div className="flex items-end gap-2">
      <TextField
        label="결제일"
        value={draft.payment_date}
        placeholder="yyyy-mm-dd"
        onChange={(value) => dispatch({ type: "field", field: "payment_date", value })}
        className="w-40"
      />
      <span className="relative shrink-0">
        <Button variant="icon" aria-label="결제일 달력에서 고르기" onClick={() => picker.current?.showPicker?.()}>
          📅
        </Button>
        <input
          ref={picker}
          type="date"
          tabIndex={-1}
          aria-hidden
          value={draft.payment_date}
          onChange={(event) => dispatch({ type: "field", field: "payment_date", value: event.target.value })}
          className="pointer-events-none absolute inset-0 opacity-0"
        />
      </span>
      <TextField
        label="금액"
        numeric
        value={draft.payment_amount}
        onChange={(value) => dispatch({ type: "field", field: "payment_amount", value })}
        className="min-w-0 flex-1"
      />
      <CycleButton
        label="결제수단"
        value={draft.payment_method === null ? null : PAYMENT_TEXT[draft.payment_method]}
        placeholder="현금 / 카드"
        onCycle={() => dispatch({ type: "cyclePayment" })}
        className="shrink-0 whitespace-nowrap"
      />
    </div>
  );
}
