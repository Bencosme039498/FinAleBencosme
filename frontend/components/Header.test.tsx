import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Header } from "./Header";

describe("Header", () => {
  it("shows total value, cash and connection status", () => {
    render(<Header totalValue={10007.4} cash={8095} unrealizedPnl={7.4} status="connected" />);
    expect(screen.getByTestId("total-value")).toHaveTextContent("$10,007.40");
    expect(screen.getByTestId("cash-balance")).toHaveTextContent("$8,095.00");
    expect(screen.getByTestId("connection-status")).toHaveAttribute("data-status", "connected");
  });

  it.each(["reconnecting", "disconnected"] as const)("exposes %s status", (status) => {
    render(<Header totalValue={null} cash={null} unrealizedPnl={null} status={status} />);
    expect(screen.getByTestId("connection-status")).toHaveAttribute("data-status", status);
    expect(screen.getByTestId("total-value")).toHaveTextContent("—");
  });
});
