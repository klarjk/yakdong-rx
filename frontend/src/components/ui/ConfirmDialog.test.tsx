import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ConfirmDialog } from "./ConfirmDialog";

function renderDialog(busy: boolean) {
  const onCancel = vi.fn();
  render(
    <ConfirmDialog
      open
      title="환자 확인"
      cancelLabel="돌아가기"
      confirmLabel="확정"
      onCancel={onCancel}
      onConfirm={() => {}}
      busy={busy}
    >
      본문
    </ConfirmDialog>,
  );
  return onCancel;
}

describe("ConfirmDialog", () => {
  it("요청이 돌지 않을 때는 Esc가 닫기와 같다", async () => {
    const onCancel = renderDialog(false);

    await userEvent.keyboard("{Escape}");

    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("요청이 도는 중에는 Esc로 닫히지 않는다", async () => {
    const onCancel = renderDialog(true);
    expect(await screen.findByRole("dialog")).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");

    expect(onCancel).not.toHaveBeenCalled();
  });
});
