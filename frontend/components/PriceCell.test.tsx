import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FLASH_HOLD_MS, PriceCell } from "./PriceCell";

describe("PriceCell flash", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("does not flash on first render", () => {
    render(<PriceCell price={100} testId="p" />);
    const el = screen.getByTestId("p");
    expect(el).toHaveTextContent("100.00");
    expect(el.className).not.toMatch(/flash-/);
  });

  it("flashes green on uptick, then clears so the CSS fade runs", () => {
    const { rerender } = render(<PriceCell price={100} testId="p" />);
    rerender(<PriceCell price={101.5} testId="p" />);
    const el = screen.getByTestId("p");
    expect(el).toHaveClass("flash-up");
    expect(el).toHaveAttribute("data-flash", "up");
    expect(el).toHaveTextContent("101.50");
    act(() => {
      vi.advanceTimersByTime(FLASH_HOLD_MS + 1);
    });
    expect(el).not.toHaveClass("flash-up");
    expect(el).toHaveClass("price-cell");
  });

  it("flashes red on downtick", () => {
    const { rerender } = render(<PriceCell price={100} testId="p" />);
    rerender(<PriceCell price={99} testId="p" />);
    expect(screen.getByTestId("p")).toHaveClass("flash-down");
  });

  it("does not flash when the price is unchanged or missing", () => {
    const { rerender } = render(<PriceCell price={null} testId="p" />);
    rerender(<PriceCell price={100} testId="p" />);
    expect(screen.getByTestId("p").className).not.toMatch(/flash-/);
    rerender(<PriceCell price={100} testId="p" />);
    expect(screen.getByTestId("p").className).not.toMatch(/flash-/);
    expect(screen.getByTestId("p")).toHaveTextContent("100.00");
  });
});
