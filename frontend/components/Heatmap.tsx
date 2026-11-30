"use client";

import { useEffect, useRef, useState } from "react";
import { formatPercent, formatUsd } from "@/lib/format";
import { pnlColor, squarify } from "@/lib/treemap";
import type { Position } from "@/lib/types";

interface Props {
  positions: Position[];
  onSelect?: (ticker: string) => void;
}

/** Portfolio treemap: area = market value weight, color = unrealized P&L %. */
export function Heatmap({ positions, onSelect }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const measure = () => setSize({ w: el.clientWidth, h: el.clientHeight });
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const total = positions.reduce((s, p) => s + Math.max(p.market_value, 0), 0);
  const rects = squarify(
    positions.map((p) => ({ value: p.market_value, data: p })),
    size.w,
    size.h,
  );

  return (
    <div ref={ref} data-testid="heatmap" className="relative h-full w-full overflow-hidden">
      {positions.length === 0 && (
        <div className="absolute inset-0 flex items-center justify-center text-muted text-xs">
          No positions yet — buy something to see your heatmap.
        </div>
      )}
      {rects.map((r) => {
        const p = r.data;
        const weight = total > 0 ? (p.market_value / total) * 100 : 0;
        const small = r.w < 70 || r.h < 40;
        return (
          <button
            type="button"
            key={p.ticker}
            data-testid={`heatmap-cell-${p.ticker}`}
            data-pnl={p.unrealized_pnl >= 0 ? "positive" : "negative"}
            onClick={() => onSelect?.(p.ticker)}
            title={`${p.ticker} · ${formatUsd(p.market_value)} · ${weight.toFixed(1)}% · P&L ${formatPercent(p.unrealized_pnl_percent)}`}
            className="absolute flex flex-col items-center justify-center overflow-hidden text-white/95 border border-bg hover:brightness-125 transition-[filter,background-color] duration-300"
            style={{
              left: r.x,
              top: r.y,
              width: r.w,
              height: r.h,
              backgroundColor: pnlColor(p.unrealized_pnl_percent),
            }}
          >
            <span className="num font-semibold text-[12px] leading-tight">{p.ticker}</span>
            {!small && (
              <span className="num text-[10.5px] leading-tight opacity-90">
                {formatPercent(p.unrealized_pnl_percent)}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
