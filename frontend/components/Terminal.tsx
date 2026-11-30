"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { ChatPanel } from "./ChatPanel";
import { Header } from "./Header";
import { Heatmap } from "./Heatmap";
import { PositionsTable } from "./PositionsTable";
import { PriceCell } from "./PriceCell";
import { TimeSeriesChart } from "./TimeSeriesChart";
import { TradeBar } from "./TradeBar";
import { Watchlist } from "./Watchlist";
import { usePriceStream } from "@/hooks/usePriceStream";
import { api } from "@/lib/api";
import { formatPercent, formatSignedUsd, pnlClass } from "@/lib/format";
import { snapshotsToSeries } from "@/lib/series";
import type { Portfolio, Snapshot, WatchlistEntry } from "@/lib/types";
import { computeLiveValuation } from "@/lib/valuation";

const HISTORY_REFRESH_MS = 30_000; // snapshots are recorded every 30s server-side

export function Terminal() {
  const { prices, history, status } = usePriceStream();
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistEntry[]>([]);
  const [snapshots, setSnapshots] = useState<Snapshot[]>([]);
  const [picked, setSelected] = useState<string | null>(null);
  const [chatCollapsed, setChatCollapsed] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);

  const refreshPortfolio = useCallback(async () => {
    try {
      setPortfolio(await api.getPortfolio());
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  const refreshHistory = useCallback(async () => {
    try {
      setSnapshots((await api.getHistory()).snapshots ?? []);
    } catch {
      /* chart keeps last data */
    }
  }, []);

  const refreshWatchlist = useCallback(async () => {
    try {
      const { tickers } = await api.getWatchlist();
      setWatchlist(tickers ?? []);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refreshPortfolio();
    void refreshWatchlist();
    void refreshHistory();
    const t = setInterval(refreshHistory, HISTORY_REFRESH_MS);
    return () => clearInterval(t);
  }, [refreshPortfolio, refreshWatchlist, refreshHistory]);

  const live = useMemo(() => (portfolio ? computeLiveValuation(portfolio, prices) : null), [portfolio, prices]);

  const handleTrade = useCallback(
    async (ticker: string, quantity: number, side: "buy" | "sell") => {
      const res = await api.trade(ticker, quantity, side);
      setPortfolio(res.portfolio);
      void refreshHistory();
      return res.trade;
    },
    [refreshHistory],
  );

  const handleAdd = useCallback(
    async (ticker: string) => {
      const entry = await api.addToWatchlist(ticker);
      setWatchlist((w) => (w.some((e) => e.ticker === entry.ticker) ? w : [...w, entry]));
      setSelected(entry.ticker);
    },
    [],
  );

  const handleRemove = useCallback(async (ticker: string) => {
    await api.removeFromWatchlist(ticker);
    setWatchlist((w) => w.filter((e) => e.ticker !== ticker));
    setSelected((cur) => (cur === ticker ? null : cur));
  }, []);

  const handleChatReply = useCallback(() => {
    void refreshPortfolio();
    void refreshWatchlist();
    void refreshHistory();
  }, [refreshPortfolio, refreshWatchlist, refreshHistory]);

  // Fall back to the first watchlist ticker when nothing (or a removed ticker) is selected.
  const selected = picked ?? watchlist[0]?.ticker ?? null;
  const pnlSeries = useMemo(() => snapshotsToSeries(snapshots), [snapshots]);
  const sel = selected ? prices[selected] : undefined;
  const selEntry = watchlist.find((w) => w.ticker === selected);
  const selPrice = sel?.price ?? selEntry?.price ?? live?.positions.find((p) => p.ticker === selected)?.current_price;
  const selDay = sel?.daily_change_percent ?? selEntry?.daily_change_percent ?? null;
  const selHistory = (selected && history[selected]) || [];

  return (
    <div className="flex h-screen min-h-[640px] flex-col">
      <Header
        totalValue={live?.total_value ?? null}
        cash={live?.cash_balance ?? null}
        unrealizedPnl={live?.unrealized_pnl ?? null}
        status={status}
      />
      {loadError && (
        <div role="alert" className="bg-down/15 border-b border-down/40 px-4 py-1 text-xs text-down">
          Backend unavailable: {loadError}
        </div>
      )}

      <main className="flex-1 min-h-0 flex flex-col lg:flex-row gap-2 p-2 overflow-auto lg:overflow-hidden">
        {/* Left: watchlist */}
        <div className="lg:w-[340px] lg:shrink-0 h-[420px] lg:h-auto">
          <Watchlist
            entries={watchlist}
            prices={prices}
            history={history}
            selected={selected}
            onSelect={setSelected}
            onAdd={handleAdd}
            onRemove={handleRemove}
          />
        </div>

        {/* Center: chart, trade bar, portfolio */}
        <div className="flex-1 min-w-0 min-h-0 flex flex-col gap-2">
          <section className="panel flex flex-col min-h-[260px] flex-[1.25]" aria-label="Price chart">
            <div className="flex items-baseline gap-3 px-3 h-9 border-b border-line shrink-0">
              <h2 className="num text-[15px] font-semibold text-accent" data-testid="chart-ticker">
                {selected ?? "—"}
              </h2>
              <PriceCell price={selPrice} className="text-[15px] text-fg" />
              <span className={`num text-xs ${pnlClass(selDay)}`}>{formatPercent(selDay)}</span>
              <span className="panel-title text-dim ml-auto">since load · 1s</span>
            </div>
            <div className="flex-1 min-h-0 relative">
              {selected && selHistory.length === 0 && (
                <div className="absolute inset-0 flex items-center justify-center text-muted text-xs z-10 pointer-events-none">
                  Waiting for ticks…
                </div>
              )}
              <TimeSeriesChart data={selHistory} seriesKey={selected ?? ""} color="#209dd7" testId="main-chart" />
            </div>
          </section>

          <section className="panel shrink-0" aria-label="Trade">
            <TradeBar selected={selected} onTrade={handleTrade} />
          </section>

          <div className="flex-1 min-h-[220px] grid grid-cols-1 md:grid-cols-2 gap-2">
            <section className="panel flex flex-col min-h-[200px]" aria-label="Portfolio heatmap">
              <div className="flex items-center px-3 h-8 border-b border-line shrink-0">
                <h2 className="panel-title">Allocation · P&amp;L</h2>
              </div>
              <div className="flex-1 min-h-0 p-1">
                <Heatmap positions={live?.positions ?? []} onSelect={setSelected} />
              </div>
            </section>
            <section className="panel flex flex-col min-h-[200px]" aria-label="Portfolio value">
              <div className="flex items-center gap-3 px-3 h-8 border-b border-line shrink-0">
                <h2 className="panel-title">Portfolio Value</h2>
                <span className={`num text-xs ml-auto ${pnlClass(live ? live.total_value - 10000 : null)}`}>
                  {live ? formatSignedUsd(live.total_value - 10000) : ""}
                  <span className="text-dim"> vs $10k</span>
                </span>
              </div>
              <div className="flex-1 min-h-0">
                <TimeSeriesChart data={pnlSeries} seriesKey="pnl" color="#ecad0a" kind="line" testId="pnl-chart" />
              </div>
            </section>
          </div>

          <section className="panel flex flex-col min-h-[140px] max-h-[220px] shrink-0" aria-label="Positions">
            <div className="flex items-center px-3 h-8 border-b border-line shrink-0">
              <h2 className="panel-title">Positions</h2>
              <span className="panel-title text-dim ml-auto">{live?.positions.length ?? 0}</span>
            </div>
            <div className="flex-1 min-h-0">
              <PositionsTable positions={live?.positions ?? []} onSelect={setSelected} />
            </div>
          </section>
        </div>

        {/* Right: AI chat */}
        <div className={`${chatCollapsed ? "lg:w-10" : "lg:w-[360px]"} lg:shrink-0 h-[520px] lg:h-auto flex`}>
          <ChatPanel
            collapsed={chatCollapsed}
            onToggle={() => setChatCollapsed((c) => !c)}
            onReply={handleChatReply}
          />
        </div>
      </main>
    </div>
  );
}
