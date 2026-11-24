import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ListRow, RowAction } from "./ListRow";

describe("ListRow", () => {
  it("줄을 누르면 onClick이 불리고, 지우기 단추는 Tab 순서 밖이며 줄 누름과 따로 돈다", () => {
    // Arrange
    const onPick = vi.fn();
    const onDelete = vi.fn();
    render(
      <ListRow lead="2026.01.02" onClick={onPick} action={<RowAction onClick={onDelete}>삭제</RowAction>}>
        가짜처방
      </ListRow>,
    );

    // Act
    fireEvent.click(screen.getByRole("button", { name: /가짜처방/ }));
    fireEvent.click(screen.getByRole("button", { name: "삭제" }));

    // Assert
    expect(onPick).toHaveBeenCalledTimes(1);
    expect(onDelete).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "삭제" })).toHaveAttribute("tabindex", "-1");
    expect(screen.getByRole("button", { name: /가짜처방/ })).not.toHaveAttribute("tabindex");
  });

  it("고를 수 없는 줄은 눌러도 onClick이 불리지 않는다", () => {
    const onPick = vi.fn();
    render(
      <ListRow disabled onClick={onPick}>
        가짜처방
      </ListRow>,
    );

    fireEvent.click(screen.getByRole("button", { name: "가짜처방" }));

    expect(onPick).not.toHaveBeenCalled();
  });
});
