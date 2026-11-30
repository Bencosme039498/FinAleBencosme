# Unified Market Data Interface

The Python API every part of the FinAle Bencosme backend uses to get stock prices. It works the same whether prices come from the **Massive API** (when `MASSIVE_API_KEY` is set) or the **built-in simulator** (the default).

- Status: **implemented** in `backend/app/market/`. This document is the design of record for that code.
- §8 lists the changes the Massive research (`MASSIVE_API.md`) shows are still needed.
- Related docs: `MASSIVE_API.md` (provider details), `MARKET_SIMULATOR.md` (simulator design), `PLAN.md` §6 (product requirements).

---

## 1. Design goals

1. **One interface, two producers.** Downstream code (SSE, portfolio, trades, chat) never knows or cares which source is active.
2. **Push into a cache, read from the cache.** Sources write on their own schedule; consumers read synchronously from memory. No request ever waits on the network for a price.
3. **One owner for "what is tracked".** The tracked set is watchlist ∪ held positions, and only `MarketTracker` changes it.
4. **One place for ticker validation.** `validate_ticker()` runs before any symbol reaches a source.
5. **Never crash the app.** A failing poll or simulation step is logged and retried; the last good prices stay in the cache.

## 2. Architecture

```
                 env: MASSIVE_API_KEY?
                          │
          create_market_data_source(cache)          (factory.py)
             ┌────────────┴─────────────┐
             ▼                          ▼
   SimulatorDataSource          MassiveDataSource      (both implement MarketDataSource ABC)
   GBM step every 0.5s          REST poll every 15s
             └────────────┬─────────────┘
                          │  cache.update(ticker, price, timestamp, session_open)
                          ▼
                     PriceCache  ── version counter ──►  SSE /api/stream/prices
                          │
          ┌───────────────┼──────────────────┐
          ▼               ▼                  ▼
   portfolio valuation  trade fill price   watchlist / chat context

   MarketTracker(source) ── add_ticker / remove_ticker ──► source
     ▲ watch/unwatch (watchlist routes)   ▲ hold/release (trade service)
```

## 3. Public API (`from app.market import ...`)

| Name | Module | Role |
|---|---|---|
| `PriceUpdate` | `models.py` | Immutable price snapshot; the SSE payload |
| `PriceCache` | `cache.py` | Thread-safe latest-price store, the single source of truth |
| `MarketDataSource` | `interface.py` | Abstract producer contract |
| `create_market_data_source` | `factory.py` | Picks simulator or Massive from the environment |
| `MarketTracker` | `tracker.py` | Keeps the tracked set = watched ∪ held |
| `validate_ticker`, `normalize_ticker`, `InvalidTickerError` | `tickers.py` | Symbol hygiene |
| `create_stream_router` | `stream.py` | FastAPI router for `GET /api/stream/prices` |

### 3.1 `PriceUpdate`

```python
@dataclass(frozen=True, slots=True)
class PriceUpdate:
    ticker: str
    price: float                 # rounded to cents by the cache
    previous_price: float        # previous tick (NOT the previous close)
    timestamp: float             # Unix seconds
    session_open: float | None   # session reference price

    change / change_percent              # vs. previous tick       (percent already ×100)
    daily_change / daily_change_percent  # vs. session_open        (what the watchlist shows)
    direction                            # "up" | "down" | "flat"   (drives the flash)
    def to_dict(self) -> dict            # exact SSE JSON shape from PLAN.md §6
```

### 3.2 `PriceCache`

```python
cache.update(ticker, price, timestamp=None, session_open=None) -> PriceUpdate
cache.get(ticker) -> PriceUpdate | None
cache.get_price(ticker) -> float | None
cache.get_all() -> dict[str, PriceUpdate]     # shallow copy
cache.remove(ticker)                          # bumps version if present
cache.version -> int                          # bumped on every update and removal
len(cache), ticker in cache
```

Rules enforced by `update()`:
- `previous_price` = the last cached price (the first update gives `previous_price == price`, so `direction == "flat"`)
- **Session reference price**: an explicit `session_open` (Massive's previous close) wins. Otherwise the earlier baseline is kept, and the very first update falls back to the first price seen (the simulator's seed price)
- `timestamp=None` means "now" (`time.time()`)
- A `threading.Lock` guards all access, so the cache is safe from `asyncio.to_thread` workers as well as the event loop

### 3.3 `MarketDataSource` (the contract)

```python
class MarketDataSource(ABC):
    async def start(self, tickers: list[str]) -> None   # call once; must seed the cache before returning when it can
    async def stop(self) -> None                        # idempotent; no cache writes afterwards
    async def add_ticker(self, ticker: str) -> None     # idempotent
    async def remove_ticker(self, ticker: str) -> None  # idempotent; also cache.remove(ticker)
    def get_tickers(self) -> list[str]
```

Behavioral requirements for any implementation:

| Requirement | Simulator | Massive |
|---|---|---|
| Prices available right after `start()` | Seeds the cache with seed prices | Runs one poll before returning |
| `add_ticker` gives a price immediately | Yes (seeded synchronously) | No, only at the next poll (≤ interval) |
| Unknown but well-formed ticker | Random $50–300 start, default params | Never gets a price, so stays absent from the cache |
| Background loop survives errors | `try/except` around each step | `try/except` around each poll |
| Normalizes tickers it receives | `normalize_ticker()` | `normalize_ticker()` |

### 3.4 `create_market_data_source(cache)`

```python
api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
return MassiveDataSource(api_key, cache) if api_key else SimulatorDataSource(cache)
```
It returns an **unstarted** source. The `.env` loading (`python-dotenv`) happens in the app entrypoint before this is called (PLAN §5).

### 3.5 `MarketTracker`

```python
tracker = MarketTracker(source)
await tracker.start(watched=[...], held=[...])   # validates, then source.start(sorted(watched | held))
await tracker.watch(t)   / await tracker.unwatch(t)   # watchlist routes
await tracker.hold(t)    / await tracker.release(t)   # trade service
tracker.tracked -> set[str]
await tracker.stop()
```
Each call validates the ticker (raising `InvalidTickerError`), updates its set, and diffs the desired set against `source.get_tickers()` under an `asyncio.Lock`. Calls made before `start()` are queued. The tracker is the **only** caller of `add_ticker`/`remove_ticker`, so unwatching a held ticker keeps its price.

## 4. Wiring into the FastAPI app

```python
# backend/app/main.py (to be written)
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.market import PriceCache, MarketTracker, create_market_data_source, create_stream_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    db = init_db()                                   # 1. init/seed SQLite
    watched = db.watchlist_tickers()                 # 2. load tickers
    held = db.position_tickers()
    await tracker.start(watched=watched, held=held)  # 3. start market data
    record_snapshot(db, cache)                       # 4. startup snapshot
    snap_task = start_snapshot_task(db, cache)       # 5. every 30s
    app.state.cache, app.state.tracker = cache, tracker
    yield
    snap_task.cancel()                               # shutdown in reverse
    await tracker.stop()

cache = PriceCache()
tracker = MarketTracker(create_market_data_source(cache))
app = FastAPI(lifespan=lifespan)
app.include_router(create_stream_router(cache))      # /api/* routers first ...
# ... app.mount("/", StaticFiles(directory="static", html=True))  last
```

## 5. How consumers use it

**Watchlist route**
```python
from app.market import validate_ticker, InvalidTickerError

ticker = validate_ticker(body.ticker)                 # InvalidTickerError -> 400 invalid_ticker
db.add_watchlist(ticker)                              # IntegrityError -> 409 already_exists
await tracker.watch(ticker)
u = cache.get(ticker)                                 # may be None (Massive, before next poll)
return {"ticker": ticker,
        "price": u.price if u else None,
        "session_open": u.session_open if u else None,
        "daily_change_percent": u.daily_change_percent if u else None,
        "added_at": ...}
```

**Trade service** (identical for manual and LLM trades)
```python
ticker = validate_ticker(req.ticker)
await tracker.hold(ticker)
price = cache.get_price(ticker)
try:
    if price is None:
        raise TradeError("price_unavailable", 409)
    execute_in_transaction(ticker, side, qty, price)  # may raise insufficient_cash/shares
except TradeError:
    if not db.has_position(ticker):
        await tracker.release(ticker)
    raise
if side == "sell" and position_closed:
    await tracker.release(ticker)
```

**Portfolio valuation**
```python
current = cache.get_price(pos.ticker) or pos.avg_cost   # PLAN §8 fallback
```

**LLM context:** iterate `cache.get_all()` for the watchlist and positions, using `daily_change_percent`.

Consumers must **never** call a source directly for prices, never call `add_ticker`/`remove_ticker`, and never use `previous_price` for daily change.

## 6. Source selection & configuration

| Env var | Effect |
|---|---|
| `MASSIVE_API_KEY` unset/blank | `SimulatorDataSource` (0.5s ticks). The primary mode; used by all tests |
| `MASSIVE_API_KEY` set | `MassiveDataSource`, poll interval 15s (free-tier safe) |
| `MASSIVE_POLL_SECONDS` *(proposed, §8.4)* | Override the poll interval for paid plans (2–15s) |

## 7. Massive source: mapping provider data to the interface

Per poll, the source makes **one** `get_snapshot_all(STOCKS, tickers)` call in a worker thread. Then, for each returned snapshot:

| Interface field | Taken from (first positive value wins) |
|---|---|
| `price` | `last_trade.price` → `min.close` *(§8.2)* → `day.close` → `prev_day.close` |
| `timestamp` | `last_trade.sip_timestamp / 1e9` *(§8.1)*; otherwise `None` (poll time) |
| `session_open` | `prev_day.close` (so "daily change" matches the provider's day change) |

Tickers absent from the response (unknown symbols, or dropped during the 3:30 AM ET reset) are left untouched. Their last price stays in the cache, or they never get one.

## 8. Required changes (from the Massive research)

These are gaps between the current `massive_client.py` and the real API/SDK. None affect the simulator path or the tests.

### 8.1 Trade timestamp attribute (bug; also flagged in `REVIEW.md`)
`_extract_price()` reads `last_trade.timestamp` and divides by 1000. In SDK 2.2.0, `LastTrade` has no `timestamp`. The field is `sip_timestamp` (JSON `t`) in **nanoseconds**. Today every Massive price is stamped with poll time.

```python
ns = getattr(last_trade, "sip_timestamp", None) or getattr(last_trade, "participant_timestamp", None)
timestamp = ns / 1e9 if isinstance(ns, (int, float)) and ns > 0 else None
```
Tests should build snapshots with `TickerSnapshot.from_dict({...})` instead of `SimpleNamespace`, so they exercise the real model shape.

### 8.2 Starter plan has no `last_trade`
On Stocks Starter, `last_trade` is `None`. The current fallback goes straight to `day.close`, which is **0 from 3:30 to 9:30 AM ET**, and then to the previous close, so pre-market prices freeze. Insert `min.close` (latest minute bar, includes pre-market) after `last_trade.price`.

### 8.3 Free (Basic) plan cannot call the snapshot endpoint
A Basic key gets a 403 `NOT_AUTHORIZED` (`BadResponse`) on every poll. The current code logs an error every 15 seconds and the app never gets prices: every trade fails with `price_unavailable`. Proposed behavior:

1. On a `BadResponse` containing `NOT_AUTHORIZED` from the snapshot call, log one warning and switch the source into **EOD mode** for the rest of the process.
2. In EOD mode, each poll calls `get_grouped_daily_aggs(date)` (one call covers all tickers; walk back over weekends and holidays). `price` = that day's close for each tracked ticker. `session_open` = the prior trading day's close (one extra call, cached per date). Prices then barely change, which is the honest result for end-of-day data.
3. Unknown-key errors (`Unknown API Key`) are logged at ERROR once per minute at most, not every poll.

This stays inside the `MarketDataSource` contract. Nothing downstream changes.

### 8.4 Configurable poll interval
PLAN §6 calls for a configurable interval, but the factory never passes `poll_interval`. Read `MASSIVE_POLL_SECONDS` (float, minimum 2, default 15) in `create_market_data_source` and add it to `.env.example`.

### 8.5 Optional: surface data freshness
On Starter/Developer, prices are 15 minutes delayed. Exposing a source label (`"simulator"`, `"massive-realtime"`, `"massive-delayed"`, `"massive-eod"`) through `/api/health` or the SSE payload would let the UI show it. This is a nice-to-have and not in the PLAN contract.

## 9. Testing the interface

- **Contract tests:** run the same lifecycle test (start → add → remove → stop, idempotency, cache seeding) against both sources. The Massive source runs against a patched `RESTClient`.
- **Consumers:** route tests should use the simulator (deterministic enough when you assert relative changes) or a `FakeSource(MarketDataSource)` that writes fixed prices, e.g.:

```python
class FakeSource(MarketDataSource):
    def __init__(self, cache, prices): self.cache, self.prices, self.t = cache, prices, set()
    async def start(self, tickers): [await self.add_ticker(t) for t in tickers]
    async def stop(self): pass
    async def add_ticker(self, t):
        self.t.add(t)
        if t in self.prices: self.cache.update(t, self.prices[t])
    async def remove_ticker(self, t): self.t.discard(t); self.cache.remove(t)
    def get_tickers(self): return sorted(self.t)
```

- **E2E:** simulator only (PLAN §12). Never hard-code a price.
