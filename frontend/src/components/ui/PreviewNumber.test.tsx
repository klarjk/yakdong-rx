import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PENDING_DELAY_MS, PreviewNumber } from "./PreviewNumber";

afterEach(() => {
  vi.useRealTimers();
});

describe("PreviewNumber", () => {
  it("값이 null이면 줄표만 보인다", () => {
    render(<PreviewNumber value={null} unit="g" />);

    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByText(/≈/)).not.toBeInTheDocument();
  });

  it("값이 있으면 '≈ 값 단위' 꼴로 보인다", () => {
    render(<PreviewNumber value="12" unit="g" />);

    expect(screen.getByText("≈ 12 g")).toBeInTheDocument();
  });

  it("값 문자열을 반올림하지 않고 그대로 보인다", () => {
    render(<PreviewNumber value="3.75" unit="g" />);

    expect(screen.getByText("≈ 3.75 g")).toBeInTheDocument();
    expect(screen.queryByText(/3\.8/)).not.toBeInTheDocument();
  });

  it("값이 '0'이어도 줄표가 아니라 값으로 보인다", () => {
    render(<PreviewNumber value="0" />);

    expect(screen.getByText("≈ 0")).toBeInTheDocument();
  });

  it("pending이 150ms 안에 풀리면 data-pending이 붙지 않는다", () => {
    vi.useFakeTimers();
    const { rerender } = render(<PreviewNumber value="5" pending />);

    act(() => {
      vi.advanceTimersByTime(PENDING_DELAY_MS - 1);
    });
    rerender(<PreviewNumber value="5" pending={false} />);
    act(() => {
      vi.advanceTimersByTime(PENDING_DELAY_MS * 2);
    });

    expect(screen.getByText("≈ 5")).not.toHaveAttribute("data-pending");
  });

  it("pending이 150ms를 넘기면 data-pending이 붙고 풀리면 사라진다", () => {
    vi.useFakeTimers();
    const { rerender } = render(<PreviewNumber value="5" pending />);
    expect(screen.getByText("≈ 5")).not.toHaveAttribute("data-pending");

    act(() => {
      vi.advanceTimersByTime(PENDING_DELAY_MS);
    });
    expect(screen.getByText("≈ 5")).toHaveAttribute("data-pending", "true");

    rerender(<PreviewNumber value="5" pending={false} />);
    expect(screen.getByText("≈ 5")).not.toHaveAttribute("data-pending");
  });
});
