"use client";

import { useEffect, useState } from "react";
import { formatPrice, formatQty } from "@/lib/format";
import type { Trade } from "@/lib/types";

interface Props {
  /** Ticker to prefill when the user selects one elsewhere. */
  selected: string | null;
  onTrade: (ticker: string, quantity: number, side: "buy" | "sell") => Promise<Trade>;
}

export function TradeBar({ selected, onTrade }: Props) {
  const [ticker, setTicker] = useState(selected ?? "");
  const [qty, setQty] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    if (selected) setTicker(selected);
  }, [selected]);

  const submit = async (side: "buy" | "sell") => {
    const t = ticker.trim().toUpperCase();
    const q = Number(qty);
    if (!t) {
      setResult({ ok: false, text: "Enter a ticker." });
      return;
    }
    if (!qty.trim() || !Number.isFinite(q) || q <= 0) {
      setResult({ ok: false, text: "Enter a quantity greater than 0." });
      return;
    }
    setBusy(true);
    setResult(null);
    try {
      const trade = await onTrade(t, q, side);
      setResult({
        ok: true,
        text: `${trade.side === "buy" ? "Bought" : "Sold"} ${formatQty(trade.quantity)} ${trade.ticker} @ ${formatPrice(trade.price)}`,
      });
    } catch (err) {
      setResult({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      onSubmit={(e) => {
        // No implicit submit: Enter must never place an order by accident.
        e.preventDefault();
      }}
      className="flex flex-wrap items-center gap-2 px-3 py-2"
      aria-label="Trade"
    >
      <span className="panel-title mr-1">Order</span>
      <input
        data-testid="trade-ticker"
        value={ticker}
        onChange={(e) => setTicker(e.target.value)}
        placeholder="Ticker"
        aria-label="Ticker"
        maxLength={10}
        className="num w-24 bg-bg border border-line rounded px-2 py-1 uppercase placeholder:normal-case placeholder:text-dim focus:outline-none focus:border-blue"
      />
      <input
        data-testid="trade-quantity"
        value={qty}
        onChange={(e) => setQty(e.target.value)}
        placeholder="Qty"
        aria-label="Quantity"
        inputMode="decimal"
        type="number"
        min="0"
        step="any"
        className="num w-24 bg-bg border border-line rounded px-2 py-1 placeholder:text-dim focus:outline-none focus:border-blue [appearance:textfield]"
      />
      <button
        type="button"
        data-testid="trade-buy"
        disabled={busy}
        onClick={() => void submit("buy")}
        className="px-4 py-1 rounded bg-purple hover:bg-purple-hi text-white font-semibold tracking-wide disabled:opacity-50"
      >
        BUY
      </button>
      <button
        type="button"
        data-testid="trade-sell"
        disabled={busy}
        onClick={() => void submit("sell")}
        className="px-4 py-1 rounded border border-purple text-fg hover:bg-purple/30 font-semibold tracking-wide disabled:opacity-50"
      >
        SELL
      </button>
      <span className="text-dim text-[11px] hidden lg:inline">Market order · instant fill</span>
      {result && (
        <span
          data-testid={result.ok ? "trade-success" : "trade-error"}
          role={result.ok ? "status" : "alert"}
          className={`ml-auto text-xs num ${result.ok ? "text-up" : "text-down"}`}
        >
          {result.text}
        </span>
      )}
    </form>
  );
}
