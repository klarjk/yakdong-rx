// 처방전 오른쪽 묶음 — 결제일 달력 고르기, 메모 줄의 예전 참고 칸.
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { PrescriptionDraft } from "@/contracts/formula";

import type { Action } from "./draft";
import { MemoRow, PaymentRow } from "./SideCards";

const BASE = {
  pres_date: "2026.10.4",
  formula_name: "",
  formula_source: "",
  medicine_kind_slot: null,
  chub_count: "",
  dose_cc: "",
  po_count: "",
  don_to_gram: "4",
  items: [],
  liquid_source: "auto",
  total_liquid_cc: "",
  total_liquid2_cc: "",
  caution_tags: [],
  reference_tags: [],
  reference: "",
  etc_caution: "",
  memo: "",
  payment_amount: "",
  payment_date: "",
  payment_method: null,
} as unknown as PrescriptionDraft;

describe("PaymentRow 결제일 달력", () => {
  it("숨긴 날짜 칸에서 고른 값이 결제일 필드 변경으로 전달된다", () => {
    const dispatch = vi.fn();
    const { container } = render(<PaymentRow draft={BASE} dispatch={dispatch} />);

    const picker = container.querySelector<HTMLInputElement>("input[type=date]");
    expect(picker).not.toBeNull();
    fireEvent.change(picker!, { target: { value: "2026-10-05" } });

    expect(dispatch).toHaveBeenCalledWith({ type: "field", field: "payment_date", value: "2026-10-05" });
  });

  it("글 칸 안내는 yyyy-mm-dd이고 달력 단추가 있다", () => {
    render(<PaymentRow draft={BASE} dispatch={vi.fn()} />);

    expect(screen.getByPlaceholderText("yyyy-mm-dd")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "결제일 달력에서 고르기" })).toBeInTheDocument();
  });
});

/** 입력이 draft에 반영되는 재렌더를 흉내 낸다. */
function StatefulMemo({ initial }: { initial: PrescriptionDraft }) {
  const [draft, setDraft] = useState(initial);
  const dispatch = (action: Action) => {
    if (action.type === "field") setDraft((d) => ({ ...d, [action.field]: action.value }));
  };
  return <MemoRow draft={draft} dispatch={dispatch} />;
}

describe("MemoRow 참고 칸", () => {
  it("참고가 비어 있으면 펼쳐도 참고 칸이 없다", async () => {
    const user = userEvent.setup();
    render(<StatefulMemo initial={BASE} />);

    await user.click(screen.getByRole("button", { name: /메모·기타주의/ }));

    expect(screen.getByLabelText("기타주의")).toBeInTheDocument();
    expect(screen.getByLabelText("메모")).toBeInTheDocument();
    expect(screen.queryByLabelText(/^참고/)).toBeNull();
  });

  it("예전 참고 글이 있으면 칸이 보이고, 글을 모두 지워도 칸이 남는다", async () => {
    const user = userEvent.setup();
    render(<StatefulMemo initial={{ ...BASE, reference: "예전 글" }} />);

    const box = screen.getByLabelText("참고(예전 입력)");
    expect(box).toHaveValue("예전 글");

    await user.clear(box);

    expect(screen.getByLabelText("참고(예전 입력)")).toHaveValue("");
  });
});
