# Market Data Backend — Detailed Design

The implementation design for everything under `backend/app/market/`: the unified API, the GBM simulator, and the Massive (Polygon.io) client. Every snippet here is real code, either **as built** (copied from the current source) or **to build** (a specified change, prototyped and tested against the installed `massive` 2.2.0 SDK).

| | |
|---|---|
| Date | 2026-11-30 |
| Status | Unified API + simulator **built and tested** (101 tests). Massive client **built, with 5 required changes** (§9.8) |
| Supersedes | `planning/archive/MARKET_DATA_DESIGN.md` (pre-review design: no session baseline, tracker, or ticker validation) |
| Consolidates | `MARKET_INTERFACE.md` (contract), `MARKET_SIMULATOR.md` (model), `MASSIVE_API.md` (provider research), `REVIEW.md` findings |
| Product source | `PLAN.md` §6 (market data), §7 (startup order), §8 (trade rules / contracts), §12 (testing) |

Legend used in headings: **[built]** = matches the code today; **[change]** = must be implemented; **[optional]** = nice to have, not in the PLAN contract.

---

## Contents

1. [Requirements](#1-requirements)
2. [Architecture](#2-architecture)
3. [Data model — `PriceUpdate`](#3-data-model--priceupdate-built)
4. [Price cache — `PriceCache`](#4-price-cache--pricecache-built)
5. [Ticker validation — `tickers.py`](#5-ticker-validation--tickerspy-built)
6. [Unified interface — `MarketDataSource`](#6-unified-interface--marketdatasource-built)
7. [Tracked set — `MarketTracker`](#7-tracked-set--markettracker-built)
8. [Source selection — `factory.py`](#8-source-selection--factorypy)
9. [Massive API client — `massive_client.py`](#9-massive-api-client--massive_clientpy)
10. [GBM simulator — `simulator.py`, `seed_prices.py`](#10-gbm-simulator--simulatorpy-seed_pricespy-built)
11. [SSE stream — `stream.py`](#11-sse-stream--streampy-built)
12. [Wiring into FastAPI and consumers](#12-wiring-into-fastapi-and-consumers-to-build-with-the-app)
13. [Concurrency model](#13-concurrency-model)
14. [Testing](#14-testing)
15. [Configuration reference](#15-configuration-reference)
16. [Implementation checklist](#16-implementation-checklist)

---

## 1. Requirements

Distilled from `PLAN.md`. The right column says where each is satisfied.

| # | Requirement | Where |
|---|---|---|
| R1 | One interface; simulator by default, Massive when `MASSIVE_API_KEY` is non-empty | §6, §8 |
| R2 | Downstream code (SSE, portfolio, trades, chat) is source-agnostic | §4 — everything reads `PriceCache` |
| R3 | Cache holds latest price, previous tick, session reference price, timestamp | §3, §4 |
| R4 | Session reference = first price since process start, or the provider's previous close | §4 `update()` |
| R5 | Cache version bumps on every update **and removal** | §4 |
| R6 | Tracked set = watchlist ∪ held positions, owned by `MarketTracker` only | §7 |
| R7 | `validate_ticker()` (`^[A-Z][A-Z.]{0,9}$`) runs before any source sees a symbol | §5 |
| R8 | Simulator: GBM, ~500 ms, correlated, random 2–5 % events, realistic seeds, any ticker priced immediately | §10 |
| R9 | Massive: REST snapshot poll of all tracked tickers in one call; configurable interval; price = last trade → today's close → prev close | §9 |
| R10 | SSE `GET /api/stream/prices`: `retry: 1000`, one `data:` line per change, JSON keyed by ticker, `{}` when empty | §11 |
| R11 | Never crash the app on a data-source failure; keep last good prices | §6.2, §9.5, §10.4 |

---

## 2. Architecture

```
                       env MASSIVE_API_KEY (+ MASSIVE_POLL_SECONDS)
                                     │
                      create_market_data_source(cache)            factory.py
                    ┌────────────────┴─────────────────┐
                    ▼                                  ▼
          SimulatorDataSource                  MassiveDataSource          implement MarketDataSource (interface.py)
          GBMSimulator.step() / 0.5 s          REST poll / 15 s (to_thread)
                    └────────────────┬─────────────────┘
                                     │ cache.update(ticker, price, timestamp, session_open)
                                     │ cache.remove(ticker)
                                     ▼
                               PriceCache  (threading.Lock, version counter)       cache.py
                                     │
         ┌───────────────────┬───────┴──────────┬─────────────────────┐
         ▼                   ▼                  ▼                     ▼
  SSE /api/stream/prices  trade fill price   portfolio valuation   watchlist API / LLM context
  (stream.py)             (cache.get_price)  (cache.get_price)     (cache.get / get_all)

  MarketTracker(source)  ──add_ticker / remove_ticker──►  source          tracker.py
     ▲ watch / unwatch  (watchlist routes)
     ▲ hold / release   (trade service, manual + LLM)
```

Two rules make the design work:

1. **Producers push, consumers read.** A source writes into the cache on its own schedule. No request handler ever waits on the network for a price; `cache.get_price()` is a dict lookup.
2. **One writer of the tracked set.** Only `MarketTracker` calls `add_ticker`/`remove_ticker`. It holds the two sets (watched, held) and diffs their union against the source.

### 2.1 Files

```
backend/app/market/
├── __init__.py        # public exports (below)
├── models.py          # PriceUpdate
├── cache.py           # PriceCache
├── tickers.py         # normalize_ticker, validate_ticker, InvalidTickerError
├── interface.py       # MarketDataSource (ABC)
├── tracker.py         # MarketTracker
├── factory.py         # create_market_data_source
├── seed_prices.py     # simulator data: seeds, GBM params, correlation groups
├── simulator.py       # GBMSimulator (math) + SimulatorDataSource (async adapter)
├── massive_client.py  # MassiveDataSource + _extract_price
└── stream.py          # create_stream_router -> GET /api/stream/prices
```

```python
# app/market/__init__.py  [built]
from .cache import PriceCache
from .factory import create_market_data_source
from .interface import MarketDataSource
from .models import PriceUpdate
from .stream import create_stream_router
from .tickers import InvalidTickerError, normalize_ticker, validate_ticker
from .tracker import MarketTracker

__all__ = [
    "PriceUpdate", "PriceCache", "MarketDataSource", "create_market_data_source",
    "create_stream_router", "MarketTracker", "InvalidTickerError",
    "normalize_ticker", "validate_ticker",
]
```

Anything not exported (`GBMSimulator`, `_extract_price`, `SimulatorDataSource`, `MassiveDataSource`) is internal; app code must not import it.

---

## 3. Data model — `PriceUpdate` [built]

The only object that leaves the market layer. Immutable, so the cache can hand the same instance to any number of readers without copying.

```python
# app/market/models.py
@dataclass(frozen=True, slots=True)
class PriceUpdate:
    ticker: str
    price: float
    previous_price: float
    timestamp: float = field(default_factory=time.time)  # Unix seconds
    session_open: float | None = None                    # session reference price

    @property
    def change(self) -> float:                       # vs. previous tick
        return round(self.price - self.previous_price, 4)

    @property
    def change_percent(self) -> float:               # vs. previous tick, already ×100
        if self.previous_price == 0:
            return 0.0
        return round((self.price - self.previous_price) / self.previous_price * 100, 4)

    @property
    def session_baseline(self) -> float:
        return self.session_open if self.session_open is not None else self.price

    @property
    def daily_change(self) -> float:                 # vs. session reference
        return round(self.price - self.session_baseline, 4)

    @property
    def daily_change_percent(self) -> float:         # vs. session reference, already ×100
        base = self.session_baseline
        if base == 0:
            return 0.0
        return round((self.price - base) / base * 100, 4)

    @property
    def direction(self) -> str:                      # drives the green/red flash
        if self.price > self.previous_price:
            return "up"
        elif self.price < self.previous_price:
            return "down"
        return "flat"

    def to_dict(self) -> dict:                       # exact SSE element shape (PLAN §6)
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
```

Example:

```python
>>> u = PriceUpdate("AAPL", price=190.52, previous_price=190.41, timestamp=1764200000.123, session_open=189.80)
>>> u.to_dict()
{'ticker': 'AAPL', 'price': 190.52, 'previous_price': 190.41, 'session_open': 189.8,
 'timestamp': 1764200000.123, 'change': 0.11, 'change_percent': 0.0578,
 'daily_change': 0.72, 'daily_change_percent': 0.3793, 'direction': 'up'}
```

Design notes:

- Derived fields are **properties**, not stored fields, so they can never disagree with `price`.
- `previous_price` is the previous **tick**. The watchlist's "daily change %" must use `daily_change_percent`. Using `change_percent` there is a known trap (PLAN §6).
- `session_open` is optional in the type only so direct construction in tests is easy. Every update produced by `PriceCache.update()` has it set.

---

## 4. Price cache — `PriceCache` [built]

```python
# app/market/cache.py
class PriceCache:
    def __init__(self) -> None:
        self._prices: dict[str, PriceUpdate] = {}
        self._lock = Lock()            # threading.Lock: Massive writes from a worker thread
        self._version: int = 0

    def update(self, ticker: str, price: float, timestamp: float | None = None,
               session_open: float | None = None) -> PriceUpdate:
        with self._lock:
            ts = timestamp or time.time()
            prev = self._prices.get(ticker)
            previous_price = prev.price if prev else price
            if session_open is not None:                       # provider's previous close wins
                baseline = session_open
            elif prev is not None and prev.session_open is not None:
                baseline = prev.session_open                   # keep the existing baseline
            else:
                baseline = price                               # first price seen
            update = PriceUpdate(
                ticker=ticker,
                price=round(price, 2),
                previous_price=round(previous_price, 2),
                timestamp=ts,
                session_open=round(baseline, 2),
            )
            self._prices[ticker] = update
            self._version += 1
            return update

    def get(self, ticker: str) -> PriceUpdate | None:
        with self._lock:
            return self._prices.get(ticker)

    def get_all(self) -> dict[str, PriceUpdate]:
        with self._lock:
            return dict(self._prices)                          # shallow copy, safe to iterate

    def get_price(self, ticker: str) -> float | None:
        update = self.get(ticker)
        return update.price if update else None

    def remove(self, ticker: str) -> None:
        with self._lock:
            if self._prices.pop(ticker, None) is not None:
                self._version += 1                             # SSE must push the removal

    @property
    def version(self) -> int:
        return self._version

    def __len__(self) -> int: ...
    def __contains__(self, ticker: str) -> bool: ...
```

### 4.1 Rules

| Rule | Why |
|---|---|
| First update: `previous_price == price`, `direction == "flat"` | No fake flash on the first frame |
| Session baseline fixed by the first update unless `session_open` is passed | Simulator: baseline = seed price. Massive: baseline = `prev_day.close`, matching the provider's own "today's change" |
| Prices rounded to cents on write | Every consumer sees the same number the user sees; fills are at a displayed price |
| `version` bumps on update **and** removal | The SSE loop pushes only when `version` changes; without the removal bump a deleted ticker would linger in clients until the next tick |
| `get_all()` returns a copy | The SSE loop can serialize while a writer updates |
| Cache keyed by **normalized** ticker | Sources normalize before writing; consumers pass `validate_ticker()` output |

### 4.2 Session-baseline walkthrough

```python
cache = PriceCache()
cache.update("AAPL", 190.00)                     # session_open = 190.00 (first price)
cache.update("AAPL", 191.90)                     # session_open stays 190.00 → daily +1.00 %
cache.update("MSFT", 421.0, session_open=415.0)  # Massive: prev close 415 → daily +1.4458 %
cache.remove("AAPL"); cache.update("AAPL", 50.0) # re-added: baseline restarts at 50.00
```

### 4.3 Why a version counter

The SSE loop runs every 500 ms per client. Comparing an `int` costs nothing; serializing ~10 tickers costs a little. With the simulator the version changes every tick, so it rarely skips. With Massive (15 s polls) it skips ~29 of every 30 loops, so idle clients get no redundant payloads.

---

## 5. Ticker validation — `tickers.py` [built]

```python
# app/market/tickers.py
TICKER_PATTERN = re.compile(r"^[A-Z][A-Z.]{0,9}$")

class InvalidTickerError(ValueError):
    """Raised when a ticker symbol is not well-formed."""

def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()

def validate_ticker(ticker: str) -> str:
    if not isinstance(ticker, str):
        raise InvalidTickerError("Ticker must be a string")
    normalized = normalize_ticker(ticker)
    if not TICKER_PATTERN.match(normalized):
        raise InvalidTickerError(f"Invalid ticker symbol: {ticker!r}")
    return normalized
```

| Input | Result |
|---|---|
| `" aapl "` | `"AAPL"` |
| `"BRK.B"` | `"BRK.B"` |
| `""`, `"1AB"`, `"AAPL1"`, `"TOOLONGTICK"`, `".A"`, `"A-B"`, `42` | `InvalidTickerError` → HTTP 400 `invalid_ticker` |

Who calls what:
- **Routes / trade service / LLM action executor** call `validate_ticker()` (it is the gate).
- **`MarketTracker`** calls `validate_ticker()` again (defence in depth; cheap).
- **Sources** call only `normalize_ticker()`; by then the symbol is known to be valid.

Validation is purely syntactic. Existence is not checked in either mode (PLAN §6): the simulator invents a price, and Massive simply never returns one for an unknown symbol.

---

## 6. Unified interface — `MarketDataSource` [built]

```python
# app/market/interface.py
class MarketDataSource(ABC):
    @abstractmethod
    async def start(self, tickers: list[str]) -> None:
        """Begin producing updates. Called exactly once. Seeds the cache before
        returning whenever the source can."""

    @abstractmethod
    async def stop(self) -> None:
        """Cancel background work. Idempotent. No cache writes afterwards."""

    @abstractmethod
    async def add_ticker(self, ticker: str) -> None:
        """Add to the active set. Idempotent."""

    @abstractmethod
    async def remove_ticker(self, ticker: str) -> None:
        """Remove from the active set AND cache.remove(ticker). Idempotent."""

    @abstractmethod
    def get_tickers(self) -> list[str]:
        """Currently tracked tickers (normalized)."""
```

### 6.1 Why sources write to the cache instead of returning prices

A pull API (`get_price(t) -> float`) would force the Massive source to make a network call per request, or build its own cache, and the SSE layer would need to poll each source differently. Push-into-cache gives every consumer the same O(1) read path, and makes the two sources differ only in *how often* and *from where* they write.

### 6.2 Behavioral contract

| Requirement | `SimulatorDataSource` | `MassiveDataSource` |
|---|---|---|
| Prices exist when `start()` returns | Yes, seeds cache synchronously | Yes if the API has them: runs one poll before returning |
| `add_ticker` → price available | Immediately | Next poll (≤ interval); immediately in EOD mode (§9.4) |
| Well-formed but unknown ticker | Random $50–300 start, default params | Never priced; absent from cache |
| Background loop survives errors | `try/except` around each step | `try/except` around each poll; throttled logging |
| `remove_ticker` clears the cache entry | Yes | Yes, and a poll already in flight cannot re-add it (§9.6) |
| Blocking I/O on the event loop | None (μs of NumPy) | None (SDK calls in `asyncio.to_thread`) |

Any third source (e.g. a replay source for demos) must meet the same table. §14.3 gives a `FakeSource` that does.

---

## 7. Tracked set — `MarketTracker` [built]

PLAN §6 requires tracking **watchlist ∪ held positions**, so that un-watching a ticker you own doesn't kill its price (and portfolio valuation). This rule lives in exactly one class.

```python
# app/market/tracker.py
class MarketTracker:
    def __init__(self, source: MarketDataSource) -> None:
        self._source = source
        self._watched: set[str] = set()
        self._held: set[str] = set()
        self._started = False
        self._lock = asyncio.Lock()

    @property
    def tracked(self) -> set[str]:
        return self._watched | self._held

    async def start(self, watched: Iterable[str] = (), held: Iterable[str] = ()) -> None:
        async with self._lock:
            self._watched |= {validate_ticker(t) for t in watched}
            self._held |= {validate_ticker(t) for t in held}
            await self._source.start(sorted(self.tracked))
            self._started = True

    async def stop(self) -> None:
        async with self._lock:
            await self._source.stop()
            self._started = False

    async def watch(self, ticker: str) -> str:   return await self._change(self._watched.add, ticker)
    async def unwatch(self, ticker: str) -> str: return await self._change(self._watched.discard, ticker)
    async def hold(self, ticker: str) -> str:    return await self._change(self._held.add, ticker)
    async def release(self, ticker: str) -> str: return await self._change(self._held.discard, ticker)

    async def _change(self, op, ticker: str) -> str:
        normalized = validate_ticker(ticker)
        async with self._lock:
            op(normalized)
            if self._started:
                await self._sync()          # before start(): just recorded, applied by start()
        return normalized

    async def _sync(self) -> None:
        desired = self.tracked
        current = set(self._source.get_tickers())
        for ticker in sorted(desired - current):
            await self._source.add_ticker(ticker)
        for ticker in sorted(current - desired):
            await self._source.remove_ticker(ticker)
```

### 7.1 Event table (PLAN §6)

| Event | Call | Effect on source |
|---|---|---|
| App startup | `tracker.start(watched=<watchlist>, held=<position tickers>)` | `source.start(sorted(union))` |
| `POST /api/watchlist` | `tracker.watch(t)` | `add_ticker(t)` unless already held |
| `DELETE /api/watchlist/{t}` | `tracker.unwatch(t)` | `remove_ticker(t)` unless held |
| Any trade (before price lookup) | `tracker.hold(t)` | `add_ticker(t)` if untracked → simulator prices it immediately |
| Sell closes the position | `tracker.release(t)` | `remove_ticker(t)` unless watched |
| Trade fails and no position exists | `tracker.release(t)` | Undo the speculative `hold` |

### 7.2 Scenarios

```python
await tracker.start(watched=["AAPL", "MSFT"], held=["AAPL", "PYPL"])
tracker.tracked                     # {'AAPL', 'MSFT', 'PYPL'}

await tracker.unwatch("AAPL")       # still held → nothing removed, price keeps streaming
await tracker.release("AAPL")       # sold all → now neither → remove_ticker('AAPL'), cache entry gone

await tracker.hold("ZZZZ")          # trade on an untracked ticker
#   simulator: priced immediately at U(50, 300)
#   massive:   no price yet → trade fails 409 price_unavailable → service calls release("ZZZZ")
```

### 7.3 Design notes

- **Diff-based sync** (`desired − current`, `current − desired`) makes every call idempotent and self-healing. A call never needs to know what the previous state was.
- **`asyncio.Lock`** serializes concurrent route handlers (e.g. a chat turn executing several actions while the user clicks Buy). Sources' `add_ticker`/`remove_ticker` are therefore never interleaved.
- **Calls before `start()` are queued** in the sets, so routes that run during startup can't race the source's "not started yet" state.

---

## 8. Source selection — `factory.py`

### 8.1 As built

```python
def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if api_key:
        logger.info("Market data source: Massive API (real data)")
        return MassiveDataSource(api_key=api_key, price_cache=price_cache)
    logger.info("Market data source: GBM Simulator")
    return SimulatorDataSource(price_cache=price_cache)
```

It returns an **unstarted** source. `.env` loading (`python-dotenv`, PLAN §5) happens in `app/main.py` *before* this is called; the factory reads only `os.environ`.

### 8.2 [change] Configurable poll interval

PLAN §6 says the Massive interval is configurable (free 15 s; paid 2–15 s), but nothing passes `poll_interval` today.

```python
DEFAULT_POLL_SECONDS = 15.0
MIN_POLL_SECONDS = 2.0

def _poll_interval() -> float:
    raw = os.environ.get("MASSIVE_POLL_SECONDS", "").strip()
    if not raw:
        return DEFAULT_POLL_SECONDS
    try:
        value = float(raw)
    except ValueError:
        logger.warning("Ignoring MASSIVE_POLL_SECONDS=%r (not a number)", raw)
        return DEFAULT_POLL_SECONDS
    return max(value, MIN_POLL_SECONDS)

def create_market_data_source(price_cache: PriceCache) -> MarketDataSource:
    api_key = os.environ.get("MASSIVE_API_KEY", "").strip()
    if api_key:
        interval = _poll_interval()
        logger.info("Market data source: Massive API (poll every %.1fs)", interval)
        return MassiveDataSource(api_key=api_key, price_cache=price_cache, poll_interval=interval)
    logger.info("Market data source: GBM Simulator")
    return SimulatorDataSource(price_cache=price_cache)
```

Add to `.env.example`:

```bash
# Optional: Massive poll interval in seconds (default 15 = free-tier safe; minimum 2)
MASSIVE_POLL_SECONDS=
```

Tests (`test_factory.py`): unset → 15; `"5"` → 5; `"0.5"` → 2; `"abc"` → 15 with a warning.

---

## 9. Massive API client — `massive_client.py`

Massive is the optional, best-effort path (PLAN §6). The simulator is what the demo and every test use. The goal for Massive is: **with any valid key, on any plan, the app gets sensible prices and never spams the log.**

### 9.1 What the API offers (from `MASSIVE_API.md`)

| Plan | Full-market snapshot (`GET /v2/snapshot/locale/us/markets/stocks/tickers`) | `last_trade` in snapshot | Grouped daily (`GET /v2/aggs/grouped/.../{date}`) |
|---|---|---|---|
| **Basic (free)** | **403 `NOT_AUTHORIZED`** | n/a | End-of-day, all tickers in one call |
| Starter | 15-min delayed | **absent (`None`)** | yes |
| Developer | 15-min delayed | present | yes |
| Advanced / Business | real-time | present | yes |

SDK facts that the current code gets wrong (`MASSIVE_API.md` §4.1, verified against `massive` 2.2.0 in this repo's venv):

- `LastTrade` has **no** `timestamp` attribute. It is `sip_timestamp` (or `participant_timestamp`), in **nanoseconds**.
- `MinuteSnapshot.timestamp` (`min.t`) is in **milliseconds**. `GroupedDailyAgg.timestamp` is in **milliseconds**.
- The SDK client is **synchronous** (urllib3) and retries 413/429/5xx itself (3 tries); 401/403 raise `massive.exceptions.BadResponse` whose `str()` is the response body.
- Unknown tickers are simply **absent** from the snapshot response.
- After the 3:30 AM ET reset, `day`, `last_trade`, `min` are zeroed; `day.close` stays **0 until 9:30 AM ET**. Every `0` must be treated as missing.

### 9.2 Two modes

```
                start() ──► poll (snapshot mode)
                                │
                 200 OK ◄───────┼───────► BadResponse "NOT_AUTHORIZED"  (free Basic key)
                   │            │                   │
           _extract_price()     │        log ONE warning; mode = "eod"; poll again
           per snapshot         │                   │
                   │            │        _refresh_eod(): grouped daily for the latest
                   ▼            │        trading day + the one before (walk back ≤ 7 days),
            cache.update        │        cached in memory, refreshed every 300 s
                                │                   │
                                │           price = latest close, session_open = prior close
                                ▼
                   other errors: log at most once per 60 s, keep last prices, retry next interval
```

- **snapshot** (Starter and up): one `get_snapshot_all(STOCKS, tickers)` call per poll.
- **eod** (free Basic): one-way switch for the life of the process. Grouped-daily returns the whole market (~10k bars) in one call, so the source keeps the two day-maps in memory and refreshes them every 5 minutes, not every poll. New tickers are priced from memory instantly with no API call. A weekend refresh costs at most ~4 calls, inside the 5 req/min free limit.

Prices in EOD mode barely change. That is the honest result for end-of-day data: the UI still works, trades fill at the last close, and "daily change %" is the last session's move.

### 9.3 Price extraction (snapshot mode)

Per ticker snapshot, first positive value wins:

| Field | Source chain | Timestamp |
|---|---|---|
| `price` | `last_trade.price` → `min.close` → `day.close` → `prev_day.close` | `last_trade.sip_timestamp / 1e9` → `min.timestamp / 1000` → `None` (= poll time) |
| `session_open` | `prev_day.close` | |

`min.close` is new: it is the only field that carries **pre-market** prices on the Starter plan (no `last_trade`) during 4:00–9:30 AM ET, when `day.close` is 0.

```python
# [change] replaces the current _extract_price
Quote = tuple[float, float | None, float | None]   # (price, unix_seconds | None, session_open | None)

def _positive(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value > 0 else None

def _extract_price(snap) -> Quote | None:
    last_trade = getattr(snap, "last_trade", None)
    minute = getattr(snap, "min", None)
    session_open = _positive(getattr(getattr(snap, "prev_day", None), "close", None))

    if (price := _positive(getattr(last_trade, "price", None))) is not None:
        ns = _positive(getattr(last_trade, "sip_timestamp", None)) or _positive(
            getattr(last_trade, "participant_timestamp", None))
        return price, (ns / 1e9 if ns else None), session_open

    if (price := _positive(getattr(minute, "close", None))) is not None:
        ms = _positive(getattr(minute, "timestamp", None))
        return price, (ms / 1000 if ms else None), session_open

    price = _positive(getattr(getattr(snap, "day", None), "close", None)) or session_open
    return (price, None, session_open) if price is not None else None
```

Examples (real SDK models via `TickerSnapshot.from_dict`):

```python
from massive.rest.models import TickerSnapshot as S

_extract_price(S.from_dict({"ticker": "AAPL",
    "lastTrade": {"p": 190.2, "t": 1_700_000_000_000_000_000}, "prevDay": {"c": 189}}))
# (190.2, 1700000000.0, 189.0)        Developer+ during the day

_extract_price(S.from_dict({"ticker": "AAPL",
    "min": {"c": 190.1, "t": 1_700_000_000_000}, "day": {"c": 0}, "prevDay": {"c": 189}}))
# (190.1, 1700000000.0, 189.0)        Starter, pre-market

_extract_price(S.from_dict({"ticker": "AAPL", "day": {"c": 0}, "prevDay": {"c": 189}}))
# (189.0, None, 189.0)                just after the 3:30 AM reset → flat at previous close

_extract_price(S.from_dict({"ticker": "AAPL"}))
# None                                skipped (logged at debug)
```

### 9.4 Full implementation [change]

This is the complete target `massive_client.py`. It was prototyped and run against the installed SDK models (snapshot extraction, NOT_AUTHORIZED → EOD fallback with a holiday walk-back, in-memory EOD pricing of a newly added ticker, and the remove-during-poll race).

```python
"""Massive (Polygon.io) API client for real market data."""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time
from zoneinfo import ZoneInfo

from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType

from .cache import PriceCache
from .interface import MarketDataSource
from .tickers import normalize_ticker

logger = logging.getLogger(__name__)

NY = ZoneInfo("America/New_York")
EOD_REFRESH_SECONDS = 300.0   # grouped-daily data changes once a day; don't refetch every poll
EOD_MAX_LOOKBACK_DAYS = 7     # long weekends + holidays
ERROR_LOG_INTERVAL = 60.0     # log a repeating poll error at most once a minute

# (price, timestamp_seconds | None, session_open | None)
Quote = tuple[float, float | None, float | None]


class MassiveDataSource(MarketDataSource):
    """MarketDataSource backed by the Massive (Polygon.io) REST API.

    Mode "snapshot" (Starter plan and above): one full-market snapshot call per poll.
    Mode "eod" (free Basic plan, entered automatically on a 403 NOT_AUTHORIZED):
    grouped-daily bars, refreshed every EOD_REFRESH_SECONDS.
    """

    def __init__(
        self,
        api_key: str,
        price_cache: PriceCache,
        poll_interval: float = 15.0,
        client: RESTClient | None = None,          # injectable for tests
    ) -> None:
        self._api_key = api_key
        self._cache = price_cache
        self._interval = poll_interval
        self._client = client
        self._tickers: list[str] = []
        self._task: asyncio.Task | None = None
        self.mode: str = "snapshot"
        # EOD-mode state: whole-market close maps for the latest and previous trading day
        self._eod_closes: dict[str, tuple[float, float | None]] = {}
        self._eod_prev_closes: dict[str, float] = {}
        self._eod_fetched_at = float("-inf")       # never; NOT 0.0 (monotonic starts near 0 at boot)
        self._last_error_log = float("-inf")

    # --- MarketDataSource ---

    async def start(self, tickers: list[str]) -> None:
        if self._client is None:
            self._client = RESTClient(api_key=self._api_key)
        self._tickers = list(dict.fromkeys(normalize_ticker(t) for t in tickers))
        await self._poll_once()  # prices exist (if the API has them) before start() returns
        self._task = asyncio.create_task(self._poll_loop(), name="massive-poller")
        logger.info("Massive poller started: %d tickers, %.1fs interval",
                    len(self._tickers), self._interval)

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("Massive poller stopped")

    async def add_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if ticker not in self._tickers:
            self._tickers.append(ticker)
            if self.mode == "eod":
                self._emit_eod([ticker])  # already in memory; no API call needed

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        self._tickers = [t for t in self._tickers if t != ticker]
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return list(self._tickers)

    # --- Polling ---

    async def _poll_loop(self) -> None:
        while True:
            await asyncio.sleep(self._interval)
            await self._poll_once()

    async def _poll_once(self) -> None:
        tickers = list(self._tickers)  # copy: the worker thread must not see later edits
        if not tickers or self._client is None:
            return
        try:
            if self.mode == "snapshot":
                snaps = await asyncio.to_thread(self._fetch_snapshots, tickers)
                quotes = {s.ticker: q for s in snaps if (q := _extract_price(s)) is not None}
                self._apply(quotes)
            else:
                if time.monotonic() - self._eod_fetched_at >= EOD_REFRESH_SECONDS:
                    await asyncio.to_thread(self._refresh_eod)
                self._emit_eod(tickers)
        except BadResponse as e:
            if self.mode == "snapshot" and "NOT_AUTHORIZED" in str(e):
                logger.warning("Massive plan has no snapshot access; using end-of-day prices")
                self.mode = "eod"
                await self._poll_once()
                return
            self._log_error("Massive poll failed: %s", e)
        except Exception as e:  # network errors, parsing bugs: never kill the loop
            self._log_error("Massive poll failed: %s", e)

    def _apply(self, quotes: dict[str, Quote]) -> None:
        """Write quotes for tickers that are *still* tracked (a remove may have raced the poll)."""
        live = set(self._tickers)
        for ticker, (price, ts, session_open) in quotes.items():
            if ticker in live:
                self._cache.update(ticker, price, timestamp=ts, session_open=session_open)

    def _emit_eod(self, tickers: list[str]) -> None:
        quotes: dict[str, Quote] = {}
        for t in tickers:
            if t in self._eod_closes:
                close, ts = self._eod_closes[t]
                quotes[t] = (close, ts, self._eod_prev_closes.get(t))
        self._apply(quotes)

    # --- Blocking SDK calls (run in a worker thread) ---

    def _fetch_snapshots(self, tickers: list[str]) -> list:
        return self._client.get_snapshot_all(market_type=SnapshotMarketType.STOCKS, tickers=tickers)

    def _fetch_grouped_daily(self, day: dt.date) -> list:
        return self._client.get_grouped_daily_aggs(date=day.isoformat(), adjusted=True)

    def _refresh_eod(self) -> None:
        """Load the latest trading day's closes and the trading day before it."""
        found: list[list] = []
        day = dt.datetime.now(NY).date()
        for _ in range(EOD_MAX_LOOKBACK_DAYS):
            bars = self._fetch_grouped_daily(day)
            if bars:
                found.append(bars)
                if len(found) == 2:
                    break
            day -= dt.timedelta(days=1)
        if not found:
            return  # keep whatever we had
        self._eod_closes = {
            b.ticker: (c, b.timestamp / 1000 if b.timestamp else None)
            for b in found[0] if (c := _positive(b.close)) is not None
        }
        self._eod_prev_closes = (
            {b.ticker: c for b in found[1] if (c := _positive(b.close)) is not None}
            if len(found) == 2 else {}
        )
        self._eod_fetched_at = time.monotonic()

    def _log_error(self, msg: str, *args) -> None:
        now = time.monotonic()
        if now - self._last_error_log >= ERROR_LOG_INTERVAL:
            self._last_error_log = now
            logger.error(msg, *args)


# _positive() and _extract_price() as in §9.3
```

### 9.5 Error handling

| Failure | Detected as | Behavior |
|---|---|---|
| Free-plan key on snapshot endpoint | `BadResponse` containing `NOT_AUTHORIZED` | One WARNING, switch to EOD mode, re-poll immediately |
| Bad key | `BadResponse` containing `Unknown API Key` | ERROR at most once/min; cache stays empty → trades get 409 `price_unavailable`; rest of app works |
| 429 / 5xx | SDK retries 3× internally, then `BadResponse` | ERROR at most once/min; last prices kept |
| Network down / DNS | `urllib3`/`OSError` | Same |
| Malformed snapshot | `_extract_price` → `None` | Ticker skipped this poll |
| Unknown ticker | Absent from response | Never cached; watchlist shows `null` price |
| Ticker dropped by 3:30 AM reset | Absent from response | Last cached price kept |

The poller never raises out of `_poll_once`, so neither `start()` nor the background task can crash the app. A bad key does not block startup.

### 9.6 The remove-during-poll race (why `_apply` filters)

The snapshot call takes ~100–500 ms in a worker thread. If `remove_ticker("TSLA")` runs while it's in flight, the current code would write TSLA back into the cache when the response arrives. That would resurrect a ticker the user just removed until the next removal, and the SSE stream would show it again. The new code copies the ticker list before the call and, after it, writes only tickers that are **still** in `self._tickers`.

Copying the list also fixes a smaller issue: today the live `self._tickers` list is handed to the thread while `add_ticker` may `append` to it.

### 9.7 Timeline: one paid-plan trading day (ET)

| Time | Snapshot shows | FinAle Bencosme shows |
|---|---|---|
| 00:00–03:30 | Yesterday's session | Yesterday's last trade; daily change vs. day-before close |
| 03:30 reset | `last_trade`, `min`, `day` zeroed | Previous close, flat (daily 0 %) |
| 04:00–09:30 | Pre-market trades in `last_trade` / `min` | Pre-market price, daily change vs. previous close |
| 09:30–16:00 | Regular session | Live (or 15-min delayed) price |
| 16:00–20:00 | After-hours in `last_trade` | After-hours price |

The `session_open` passed to the cache is always `prev_day.close`, so the baseline rolls over correctly at the reset without a process restart.

### 9.8 Required changes vs. current code

| # | Change | Why | Test impact |
|---|---|---|---|
| M1 | Timestamp from `last_trade.sip_timestamp / 1e9` (then `participant_timestamp`), and `min.timestamp / 1000` | `last_trade.timestamp` doesn't exist in the SDK; every price is stamped with poll time today (REVIEW.md, Medium) | Rewrite `test_timestamp_conversion` and `test_last_trade_preferred` with `TickerSnapshot.from_dict(...)` |
| M2 | Insert `min.close` after `last_trade.price` | Starter plan has no `last_trade`; pre-market prices freeze otherwise | New test (§14.2) |
| M3 | NOT_AUTHORIZED → EOD mode via grouped daily | A free key otherwise yields no prices at all, ever | New tests (§14.2) |
| M4 | Copy tickers before the thread call; `_apply` filters to live tickers | Removal race (§9.6) | New test (§14.2) |
| M5 | Throttle repeated poll errors to 1/min; optional injected `client` | Log spam every 15 s with a bad key; simpler tests | Existing tests keep working (`patch.object(source, "_fetch_snapshots", ...)` ignores the new argument) |
| F1 | `MASSIVE_POLL_SECONDS` in the factory (§8.2) | PLAN says configurable | `test_factory.py` additions |

None of these touch the simulator, the cache, the tracker or the SSE path.

### 9.9 [optional] Surfacing data freshness

`MassiveDataSource.mode` (`"snapshot"`/`"eod"`) plus the factory choice give a label: `simulator`, `massive`, `massive-eod`. Exposing it as `{"status": "ok", "market_data": "massive-eod"}` from `/api/health` would let the header show "EOD" or "Delayed". This is not in the PLAN contract, so it must stay additive (an extra key; the frontend must not depend on it).

---

## 10. GBM simulator — `simulator.py`, `seed_prices.py` [built]

The default source and the only one used in tests and E2E. Two classes: a pure, synchronous **engine** (`GBMSimulator`, unit-testable without an event loop) and an async **adapter** (`SimulatorDataSource`, lifecycle + cache I/O).

### 10.1 Seed data

```python
# app/market/seed_prices.py
SEED_PRICES: dict[str, float] = {
    "AAPL": 190.00, "GOOGL": 175.00, "MSFT": 420.00, "AMZN": 185.00, "TSLA": 250.00,
    "NVDA": 800.00, "META": 500.00, "JPM": 195.00, "V": 280.00, "NFLX": 600.00,
}

TICKER_PARAMS: dict[str, dict[str, float]] = {      # sigma = annual vol, mu = annual drift
    "AAPL": {"sigma": 0.22, "mu": 0.05}, "GOOGL": {"sigma": 0.25, "mu": 0.05},
    "MSFT": {"sigma": 0.20, "mu": 0.05}, "AMZN":  {"sigma": 0.28, "mu": 0.05},
    "TSLA": {"sigma": 0.50, "mu": 0.03}, "NVDA":  {"sigma": 0.40, "mu": 0.08},
    "META": {"sigma": 0.30, "mu": 0.05}, "JPM":   {"sigma": 0.18, "mu": 0.04},
    "V":    {"sigma": 0.17, "mu": 0.04}, "NFLX":  {"sigma": 0.35, "mu": 0.05},
}
DEFAULT_PARAMS: dict[str, float] = {"sigma": 0.25, "mu": 0.05}   # any other ticker

CORRELATION_GROUPS: dict[str, set[str]] = {
    "tech": {"AAPL", "GOOGL", "MSFT", "AMZN", "META", "NVDA", "NFLX"},
    "finance": {"JPM", "V"},
}
INTRA_TECH_CORR = 0.6
INTRA_FINANCE_CORR = 0.5
CROSS_GROUP_CORR = 0.3
TSLA_CORR = 0.3          # TSLA is in the tech set but "does its own thing"
```

### 10.2 The model

Each tick, for each ticker:

$$S_{t+\Delta t} = S_t \cdot \exp\!\Big(\big(\mu - \tfrac{1}{2}\sigma^2\big)\Delta t + \sigma\sqrt{\Delta t}\,Z\Big),\qquad \Delta t = \frac{0.5\ \text{s}}{252 \times 6.5 \times 3600\ \text{s}} \approx 8.48\times10^{-8}$$

- **Log-normal**: prices stay positive and moves scale with price.
- **Time in trading seconds**, so σ means a quoted annual volatility. AAPL's 1σ per tick ≈ $0.012; per minute ≈ 0.07 %.
- **Correlated shocks**: $Z = Lz$ with $z\sim N(0,I)$ and $L$ the Cholesky factor of the sector correlation matrix $C$ (ρ table in `MARKET_SIMULATOR.md` §3.2). $C = 0.3J + 0.3J_\text{tech} + 0.2J_\text{fin} + D$ with $D \ge 0.4I$, so it is positive definite for any mix of tickers and the Cholesky can never fail.
- **Events**: after the GBM move, with probability 0.001 per ticker per tick, multiply by $1 \pm U(0.02, 0.05)$. With 10 tickers at 2 ticks/s that's an event somewhere every ~50 s.

### 10.3 Engine

```python
class GBMSimulator:
    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600          # 5,896,800
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR           # ~8.48e-8

    def __init__(self, tickers: list[str], dt: float = DEFAULT_DT,
                 event_probability: float = 0.001) -> None:
        self._dt = dt
        self._event_prob = event_probability
        self._tickers: list[str] = []                    # order == correlation-matrix row
        self._prices: dict[str, float] = {}              # full precision
        self._params: dict[str, dict[str, float]] = {}
        self._cholesky: np.ndarray | None = None
        for ticker in tickers:
            self._add_ticker_internal(ticker)
        self._rebuild_cholesky()

    def step(self) -> dict[str, float]:
        n = len(self._tickers)
        if n == 0:
            return {}
        z = np.random.standard_normal(n)
        if self._cholesky is not None:
            z = self._cholesky @ z
        result: dict[str, float] = {}
        for i, ticker in enumerate(self._tickers):
            mu, sigma = self._params[ticker]["mu"], self._params[ticker]["sigma"]
            drift = (mu - 0.5 * sigma**2) * self._dt
            diffusion = sigma * math.sqrt(self._dt) * z[i]
            self._prices[ticker] *= math.exp(drift + diffusion)
            if random.random() < self._event_prob:                      # random event
                shock = random.uniform(0.02, 0.05) * random.choice([-1, 1])
                self._prices[ticker] *= 1 + shock
            result[ticker] = round(self._prices[ticker], 2)
        return result

    def add_ticker(self, ticker: str) -> None:
        if ticker in self._prices:
            return
        self._add_ticker_internal(ticker)
        self._rebuild_cholesky()

    def remove_ticker(self, ticker: str) -> None:
        if ticker not in self._prices:
            return
        self._tickers.remove(ticker)
        del self._prices[ticker]
        del self._params[ticker]
        self._rebuild_cholesky()

    def get_price(self, ticker: str) -> float | None: return self._prices.get(ticker)
    def get_tickers(self) -> list[str]:               return list(self._tickers)

    def _add_ticker_internal(self, ticker: str) -> None:
        if ticker in self._prices:
            return
        self._tickers.append(ticker)
        self._prices[ticker] = SEED_PRICES.get(ticker, random.uniform(50.0, 300.0))
        self._params[ticker] = TICKER_PARAMS.get(ticker, dict(DEFAULT_PARAMS))

    def _rebuild_cholesky(self) -> None:
        n = len(self._tickers)
        if n <= 1:
            self._cholesky = None
            return
        corr = np.eye(n)
        for i in range(n):
            for j in range(i + 1, n):
                corr[i, j] = corr[j, i] = self._pairwise_correlation(self._tickers[i], self._tickers[j])
        self._cholesky = np.linalg.cholesky(corr)

    @staticmethod
    def _pairwise_correlation(t1: str, t2: str) -> float:
        if t1 == "TSLA" or t2 == "TSLA":
            return TSLA_CORR
        if t1 in CORRELATION_GROUPS["tech"] and t2 in CORRELATION_GROUPS["tech"]:
            return INTRA_TECH_CORR
        if t1 in CORRELATION_GROUPS["finance"] and t2 in CORRELATION_GROUPS["finance"]:
            return INTRA_FINANCE_CORR
        return CROSS_GROUP_CORR
```

Usage:

```python
sim = GBMSimulator(["AAPL", "TSLA", "PYPL"])
sim.get_price("PYPL")     # e.g. 137.41 (random start, default params)
sim.step()                # {'AAPL': 190.01, 'TSLA': 249.97, 'PYPL': 137.42}
sim.add_ticker("JPM")     # Cholesky rebuilt (4×4)
```

### 10.4 Adapter

```python
class SimulatorDataSource(MarketDataSource):
    def __init__(self, price_cache: PriceCache, update_interval: float = 0.5,
                 event_probability: float = 0.001) -> None:
        self._cache = price_cache
        self._interval = update_interval
        self._event_prob = event_probability
        self._sim: GBMSimulator | None = None
        self._task: asyncio.Task | None = None

    async def start(self, tickers: list[str]) -> None:
        self._sim = GBMSimulator(tickers=tickers, event_probability=self._event_prob)
        for ticker in tickers:                                  # seed: prices exist immediately
            price = self._sim.get_price(ticker)
            if price is not None:
                self._cache.update(ticker=ticker, price=price)
        self._task = asyncio.create_task(self._run_loop(), name="simulator-loop")

    async def stop(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def add_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if self._sim:
            self._sim.add_ticker(ticker)
            price = self._sim.get_price(ticker)
            if price is not None:
                self._cache.update(ticker=ticker, price=price)  # priced immediately

    async def remove_ticker(self, ticker: str) -> None:
        ticker = normalize_ticker(ticker)
        if self._sim:
            self._sim.remove_ticker(ticker)
        self._cache.remove(ticker)

    def get_tickers(self) -> list[str]:
        return self._sim.get_tickers() if self._sim else []

    async def _run_loop(self) -> None:
        while True:
            try:
                if self._sim:
                    for ticker, price in self._sim.step().items():
                        self._cache.update(ticker=ticker, price=price)
            except Exception:
                logger.exception("Simulator step failed")      # never kill the loop
            await asyncio.sleep(self._interval)
```

The simulator never passes `session_open`, so the cache pins each ticker's baseline to its first price: the seed, or the random start for a new ticker. "Daily change %" therefore means "since this ticker started being simulated" (PLAN §6), and resets if a ticker is removed and re-added.

### 10.5 Behavior to be aware of

| Behavior | Consequence | Knob |
|---|---|---|
| Events dominate volatility (~10 %/h per ticker vs ~0.5 %/h GBM for AAPL) | Visible winners/losers within minutes — good for the demo; prices wander far over a long run | `event_probability` (0.0002 = calmer) |
| ~30 % of AAPL ticks round to "flat" | Realistic tape; frontend must not flash on `direction == "flat"` | — |
| Prices are not persisted | Restart → seeds again; unrealized P&L on old positions jumps | Out of scope |
| `start()` and `add_ticker()` write to the cache synchronously | Simulator mode never returns `price_unavailable` | — |

### 10.6 [optional] Injectable RNG for determinism

The engine uses global `np.random` and `random`, so tests must seed both and can couple to each other. A small backwards-compatible refactor:

```python
def __init__(self, tickers, dt=DEFAULT_DT, event_probability=0.001,
             rng: np.random.Generator | None = None) -> None:
    self._rng = rng or np.random.default_rng()
    ...

# step():
z = self._rng.standard_normal(n)
...
if self._rng.random() < self._event_prob:
    shock = self._rng.uniform(0.02, 0.05) * self._rng.choice([-1, 1])

# _add_ticker_internal():
self._prices[ticker] = SEED_PRICES.get(ticker) or float(self._rng.uniform(50.0, 300.0))
```

Then `GBMSimulator(["AAPL"], rng=np.random.default_rng(42))` is fully reproducible. Existing tests that call `np.random.seed()` would need to pass an `rng` instead.

---

## 11. SSE stream — `stream.py` [built]

```python
# app/market/stream.py
def create_stream_router(price_cache: PriceCache) -> APIRouter:
    router = APIRouter(prefix="/api/stream", tags=["streaming"])   # fresh router per call

    @router.get("/prices")
    async def stream_prices(request: Request) -> StreamingResponse:
        return StreamingResponse(
            _generate_events(price_cache, request),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "Connection": "keep-alive",
                     "X-Accel-Buffering": "no"},
        )

    return router


async def _generate_events(price_cache: PriceCache, request: Request,
                           interval: float = 0.5) -> AsyncGenerator[str, None]:
    yield "retry: 1000\n\n"                          # browser reconnects after 1 s
    last_version = -1
    try:
        while True:
            if await request.is_disconnected():
                break
            current_version = price_cache.version
            if current_version != last_version:
                last_version = current_version
                data = {t: u.to_dict() for t, u in price_cache.get_all().items()}
                yield f"data: {json.dumps(data)}\n\n"   # sent even when {} so removals propagate
            await asyncio.sleep(interval)
    except asyncio.CancelledError:
        pass
```

### 11.1 Wire format

```
retry: 1000

data: {"AAPL": {"ticker": "AAPL", "price": 190.52, "previous_price": 190.41, "session_open": 190.0, "timestamp": 1764200000.123, "change": 0.11, "change_percent": 0.0578, "daily_change": 0.52, "daily_change_percent": 0.2737, "direction": "up"}, "GOOGL": {...}}

data: {"AAPL": {...}, "GOOGL": {...}}

```

- Every event is a **full snapshot** of all tracked tickers, never a delta. A client that reconnects (or misses events) is correct after one message, and a ticker missing from an event has been removed.
- `last_version = -1` means a new or reconnected client receives the current snapshot immediately.
- No `id:`/`Last-Event-ID` replay is needed because of the full-snapshot design.

### 11.2 Client usage (for the frontend agent)

```ts
const es = new EventSource("/api/stream/prices");
es.onopen = () => setStatus("connected");                       // green dot
es.onerror = () => setStatus(es.readyState === EventSource.CLOSED ? "disconnected" : "reconnecting");
es.onmessage = (ev) => {
  const snapshot: Record<string, PriceUpdate> = JSON.parse(ev.data);
  // 1. replace price map with snapshot (tickers absent = removed)
  // 2. per ticker: if direction !== "flat", trigger the flash class
  // 3. append {time: Math.floor(timestamp), value: price} to the sparkline/chart buffer,
  //    keeping the last value per whole second (Lightweight Charts needs unique ascending times)
};
```

### 11.3 Cost

Per client: one `version` read every 500 ms, plus one `json.dumps` of ~10 small dicts when it changed (~2 KB). Disconnect detection is at most 500 ms late. This is fine for the single-user design. A future multi-user version could serialize once per version and fan out, without changing the wire format.

---

## 12. Wiring into FastAPI and consumers [to build with the app]

The market package is done; these are the integration points the Backend agent builds in `app/main.py` and the route modules. Dependencies to add: `python-dotenv` (and `litellm` for chat).

### 12.1 Lifespan (PLAN §7 startup order)

```python
# app/main.py
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2] / ".env")   # project root; real env vars win (override=False)

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from app.market import MarketTracker, PriceCache, create_market_data_source, create_stream_router

cache = PriceCache()
tracker = MarketTracker(create_market_data_source(cache))   # factory runs AFTER load_dotenv


@asynccontextmanager
async def lifespan(app: FastAPI):
    db = init_db()                                           # (1) create + seed if needed
    watched = db.watchlist_tickers()                         # (2)
    held = db.position_tickers()
    await tracker.start(watched=watched, held=held)          # (3) prices exist after this
    record_snapshot(db, cache)                               # (4) uses cache.get_price
    snapshot_task = asyncio.create_task(snapshot_loop(db, cache), name="portfolio-snapshots")  # (5)
    app.state.cache, app.state.tracker, app.state.db = cache, tracker, db
    try:
        yield
    finally:                                                 # reverse order
        snapshot_task.cancel()
        await tracker.stop()
        db.close()


app = FastAPI(lifespan=lifespan)
app.include_router(create_stream_router(cache))              # all /api/* routers first ...
# app.include_router(portfolio_router); app.include_router(watchlist_router); ...
app.mount("/", StaticFiles(directory="static", html=True), name="static")   # ... static last
```

Request-time access via dependencies keeps routes testable:

```python
def get_cache(request: Request) -> PriceCache:      return request.app.state.cache
def get_tracker(request: Request) -> MarketTracker: return request.app.state.tracker
```

### 12.2 Error mapping

```python
from app.market import InvalidTickerError

@app.exception_handler(InvalidTickerError)
async def invalid_ticker(_, exc: InvalidTickerError):
    return JSONResponse(status_code=400,
                        content={"error": {"code": "invalid_ticker", "message": str(exc)}})
```

### 12.3 Watchlist routes

```python
@router.get("/api/watchlist")
def list_watchlist(db=Depends(get_db), cache=Depends(get_cache)):
    return {"tickers": [watchlist_entry(row.ticker, row.added_at, cache) for row in db.watchlist()]}

@router.post("/api/watchlist", status_code=201)
async def add(body: AddTicker, db=Depends(get_db), cache=Depends(get_cache),
              tracker=Depends(get_tracker)):
    ticker = validate_ticker(body.ticker)            # 400 invalid_ticker
    row = db.add_watchlist(ticker)                   # IntegrityError → 409 already_exists
    await tracker.watch(ticker)                      # simulator: priced now; Massive: next poll
    return watchlist_entry(ticker, row.added_at, cache)

@router.delete("/api/watchlist/{ticker}", status_code=204)
async def remove(ticker: str, db=Depends(get_db), tracker=Depends(get_tracker)):
    ticker = validate_ticker(ticker)
    if not db.remove_watchlist(ticker):
        raise ApiError("not_found", 404, f"{ticker} is not on the watchlist")
    await tracker.unwatch(ticker)                    # keeps streaming if held

def watchlist_entry(ticker: str, added_at: str, cache: PriceCache) -> dict:
    u = cache.get(ticker)
    return {"ticker": ticker,
            "price": u.price if u else None,
            "session_open": u.session_open if u else None,
            "daily_change_percent": u.daily_change_percent if u else None,
            "added_at": added_at}
```

### 12.4 Trade service (shared by manual trades and LLM actions)

```python
async def execute_trade(ticker: str, side: str, quantity: float, *, db, cache, tracker) -> dict:
    if side not in ("buy", "sell"):
        raise ApiError("invalid_side", 400, ...)
    quantity = round(float(quantity), 4)
    if quantity <= 0:
        raise ApiError("invalid_quantity", 400, ...)
    ticker = validate_ticker(ticker)                       # 400 invalid_ticker

    await tracker.hold(ticker)                             # ensure the source tracks it
    try:
        price = cache.get_price(ticker)                    # fill price = cached price
        if price is None:
            raise ApiError("price_unavailable", 409, f"No price for {ticker} yet")
        trade, position_closed = db.apply_trade(ticker, side, quantity, price)  # one transaction;
                                                           # raises insufficient_cash / _shares
    except ApiError:
        if not db.has_position(ticker):
            await tracker.release(ticker)                  # undo the speculative hold
        raise
    if position_closed:
        await tracker.release(ticker)                      # still streams if on the watchlist
    record_snapshot(db, cache)
    return trade
```

### 12.5 Portfolio valuation and LLM context

```python
def value_portfolio(db, cache) -> dict:
    positions = []
    for p in db.positions():
        current = cache.get_price(p.ticker) or p.avg_cost          # PLAN §8 fallback
        mv = p.quantity * current
        pnl = (current - p.avg_cost) * p.quantity
        positions.append({"ticker": p.ticker, "quantity": p.quantity, "avg_cost": p.avg_cost,
                          "current_price": current, "market_value": round(mv, 2),
                          "unrealized_pnl": round(pnl, 2),
                          "unrealized_pnl_percent": round((current / p.avg_cost - 1) * 100, 3)})
    ...

def llm_market_context(db, cache) -> str:
    lines = []
    for t in db.watchlist_tickers():
        u = cache.get(t)
        lines.append(f"{t}: ${u.price:.2f} ({u.daily_change_percent:+.2f}% today)" if u
                     else f"{t}: no price yet")
    return "\n".join(lines)
```

### 12.6 Rules for consumers

- Read prices **only** from `PriceCache`. Never call a source.
- Never call `add_ticker`/`remove_ticker`; use `MarketTracker`.
- Use `daily_change_percent` for "today", never `change_percent` / `previous_price`.
- Treat a missing cache entry as normal (Massive before the first poll, unknown symbols).

---

## 13. Concurrency model

Everything runs on one asyncio event loop, except Massive's SDK calls, which run in the default thread pool.

| Actor | Runs on | Touches |
|---|---|---|
| Simulator loop | event loop, every 0.5 s | `GBMSimulator` state, `cache.update` |
| Massive poll | event loop; SDK call in `to_thread` worker | worker: network only (gets a **copy** of the ticker list). Loop: parsing, `cache.update` |
| `MarketTracker` | event loop, under `asyncio.Lock` | source `add_ticker`/`remove_ticker` |
| SSE generators (1 per client) | event loop | `cache.version`, `cache.get_all` |
| Route handlers | event loop (async) or threadpool (sync `def`) | `cache.get*` |

Why this is safe:
- `GBMSimulator` is only touched from the event loop, and `step()` contains no `await`, so add/remove can never interleave with a step.
- `PriceCache` uses a `threading.Lock` because sync FastAPI handlers run in a threadpool. Reads of `version` are a single int load (atomic on CPython; on free-threaded builds a stale read only delays one push by 500 ms).
- In Massive mode, cache writes happen back on the loop after `await to_thread(...)` returns, and `_apply` re-checks membership at that point (§9.6).

---

## 14. Testing

### 14.1 Existing suite (101 tests, `uv run --extra dev pytest`)

| File | Covers |
|---|---|
| `test_models.py` | `PriceUpdate` math, direction, `to_dict` shape |
| `test_cache.py` | update/get/remove, version bumps, rounding, first-update flat |
| `test_simulator.py` | GBM engine: positivity, rounding, seeds, unknown tickers, add/remove, correlation rules, Cholesky |
| `test_simulator_source.py` | adapter lifecycle, cache seeding, loop survives failure, custom interval |
| `test_factory.py` | env-var selection |
| `test_massive.py` | poll → cache, malformed skip, errors don't crash, add/remove/normalize, stop idempotent |
| `test_session_and_tracking.py` | session baseline, ticker validation, tracker union/queuing, `_extract_price`, fresh SSE router |

### 14.2 [change] Tests for the Massive changes

Build snapshots from the real SDK models so tests exercise the true attribute names:

```python
import datetime as dt
from unittest.mock import MagicMock

from massive.exceptions import BadResponse
from massive.rest.models import GroupedDailyAgg, TickerSnapshot

from app.market import PriceCache
from app.market.massive_client import NY, MassiveDataSource, _extract_price

S = TickerSnapshot.from_dict


def test_last_trade_uses_sip_timestamp_ns():
    snap = S({"ticker": "AAPL", "lastTrade": {"p": 190.2, "t": 1_700_000_000_000_000_000},
              "prevDay": {"c": 189}})
    assert _extract_price(snap) == (190.2, 1_700_000_000.0, 189.0)


def test_minute_bar_before_day_close():          # Starter plan, pre-market
    snap = S({"ticker": "AAPL", "min": {"c": 190.1, "t": 1_700_000_000_000},
              "day": {"c": 0}, "prevDay": {"c": 189}})
    assert _extract_price(snap) == (190.1, 1_700_000_000.0, 189.0)


async def test_not_authorized_switches_to_eod_mode():
    today = dt.datetime.now(NY).date()

    def grouped(date, adjusted):
        age = (today - dt.date.fromisoformat(date)).days
        if age == 1:
            return [GroupedDailyAgg.from_dict({"T": "AAPL", "c": 191, "t": 1}),
                    GroupedDailyAgg.from_dict({"T": "MSFT", "c": 420, "t": 1})]
        if age == 3:
            return [GroupedDailyAgg.from_dict({"T": "AAPL", "c": 190}),
                    GroupedDailyAgg.from_dict({"T": "MSFT", "c": 400})]
        return []                                 # today + a holiday: no data

    client = MagicMock()
    client.get_snapshot_all.side_effect = BadResponse('{"status":"NOT_AUTHORIZED"}')
    client.get_grouped_daily_aggs.side_effect = grouped
    cache = PriceCache()
    source = MassiveDataSource("k", cache, poll_interval=60, client=client)

    await source.start(["aapl"])
    assert source.mode == "eod"
    u = cache.get("AAPL")
    assert (u.price, u.session_open) == (191, 190)

    calls = client.get_grouped_daily_aggs.call_count
    await source.add_ticker("MSFT")               # priced from memory
    assert cache.get("MSFT").daily_change_percent == 5.0
    await source._poll_once()
    assert client.get_grouped_daily_aggs.call_count == calls   # no refetch within 300 s
    await source.stop()


async def test_ticker_removed_during_poll_is_not_resurrected():
    cache, client = PriceCache(), MagicMock()
    source = MassiveDataSource("k", cache, client=client)
    source._tickers = ["AAPL"]

    def slow_snapshot(**_):
        source._tickers = []                      # remove_ticker() lands mid-request
        return [S({"ticker": "AAPL", "lastTrade": {"p": 1.0}})]

    client.get_snapshot_all.side_effect = slow_snapshot
    await source._poll_once()
    assert "AAPL" not in cache


async def test_repeated_errors_are_throttled(caplog):
    client = MagicMock()
    client.get_snapshot_all.side_effect = BadResponse('{"message":"Unknown API Key"}')
    source = MassiveDataSource("k", PriceCache(), client=client)
    source._tickers = ["AAPL"]
    for _ in range(5):
        await source._poll_once()
    assert sum("Massive poll failed" in r.message for r in caplog.records) == 1
```

All five were run against the §9.4 prototype and pass with `massive` 2.2.0.

### 14.3 Test double for app-level tests

Route tests (portfolio, watchlist, chat) need exact prices. Use a fake source behind the real tracker and cache:

```python
class FakeSource(MarketDataSource):
    def __init__(self, cache: PriceCache, prices: dict[str, float]):
        self.cache, self.prices, self.tickers = cache, prices, set()

    async def start(self, tickers):
        for t in tickers:
            await self.add_ticker(t)

    async def stop(self): pass

    async def add_ticker(self, t):
        self.tickers.add(t)
        if t in self.prices:                       # tickers not in `prices` behave like Massive unknowns
            self.cache.update(t, self.prices[t])

    async def remove_ticker(self, t):
        self.tickers.discard(t)
        self.cache.remove(t)

    def get_tickers(self):
        return sorted(self.tickers)

# fixture
cache = PriceCache()
tracker = MarketTracker(FakeSource(cache, {"AAPL": 100.0, "MSFT": 200.0}))
# then: buy 10 AAPL → cash 10_000 - 1_000; buy 1 ZZZZ → 409 price_unavailable and ZZZZ not tracked
```

### 14.4 SSE test without a server

Drive the generator directly with a fake request (verified):

```python
class FakeRequest:
    client = None
    def __init__(self): self.disconnected = False
    async def is_disconnected(self): return self.disconnected

async def test_sse_sends_snapshot_then_removal():
    cache = PriceCache()
    cache.update("AAPL", 190.0)
    req = FakeRequest()
    gen = _generate_events(cache, req, interval=0)
    assert await anext(gen) == "retry: 1000\n\n"
    assert json.loads((await anext(gen))[6:])["AAPL"]["price"] == 190.0
    cache.remove("AAPL")
    assert json.loads((await anext(gen))[6:]) == {}          # removal pushed as empty snapshot
    req.disconnected = True
    with pytest.raises(StopAsyncIteration):
        await anext(gen)
```

### 14.5 [optional] Statistical simulator tests

With `event_probability=0` and a fixed seed: realized per-tick log-return σ ≈ $\sigma\sqrt{\Delta t}$ (within ~5 % over 20k steps); sample correlation of AAPL/MSFT log returns ≈ 0.6; with `event_probability=1`, every jump lies in 2–5 %.

### 14.6 E2E

Simulator only, `LLM_MOCK=true` (PLAN §12). Never hard-code a price: read the fill price from the trade response or the UI and assert relative changes.

---

## 15. Configuration reference

| Setting | Where | Default | Notes |
|---|---|---|---|
| `MASSIVE_API_KEY` | env | empty → simulator | Any non-blank value selects Massive |
| `MASSIVE_POLL_SECONDS` | env **[change]** | 15 | Min 2; free tier must stay ≥ 12 |
| Simulator tick | `SimulatorDataSource(update_interval=)` | 0.5 s | If changed, also pass `dt = interval / TRADING_SECONDS_PER_YEAR` so σ keeps its meaning |
| Event probability | `SimulatorDataSource(event_probability=)` | 0.001 | Per ticker per tick |
| SSE push cadence | `_generate_events(interval=)` | 0.5 s | |
| SSE reconnect | `retry:` line | 1000 ms | |
| EOD refresh | `EOD_REFRESH_SECONDS` **[change]** | 300 s | Only in Massive EOD mode |
| Error log throttle | `ERROR_LOG_INTERVAL` **[change]** | 60 s | |

---

## 16. Implementation checklist

The unified API, simulator, cache, tracker, validation and SSE are done. Remaining market-data work, in order:

1. **`massive_client.py`**: apply M1–M5 (§9.8) by replacing the module with §9.4 + §9.3.
2. **`factory.py`**: `MASSIVE_POLL_SECONDS` (§8.2); add it to `.env.example` and PLAN §5.
3. **Tests**: rewrite `test_timestamp_conversion` and `test_last_trade_preferred` with SDK models; add §14.2 and §14.4. Then `uv run --extra dev pytest` and `ruff check`.
4. **Docs**: update `MARKET_DATA_SUMMARY.md` (Massive modes, test count) and mark `MARKET_INTERFACE.md` §8 items as done.
5. **With the app build** (Backend agent): `load_dotenv` before the factory, lifespan order (§12.1), the `InvalidTickerError` handler, the trade service's hold/release pattern (§12.4).
6. **Optional**: `/api/health` market-data label (§9.9), injectable RNG (§10.6), statistical tests (§14.5).
