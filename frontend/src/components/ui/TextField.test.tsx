import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { TextField } from "./TextField";

describe("TextField", () => {
  it("이름표만 주면 그 이름표가 칸 이름이 된다", () => {
    render(<TextField label="처방명" value="" onChange={() => {}} />);

    expect(screen.getByRole("textbox", { name: "처방명" })).toBeInTheDocument();
  });

  it("aria-label을 주면 보이는 짧은 이름표 대신 그 이름이 칸 이름이 된다", () => {
    // 설정 화면의 첫째·둘째 줄 「계수」, 약종 다섯 칸의 「첩수」처럼 보이는 이름표가 겹치는 칸
    render(
      <>
        <TextField label="계수" aria-label="첫째 줄 계수" value="" onChange={() => {}} />
        <TextField label="계수" aria-label="둘째 줄 계수" value="" onChange={() => {}} />
      </>,
    );

    expect(screen.getByRole("textbox", { name: "첫째 줄 계수" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "둘째 줄 계수" })).toBeInTheDocument();
  });

  describe("calendar", () => {
    it("숨긴 날짜 칸에서 고른 값이 yyyy-mm-dd 그대로 onChange로 가고 단추 이름에 이름표가 들어간다", () => {
      const onChange = vi.fn();
      const { container } = render(<TextField label="처방일" value="" onChange={onChange} calendar />);

      fireEvent.change(container.querySelector('input[type="date"]')!, { target: { value: "2026-10-05" } });

      expect(onChange).toHaveBeenCalledWith("2026-10-05");
      expect(screen.getByRole("button", { name: "처방일 달력에서 고르기" })).toBeInTheDocument();
    });

    it("값이 yyyy-mm-dd 꼴이 아니면 날짜 칸은 비우고 글 칸 값은 그대로 둔다", () => {
      const { container } = render(<TextField label="처방일" value="2026.10.4" onChange={() => {}} calendar />);

      expect(container.querySelector('input[type="date"]')).toHaveValue("");
      expect(screen.getByRole("textbox", { name: "처방일" })).toHaveValue("2026.10.4");
    });

    it("값이 yyyy-mm-dd 꼴이면 날짜 칸도 그 값을 받는다", () => {
      const { container } = render(<TextField label="처방일" value="2026-10-04" onChange={() => {}} calendar />);

      expect(container.querySelector('input[type="date"]')).toHaveValue("2026-10-04");
    });

    it("calendar를 끄면 단추와 날짜 칸이 없다", () => {
      const { container } = render(<TextField label="처방일" value="2026-10-04" onChange={() => {}} />);

      expect(screen.queryByRole("button")).not.toBeInTheDocument();
      expect(container.querySelector('input[type="date"]')).toBeNull();
    });
  });
});
