import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Watchlist } from "./Watchlist";
import { ApiError } from "@/lib/api";
import type { PriceUpdate, WatchlistEntry } from "@/lib/types";

const entries: WatchlistEntry[] = [
  { ticker: "AAPL", price: 190, session_open: 189, daily_change_percent: 0.5, added_at: "" },
  { ticker: "TSLA", price: null, session_open: null, daily_change_percent: null, added_at: "" },
];

const live: PriceUpdate = {
  ticker: "AAPL",
  price: 191.25,
  previous_price: 191,
  session_open: 189,
  timestamp: 1000,
  change: 0.25,
  change_percent: 0.13,
  daily_change: 2.25,
  daily_change_percent: 1.19,
  direction: "up",
};

function setup(overrides: Partial<React.ComponentProps<typeof Watchlist>> = {}) {
  const props: React.ComponentProps<typeof Watchlist> = {
    entries,
    prices: { AAPL: live },
    history: {
      AAPL: [
        { time: 1, value: 190 },
        { time: 2, value: 191 },
        { time: 3, value: 191.25 },
      ],
    },
    selected: "AAPL",
    onSelect: vi.fn(),
    onAdd: vi.fn().mockResolvedValue(undefined),
    onRemove: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  };
  render(<Watchlist {...props} />);
  return props;
}

describe("Watchlist", () => {
  it("renders rows with live prices, daily change and sparkline", () => {
    setup();
    expect(screen.getByTestId("watchlist-row-AAPL")).toBeInTheDocument();
    expect(screen.getByTestId("price-AAPL")).toHaveTextContent("191.25");
    expect(screen.getByTestId("change-AAPL")).toHaveTextContent("+1.19%");
    expect(screen.getByTestId("sparkline-AAPL")).toHaveAttribute("data-points", "3");
    expect(screen.getByTestId("sparkline-AAPL").querySelector("polyline")).not.toBeNull();
    // no price yet -> placeholders
    expect(screen.getByTestId("price-TSLA")).toHaveTextContent("—");
    expect(screen.getByTestId("change-TSLA")).toHaveTextContent("—");
  });

  it("selects a ticker on row click", () => {
    const props = setup();
    fireEvent.click(screen.getByTestId("watchlist-row-TSLA"));
    expect(props.onSelect).toHaveBeenCalledWith("TSLA");
  });

  it("adds a ticker (uppercased) and clears the input", async () => {
    const props = setup();
    const input = screen.getByTestId("watchlist-input");
    await userEvent.type(input, " pypl ");
    await userEvent.click(screen.getByTestId("watchlist-add"));
    expect(props.onAdd).toHaveBeenCalledWith("PYPL");
    await waitFor(() => expect(input).toHaveValue(""));
  });

  it("shows the API error message when adding fails", async () => {
    setup({ onAdd: vi.fn().mockRejectedValue(new ApiError(409, "already_exists", "AAPL is already on the watchlist")) });
    await userEvent.type(screen.getByTestId("watchlist-input"), "AAPL");
    await userEvent.click(screen.getByTestId("watchlist-add"));
    expect(await screen.findByTestId("watchlist-error")).toHaveTextContent("already on the watchlist");
  });

  it("removes a ticker without selecting it", async () => {
    const props = setup();
    await userEvent.click(screen.getByTestId("remove-TSLA"));
    expect(props.onRemove).toHaveBeenCalledWith("TSLA");
    expect(props.onSelect).not.toHaveBeenCalled();
  });
});
