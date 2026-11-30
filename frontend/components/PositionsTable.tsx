import { formatPercent, formatPrice, formatQty, formatSignedUsd, pnlClass } from "@/lib/format";
import type { Position } from "@/lib/types";

interface Props {
  positions: Position[];
  onSelect?: (ticker: string) => void;
}

export function PositionsTable({ positions, onSelect }: Props) {
  return (
    <div className="h-full overflow-auto">
      <table className="w-full text-right num text-[12px]" data-testid="positions-table">
        <thead className="sticky top-0 bg-panel">
          <tr className="panel-title text-[9.5px] text-dim">
            <th className="text-left font-normal px-3 py-1.5">Ticker</th>
            <th className="font-normal px-2">Qty</th>
            <th className="font-normal px-2">Avg Cost</th>
            <th className="font-normal px-2">Price</th>
            <th className="font-normal px-2">Unrl P&amp;L</th>
            <th className="font-normal px-3">%</th>
          </tr>
        </thead>
        <tbody>
          {positions.map((p) => (
            <tr
              key={p.ticker}
              data-testid={`position-row-${p.ticker}`}
              onClick={() => onSelect?.(p.ticker)}
              className="border-t border-line/60 hover:bg-panel-2 cursor-pointer"
            >
              <td className="text-left px-3 py-1.5 font-semibold text-fg">{p.ticker}</td>
              <td className="px-2" data-testid={`position-qty-${p.ticker}`}>
                {formatQty(p.quantity)}
              </td>
              <td className="px-2 text-muted">{formatPrice(p.avg_cost)}</td>
              <td className="px-2">{formatPrice(p.current_price)}</td>
              <td className={`px-2 ${pnlClass(p.unrealized_pnl)}`}>{formatSignedUsd(p.unrealized_pnl)}</td>
              <td className={`px-3 ${pnlClass(p.unrealized_pnl_percent)}`}>
                {formatPercent(p.unrealized_pnl_percent)}
              </td>
            </tr>
          ))}
          {positions.length === 0 && (
            <tr>
              <td colSpan={6} className="text-center text-muted py-4 font-sans">
                No open positions.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
