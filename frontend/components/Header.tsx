import { formatSignedUsd, formatUsd, pnlClass } from "@/lib/format";
import type { ConnectionStatus } from "@/lib/types";

const STATUS_META: Record<ConnectionStatus, { color: string; label: string }> = {
  connected: { color: "bg-up", label: "Live" },
  reconnecting: { color: "bg-accent animate-pulse-dot", label: "Reconnecting" },
  disconnected: { color: "bg-down", label: "Disconnected" },
};

interface Props {
  totalValue: number | null;
  cash: number | null;
  unrealizedPnl: number | null;
  status: ConnectionStatus;
}

export function Header({ totalValue, cash, unrealizedPnl, status }: Props) {
  const meta = STATUS_META[status];
  return (
    <header className="flex items-center gap-6 border-b border-line bg-panel px-4 h-12 shrink-0">
      <div className="flex items-baseline gap-2">
        <span className="text-[17px] font-semibold tracking-tight">
          Fin<span className="text-accent">Ale</span> Bencosme
        </span>
        <span className="hidden sm:inline panel-title">AI Trading Workstation</span>
      </div>

      <div className="ml-auto flex items-center gap-6">
        <Stat label="Portfolio">
          <span data-testid="total-value" className="num text-[15px] font-semibold text-fg">
            {formatUsd(totalValue)}
          </span>
        </Stat>
        <Stat label="Unrealized">
          <span className={`num text-[13px] ${pnlClass(unrealizedPnl)}`}>{formatSignedUsd(unrealizedPnl)}</span>
        </Stat>
        <Stat label="Cash">
          <span data-testid="cash-balance" className="num text-[13px] text-fg">
            {formatUsd(cash)}
          </span>
        </Stat>
        <div
          data-testid="connection-status"
          data-status={status}
          title={`Price stream: ${meta.label}`}
          className="flex items-center gap-2 rounded border border-line px-2 py-1"
        >
          <span className={`inline-block h-2 w-2 rounded-full ${meta.color}`} />
          <span className="panel-title hidden md:inline">{meta.label}</span>
        </div>
      </div>
    </header>
  );
}

function Stat({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col items-end leading-tight">
      <span className="panel-title text-[9.5px]">{label}</span>
      {children}
    </div>
  );
}
