import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Heatmap } from "./Heatmap";
import type { Position } from "@/lib/types";

const pos = (ticker: string, mv: number, pnl: number): Position => ({
  ticker,
  quantity: 1,
  avg_cost: mv - pnl,
  current_price: mv,
  market_value: mv,
  unrealized_pnl: pnl,
  unrealized_pnl_percent: (pnl / (mv - pnl)) * 100,
});

describe("Heatmap", () => {
  it("renders one cell per position colored by P&L sign", () => {
    // jsdom has no layout; give the container a size.
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(300);
    vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(150);
    render(<Heatmap positions={[pos("AAPL", 2000, 100), pos("TSLA", 1000, -50)]} />);
    const aapl = screen.getByTestId("heatmap-cell-AAPL");
    const tsla = screen.getByTestId("heatmap-cell-TSLA");
    expect(aapl).toHaveAttribute("data-pnl", "positive");
    expect(tsla).toHaveAttribute("data-pnl", "negative");
    // AAPL is twice TSLA's value -> twice the area
    const area = (el: HTMLElement) => parseFloat(el.style.width) * parseFloat(el.style.height);
    expect(area(aapl) / area(tsla)).toBeCloseTo(2, 5);
    vi.restoreAllMocks();
  });

  it("shows an empty state", () => {
    render(<Heatmap positions={[]} />);
    expect(screen.getByText(/No positions yet/)).toBeInTheDocument();
  });
});
