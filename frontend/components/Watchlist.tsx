"use client";

import { useState } from "react";
import { PriceCell } from "./PriceCell";
import { Sparkline } from "./Sparkline";
import { formatPercent, pnlClass } from "@/lib/format";
import type { PriceMap, PricePoint, WatchlistEntry } from "@/lib/types";

interface Props {
  entries: WatchlistEntry[];
  prices: PriceMap;
  history: Record<string, readonly PricePoint[]>;
  selected: string | null;
  onSelect: (ticker: string) => void;
  onAdd: (ticker: string) => Promise<void>;
  onRemove: (ticker: string) => Promise<void>;
}

export function Watchlist({ entries, prices, history, selected, onSelect, onAdd, onRemove }: Props) {
  const [input, setInput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const ticker = input.trim().toUpperCase();
    if (!ticker) return;
    setBusy(true);
    setError(null);
    try {
      await onAdd(ticker);
      setInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (ticker: string) => {
    setError(null);
    try {
      await onRemove(ticker);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <section className="panel flex flex-col h-full" aria-label="Watchlist">
      <div className="flex items-center justify-between px-3 h-8 border-b border-line shrink-0">
        <h2 className="panel-title">Watchlist</h2>
        <span className="panel-title text-dim">{entries.length}</span>
      </div>

      <div className="grid grid-cols-[1fr_auto_auto_auto_16px] gap-x-2 px-3 py-1 panel-title text-[9.5px] text-dim border-b border-line">
        <span>Sym</span>
        <span className="text-right">Last</span>
        <span className="text-right w-16">Day</span>
        <span className="w-20" />
        <span />
      </div>

      <ul className="flex-1 overflow-y-auto">
        {entries.map((entry) => {
          const live = prices[entry.ticker];
          const price = live?.price ?? entry.price;
          const dayPct = live?.daily_change_percent ?? entry.daily_change_percent;
          const isSel = entry.ticker === selected;
          const color = (dayPct ?? 0) >= 0 ? "var(--color-up)" : "var(--color-down)";
          return (
            <li
              key={entry.ticker}
              data-testid={`watchlist-row-${entry.ticker}`}
              onClick={() => onSelect(entry.ticker)}
              className={`group grid grid-cols-[1fr_auto_auto_auto_16px] items-center gap-x-2 px-3 py-1.5 cursor-pointer border-l-2 border-b border-b-line/60 ${
                isSel ? "border-l-accent bg-panel-2" : "border-l-transparent hover:bg-panel-2/60"
              }`}
            >
              <span className={`num font-semibold ${isSel ? "text-accent" : "text-fg"}`}>{entry.ticker}</span>
              <PriceCell price={price} testId={`price-${entry.ticker}`} className="text-right text-fg" />
              <span className={`num text-right w-16 ${pnlClass(dayPct)}`} data-testid={`change-${entry.ticker}`}>
                {formatPercent(dayPct)}
              </span>
              <Sparkline
                points={history[entry.ticker] ?? []}
                color={color}
                testId={`sparkline-${entry.ticker}`}
              />
              <button
                type="button"
                data-testid={`remove-${entry.ticker}`}
                aria-label={`Remove ${entry.ticker}`}
                title={`Remove ${entry.ticker}`}
                onClick={(e) => {
                  e.stopPropagation();
                  void remove(entry.ticker);
                }}
                className="text-dim hover:text-down opacity-40 group-hover:opacity-100 focus:opacity-100 leading-none"
              >
                ×
              </button>
            </li>
          );
        })}
        {entries.length === 0 && <li className="px-3 py-4 text-muted">No tickers. Add one below.</li>}
      </ul>

      <form onSubmit={submit} className="border-t border-line p-2 flex gap-2 shrink-0">
        <input
          data-testid="watchlist-input"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Add ticker…"
          aria-label="Ticker to add"
          maxLength={10}
          className="num flex-1 min-w-0 bg-bg border border-line rounded px-2 py-1 uppercase placeholder:normal-case placeholder:text-dim focus:outline-none focus:border-blue"
        />
        <button
          type="submit"
          data-testid="watchlist-add"
          disabled={busy || !input.trim()}
          className="px-3 py-1 rounded bg-blue/90 hover:bg-blue text-white font-medium disabled:opacity-40"
        >
          Add
        </button>
      </form>
      {error && (
        <p data-testid="watchlist-error" role="alert" className="px-3 pb-2 text-down text-xs">
          {error}
        </p>
      )}
    </section>
  );
}
