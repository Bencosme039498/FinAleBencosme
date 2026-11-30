"""Market data subsystem for FinAle Bencosme.

Public API:
    PriceUpdate         - Immutable price snapshot dataclass
    PriceCache          - Thread-safe in-memory price store
    MarketDataSource    - Abstract interface for data providers
    create_market_data_source - Factory that selects simulator or Massive
    create_stream_router - FastAPI router factory for SSE endpoint
    MarketTracker       - Keeps tracked tickers = watchlist ∪ held positions
    normalize_ticker / validate_ticker / InvalidTickerError - ticker helpers
"""

from .cache import PriceCache
from .factory import create_market_data_source
from .interface import MarketDataSource
from .models import PriceUpdate
from .stream import create_stream_router
from .tickers import InvalidTickerError, normalize_ticker, validate_ticker
from .tracker import MarketTracker

__all__ = [
    "PriceUpdate",
    "PriceCache",
    "MarketDataSource",
    "create_market_data_source",
    "create_stream_router",
    "MarketTracker",
    "InvalidTickerError",
    "normalize_ticker",
    "validate_ticker",
]
