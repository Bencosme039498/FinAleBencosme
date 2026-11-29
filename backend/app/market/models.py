"""Data models for market data."""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class PriceUpdate:
    """Immutable snapshot of a single ticker's price at a point in time."""

    ticker: str
    price: float
    previous_price: float
    timestamp: float = field(default_factory=time.time)  # Unix seconds
    # Session reference price (first price seen since process start, or the
    # provider's previous close). None means "unknown" -> falls back to price.
    session_open: float | None = None

    @property
    def change(self) -> float:
        """Absolute price change from previous update."""
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:
        """Percentage change from previous update."""
        if self.previous_price == 0:
            return 0.0
        return round((self.price - self.previous_price) / self.previous_price * 100, 4)

    @property
    def session_baseline(self) -> float:
        """Reference price for daily change; the current price if unknown."""
        return self.session_open if self.session_open is not None else self.price

    @property
    def daily_change(self) -> float:
        """Absolute change since the session reference price."""
        return round(self.price - self.session_baseline, 4)

    @property
    def daily_change_percent(self) -> float:
        """Percentage change since the session reference price."""
        base = self.session_baseline
        if base == 0:
            return 0.0
        return round((self.price - base) / base * 100, 4)

    @property
    def direction(self) -> str:
        """'up', 'down', or 'flat'."""
        if self.price > self.previous_price:
            return "up"
        elif self.price < self.previous_price:
            return "down"
        return "flat"

    def to_dict(self) -> dict:
        """Serialize for JSON / SSE transmission."""
        return {
            "ticker": self.ticker,
            "price": self.price,
            "previous_price": self.previous_price,
            "session_open": self.session_baseline,
            "timestamp": self.timestamp,
            "change": self.change,
            "change_percent": self.change_percent,
            "daily_change": self.daily_change,
            "daily_change_percent": self.daily_change_percent,
            "direction": self.direction,
        }
