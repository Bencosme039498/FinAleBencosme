import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { TradeBar } from "./TradeBar";
import { ApiError } from "@/lib/api";

describe("TradeBar", () => {
  it("submits buy and sell with parsed quantity", async () => {
    const onTrade = vi.fn().mockResolvedValue({ id: "1", ticker: "AAPL", side: "buy", quantity: 2.5, price: 190, executed_at: "" });
    render(<TradeBar selected={null} onTrade={onTrade} />);
    await userEvent.type(screen.getByTestId("trade-ticker"), "aapl");
    await userEvent.type(screen.getByTestId("trade-quantity"), "2.5");
    await userEvent.click(screen.getByTestId("trade-buy"));
    expect(onTrade).toHaveBeenCalledWith("AAPL", 2.5, "buy");
    expect(await screen.findByTestId("trade-success")).toHaveTextContent("Bought 2.5 AAPL @ 190.00");
    await userEvent.click(screen.getByTestId("trade-sell"));
    expect(onTrade).toHaveBeenLastCalledWith("AAPL", 2.5, "sell");
  });

  it("prefills the selected ticker", () => {
    render(<TradeBar selected="NVDA" onTrade={vi.fn()} />);
    expect(screen.getByTestId("trade-ticker")).toHaveValue("NVDA");
  });

  it("shows API error messages", async () => {
    const onTrade = vi.fn().mockRejectedValue(new ApiError(400, "insufficient_cash", "Need $1,905.20, have $1,200.00"));
    render(<TradeBar selected="AAPL" onTrade={onTrade} />);
    await userEvent.type(screen.getByTestId("trade-quantity"), "10");
    await userEvent.click(screen.getByTestId("trade-buy"));
    expect(await screen.findByTestId("trade-error")).toHaveTextContent("Need $1,905.20, have $1,200.00");
  });

  it("validates quantity client-side", async () => {
    const onTrade = vi.fn();
    render(<TradeBar selected="AAPL" onTrade={onTrade} />);
    await userEvent.click(screen.getByTestId("trade-sell"));
    expect(onTrade).not.toHaveBeenCalled();
    expect(screen.getByTestId("trade-error")).toHaveTextContent("quantity");
  });
});
