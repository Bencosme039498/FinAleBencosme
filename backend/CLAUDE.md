# Backend — Developer Guide

## Project Setup

```bash
cd backend
uv sync --extra dev   # Install all dependencies including test/lint tools
```

On Windows, use Python 3.12 or 3.13 (`uv sync --python 3.13 --extra dev`); newer versions may lack prebuilt `httptools` wheels and need a C++ compiler.

## Market Data API

The market data subsystem lives in `app/market/`. Use these imports:

```python
from app.market import PriceCache, PriceUpdate, MarketDataSource, create_market_data_source
from app.market import MarketTracker, validate_ticker, InvalidTickerError
```

### Core Types

- **`PriceUpdate`** — Immutable dataclass: `ticker`, `price`, `previous_price`, `timestamp`, `session_open`, plus properties `change`, `change_percent`, `direction` ("up"/"down"/"flat") vs. the previous tick, `daily_change`, `daily_change_percent` vs. the session reference price, and `to_dict()` for JSON serialization (the SSE payload).

- **`PriceCache`** — Thread-safe in-memory store. Key methods:
  - `update(ticker, price, timestamp=None, session_open=None) -> PriceUpdate` — the first update fixes the session reference price unless `session_open` is passed
  - `get(ticker) -> PriceUpdate | None`
  - `get_price(ticker) -> float | None`
  - `get_all() -> dict[str, PriceUpdate]`
  - `remove(ticker)` — also bumps `version`
  - `version` property — monotonic counter, increments on every update and removal (for SSE change detection)

- **`MarketDataSource`** — Abstract interface implemented by `SimulatorDataSource` and `MassiveDataSource`. Lifecycle: `start(tickers)` -> `add_ticker()` / `remove_ticker()` -> `stop()`.

- **`MarketTracker(source)`** — The only thing that should call `add_ticker`/`remove_ticker`. Tracks watchlist ∪ held positions: `start(watched, held)`, `watch()`/`unwatch()` from watchlist routes, `hold()` before a trade and `release()` when a position closes or a buy on a new ticker fails. Changes before `start()` are queued.

- **`validate_ticker(t)`** — Trims, uppercases and checks `^[A-Z][A-Z.]{0,9}$`; raises `InvalidTickerError` (map to 400 `invalid_ticker`).

- **`create_market_data_source(cache)`** — Factory. Returns `MassiveDataSource` if `MASSIVE_API_KEY` is set, otherwise `SimulatorDataSource`.

### SSE Streaming

```python
from app.market import create_stream_router

router = create_stream_router(price_cache)  # Returns FastAPI APIRouter
# Endpoint: GET /api/stream/prices (text/event-stream)
```

### Seed Data

Default tickers: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX. Seed prices and per-ticker volatility/drift params are in `app/market/seed_prices.py`.

## Running Tests

```bash
uv run --extra dev pytest -v              # All tests
uv run --extra dev pytest --cov=app       # With coverage
uv run --extra dev ruff check app/ tests/ # Lint
```

## Demo

```bash
uv run market_data_demo.py   # Live terminal dashboard with simulated prices
```
