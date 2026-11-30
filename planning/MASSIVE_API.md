# Massive API Reference (formerly Polygon.io)

Research notes on the Massive REST API for retrieving **real-time (or delayed) and end-of-day stock prices for many tickers at once**, as used by FinAle Bencosme's optional `MassiveDataSource`.

Researched 2026-11-29 against:
- The official docs at `massive.com/docs` (pages listed under [Sources](#sources))
- The installed Python SDK, `massive` **2.2.0** (`backend/.venv/Lib/site-packages/massive/`). All SDK signatures and model attributes below were read from that source.

> **Most important finding.** The multi-ticker snapshot endpoint (the one FinAle Bencosme polls) is **not included in the free Stocks Basic plan**. Basic keys get end-of-day data only: the previous-day bar and the grouped daily summary. See [Plans and data recency](#2-plans-and-data-recency) and [Choosing an endpoint](#5-choosing-an-endpoint-for-finally).

---

## 1. Overview

| Item | Value |
|---|---|
| Company | Massive (Polygon.io rebranded as Massive; existing accounts and keys keep working) |
| REST base URL | `https://api.massive.com` (SDK default). `https://api.polygon.io` is still served in parallel during the transition |
| Auth | `Authorization: Bearer <API_KEY>` header (the SDK does this), or `?apiKey=<API_KEY>` query param |
| Python SDK | `massive` on PyPI (`uv add massive`); FinAle Bencosme pins `massive>=1.0.0`, and 2.2.0 is installed |
| SDK env var | `RESTClient()` reads `MASSIVE_API_KEY` automatically if `api_key` is not passed |
| Response format | JSON. Abbreviated keys (`c`, `o`, `t`, …) that the SDK maps to readable attributes |
| Ticker case | Case-sensitive. Always send uppercase (FinAle Bencosme's `validate_ticker()` guarantees this) |

---

## 2. Plans and data recency

Each endpoint's docs page has an official per-plan recency table. Prices come from third-party pricing aggregators, so check `massive.com/pricing` before relying on them.

| Stocks plan | ~Price (unverified) | Full-market / unified snapshot | `lastTrade` in snapshot | `lastQuote` in snapshot | Previous-day bar / grouped daily |
|---|---|---|---|---|---|
| **Basic** (free) | $0 | **Not included** | n/a | n/a | End-of-day |
| **Starter** | ~$29/mo | 15-min delayed | **absent** | present | 15-min delayed |
| **Developer** | ~$79/mo | 15-min delayed | present | **absent** | 15-min delayed |
| **Advanced** | ~$199/mo | Real-time | present | present | Real-time |
| **Business** | custom | Real-time (+ `fmv`) | present | present | Real-time |

Grouped-daily history depth: Basic 2 years, Starter 5, Developer 10, Advanced/Business all (back to 2003-09-10).

### Rate limits

- **Free (Basic): 5 requests/minute.** This figure is consistent across third-party sources and in the original project plan. The official pages I read don't state a rate limit.
- **Paid plans:** widely reported as unlimited, with a soft recommendation to stay under ~100 req/s.
- A 429 response means you are over the limit. The SDK retries it automatically (see [Errors](#7-errors-and-retries)).

**FinAle Bencosme implication:** a 15-second poll interval is 4 requests/minute, which fits the free tier. But the free tier can't call the snapshot endpoint, so the free-tier path has to use the EOD endpoints (§4.4, §4.5).

---

## 3. Client setup

```python
from massive import RESTClient

client = RESTClient()                      # reads MASSIVE_API_KEY from the environment
client = RESTClient(api_key="...")         # or pass explicitly

# Full constructor (massive 2.2.0 defaults shown)
client = RESTClient(
    api_key=None,            # falls back to os.getenv("MASSIVE_API_KEY"); AuthError if still None
    connect_timeout=10.0,
    read_timeout=10.0,
    retries=3,               # urllib3 Retry on 413/429/499/500/502/503/504, backoff_factor=0.1
    base="https://api.massive.com",
    pagination=True,         # list_* methods follow next_url automatically
    verbose=False,
    trace=False,             # logs request URLs/headers (API key redacted)
)
```

**The client is synchronous** (urllib3). In an asyncio app, call it with `await asyncio.to_thread(...)` so it never blocks the event loop. FinAle Bencosme's poller already does this.

---

## 4. Endpoints

### 4.1 Full Market Snapshot: many tickers, one call (primary real-time endpoint)

`GET /v2/snapshot/locale/us/markets/stocks/tickers?tickers=AAPL,MSFT,TSLA`

| Query param | Notes |
|---|---|
| `tickers` | Comma-separated, case-sensitive. **Omitted or empty means the entire market** (10,000+ tickers, a large payload). Always pass it |
| `include_otc` | Default `false` |

Plans: Starter and above (delayed below Advanced). Returns `{"status": "OK", "count": N, "tickers": [...]}`. A requested ticker the API doesn't know is simply **absent** from `tickers`; there is no per-ticker error.

**Raw REST (httpx):**
```python
import httpx, os

resp = httpx.get(
    "https://api.massive.com/v2/snapshot/locale/us/markets/stocks/tickers",
    params={"tickers": "AAPL,MSFT,TSLA"},
    headers={"Authorization": f"Bearer {os.environ['MASSIVE_API_KEY']}"},
    timeout=10,
)
resp.raise_for_status()
for t in resp.json()["tickers"]:
    print(t["ticker"], t.get("lastTrade", {}).get("p"), t["prevDay"]["c"], t["todaysChangePerc"])
```

**SDK:**
```python
from massive import RESTClient
from massive.rest.models import SnapshotMarketType

client = RESTClient()
snaps = client.get_snapshot_all(
    market_type=SnapshotMarketType.STOCKS,   # or "stocks"
    tickers=["AAPL", "MSFT", "TSLA"],        # list is joined with commas by the SDK
)
for s in snaps:                              # list[TickerSnapshot]
    lt = s.last_trade
    print(s.ticker,
          lt.price if lt else None,          # last trade price
          s.prev_day.close if s.prev_day else None,
          s.todays_change_percent)           # already a percentage (-0.601 means -0.601%)
```

**Per-ticker JSON (abridged from the official sample) and SDK attribute names:**
```json
{
  "ticker": "BCAT",
  "day":     {"o": 20.64, "h": 20.64, "l": 20.506, "c": 20.506, "v": 37216, "vw": 20.616},
  "prevDay": {"o": 20.79, "h": 21, "l": 20.5, "c": 20.63, "v": 292738, "vw": 20.6939},
  "min":     {"av": 37216, "o": 20.506, "h": 20.506, "l": 20.506, "c": 20.506, "v": 5000, "vw": 20.5105, "n": 1, "t": 1684428600000},
  "lastTrade": {"c": [14, 41], "i": "71675577320245", "p": 20.506, "s": 2416, "t": 1605192894630916600, "x": 4},
  "lastQuote": {"P": 20.6, "S": 22, "p": 20.5, "s": 13, "t": 1605192959994246100},
  "todaysChange": -0.124,
  "todaysChangePerc": -0.601,
  "updated": 1605192894630916600
}
```

| JSON | SDK (`TickerSnapshot`) | Meaning | Units |
|---|---|---|---|
| `ticker` | `.ticker` | Symbol | |
| `day` | `.day` (`Agg`: `open/high/low/close/volume/vwap`) | Today's regular-session bar | USD |
| `prevDay` | `.prev_day` (`Agg`) | Previous session's bar. **`prev_day.close` is the previous close** | USD |
| `min` | `.min` (`MinuteSnapshot`: `close`, `accumulated_volume`, `timestamp`, …) | Latest minute bar | `t` in **ms** |
| `lastTrade.p` | `.last_trade.price` | Last trade price | USD |
| `lastTrade.t` | `.last_trade.sip_timestamp` | When the SIP received the trade | **nanoseconds** |
| `lastQuote.p` / `.P` | `.last_quote.bid_price` / `.ask_price` | NBBO bid/ask | USD |
| `lastQuote.t` | `.last_quote.sip_timestamp` | | **ns** |
| `todaysChange` | `.todays_change` | Last trade minus `prevDay.c` | USD |
| `todaysChangePerc` | `.todays_change_percent` | Percent vs. `prevDay.c` (already ×100) | % |
| `updated` | `.updated` | Last update | ns (per sample) |

> ⚠️ **SDK naming gotchas** (these tripped up earlier docs and code):
> - The stock `Agg` model has **no** `previous_close`, `change` or `change_percent`. The previous close is `prev_day.close`, and the change is `todays_change` / `todays_change_percent` on the snapshot itself.
> - `LastTrade` has **no** `timestamp` attribute. Use `sip_timestamp` (or `participant_timestamp`), in **nanoseconds**: divide by `1e9` for Unix seconds.
> - `last_trade` / `last_quote` are `None` when your plan excludes them (Starter has no `last_trade`).

### 4.2 Single Ticker Snapshot

`GET /v2/snapshot/locale/us/markets/stocks/tickers/{ticker}`. Same object as §4.1, for one ticker. Useful for a detail view; don't use it in a polling loop (one call per ticker).

```python
snap = client.get_snapshot_ticker(SnapshotMarketType.STOCKS, "AAPL")
print(snap.last_trade.price, snap.day.high, snap.day.low)
```

### 4.3 Unified Snapshot (v3): multi-asset, up to 250 tickers

`GET /v3/snapshot?ticker.any_of=AAPL,MSFT&limit=250`

- `ticker.any_of`: up to **250** tickers; `limit` default 10, max 250 (paginates via `next_url`, which the SDK follows)
- Per result: `ticker`, `type`, `market_status` (`open`, `closed`, `early_trading`, `late_trading`, `overnight_trading`), `last_trade`, `last_quote`, `session` (`price`, `change`, `change_percent`, `open`, `high`, `low`, `close`, `previous_close`, `early_trading_change`, `late_trading_change`, …)
- **Unknown tickers come back as an entry with `"error": "NOT_FOUND", "message": "Ticker not found."`**. This is the only snapshot endpoint that tells you a ticker doesn't exist.
- If an asset hasn't traded yet this session, price and change fields are *omitted* (not 0)
- Same plan gating as §4.1

```python
# SDK default limit is 10 per page (pagination follows next_url); use 250 to get one page
for s in client.list_universal_snapshots(ticker_any_of=["AAPL", "MSFT", "ZZZZ"], limit=250):
    if s.error:
        print(s.ticker, "->", s.error)              # ZZZZ -> NOT_FOUND
    else:
        print(s.ticker, s.session.price, s.session.previous_close, s.market_status)
```

A reasonable alternative to §4.1. FinAle Bencosme stays on v2 because its shape is stable and already handled.

### 4.4 Previous Day Bar: EOD for one ticker (all plans, including free)

`GET /v2/aggs/ticker/{ticker}/prev?adjusted=true`

```json
{"ticker": "AAPL", "status": "OK", "resultsCount": 1, "adjusted": true,
 "results": [{"T": "AAPL", "o": 150.0, "h": 155.0, "l": 149.0, "c": 154.5, "v": 1000000, "vw": 152.1, "n": 812345, "t": 1672531200000}]}
```
`t` is Unix **ms** (start of the bar).

```python
bars = client.get_previous_close_agg("AAPL")   # list[PreviousCloseAgg]
print(bars[0].close)
```

One call per ticker, so 10 tickers at 5 req/min takes 2 minutes. Use it for one-off lookups, not for polling a watchlist on the free tier.

### 4.5 Daily Market Summary (Grouped Daily): EOD for **every** ticker in one call (all plans)

`GET /v2/aggs/grouped/locale/us/market/stocks/{YYYY-MM-DD}?adjusted=true&include_otc=false`

Returns one OHLCV bar per US stock for that date: `results[]` of `{T, o, h, l, c, v, vw, n, t}` (`t` in ms). **This is the free tier's multi-ticker endpoint:** one request covers the entire watchlist. Filter client-side.

Non-trading days (weekends, holidays) and "today" before the close (on Basic) return `resultsCount: 0`. Walk back until you find data:

```python
import datetime as dt

def latest_eod_closes(client, tickers: set[str], max_lookback: int = 7) -> tuple[dt.date, dict[str, float]]:
    """Most recent trading day's close for each requested ticker (1 API call per day probed)."""
    day = dt.date.today()
    for _ in range(max_lookback):
        bars = client.get_grouped_daily_aggs(date=day.isoformat(), adjusted=True)
        if bars:
            return day, {b.ticker: b.close for b in bars if b.ticker in tickers and b.close}
        day -= dt.timedelta(days=1)
    return day, {}

# Previous close = the close of the trading day before that one (a second call).
```

### 4.6 Daily Open/Close: one ticker, one date

`GET /v1/open-close/{ticker}/{date}` returns `open`, `close`, `high`, `low`, `preMarket`, `afterHours`, `volume`.

```python
r = client.get_daily_open_close_agg("AAPL", "2026-11-27")
print(r.open, r.close, r.pre_market, r.after_hours)
```

### 4.7 Aggregates (historical bars)

`GET /v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}`. Not needed for live prices; useful if FinAle Bencosme ever back-fills charts.

```python
for a in client.list_aggs("AAPL", 1, "minute", "2026-11-27", "2026-11-27", limit=50000):
    print(a.timestamp, a.close)                 # timestamp in ms
```

### 4.8 Last Trade / Last Quote (per ticker)

`GET /v2/last/trade/{ticker}` and `GET /v2/last/nbbo/{ticker}`. Real-time trade/quote plans only, and one call per ticker. Prefer the snapshot.

```python
t = client.get_last_trade("AAPL");  print(t.price, t.size, t.sip_timestamp)   # ns
q = client.get_last_quote("AAPL");  print(q.bid_price, q.ask_price)
```

---

## 5. Choosing an endpoint for FinAle Bencosme

| Need | Paid key (Starter+) | Free key (Basic) |
|---|---|---|
| Live-ish price for N tickers | §4.1 snapshot, 1 call per poll | Not available. Use §4.5 grouped daily (latest EOD close), 1 call per poll |
| Session reference price ("daily change" baseline) | `prev_day.close` from the snapshot | Close of the trading day *before* the latest grouped-daily day |
| Does ticker X exist? | §4.3 unified snapshot returns `NOT_FOUND` | §4.5: absent from grouped results |

**Price selection from a v2 snapshot**, in order of preference (each must be > 0):
1. `last_trade.price`: most recent trade. Absent on Starter, and 0 right after the daily reset
2. `min.close`: latest minute bar. Works on Starter and includes pre-market
3. `day.close`: regular-session close so far. **0 between 3:30 and 9:30 AM ET**
4. `prev_day.close`: previous session close (market closed, or the ticker hasn't traded today)

---

## 6. Daily data lifecycle (snapshot endpoints)

All times US Eastern:

| Time | Snapshot state |
|---|---|
| Before 3:30 AM | Still the previous session: `day` = session that closed last evening, `prev_day` = the one before |
| **3:30 AM reset** | `day`, `last_trade`, `last_quote`, `min` all zeroed. Tickers with no trade last session can drop out (so `count` dips) |
| 4:00 AM | Pre-market trades repopulate `last_trade`, `min`, `todays_change`. `day` stays all zeros |
| 9:30 AM | `day` bar starts at the first regular-session trade (OHLC = regular session only; volume includes pre-market) |
| After 4:00 PM | After-hours trades keep updating `last_trade` |

Interpretation rules:
- `day` all zeros means "regular session not started", not "missing data"
- `todays_change == 0` **and** `last_trade.sip_timestamp == 0` means "hasn't traded since the reset", not "unchanged"
- Treat every `0` price as missing. This is why the fallback chain in §5 checks for > 0

---

## 7. Errors and retries

The SDK raises two exception types (`massive.exceptions`):

| Exception | When |
|---|---|
| `AuthError` | No API key (constructor), before any request |
| `BadResponse` | Any non-200 HTTP response. **The message is the raw response body**. There is no `.status` attribute, so inspect the text |

Typical bodies (Polygon-style error JSON; exact wording varies):
- **401** `{"status": "ERROR", "message": "Unknown API Key"}`: bad key
- **403** `{"status": "NOT_AUTHORIZED", "message": "You are not entitled to this data. Please upgrade your plan..."}`: the plan doesn't include the endpoint, e.g. a **Basic key calling the snapshot endpoint**
- **429**: rate limited
- **5xx**: server error

Retries: the SDK's urllib3 `Retry(total=3, status_forcelist=[413, 429, 499, 500, 502, 503, 504], backoff_factor=0.1)` retries transient failures internally (0.0s, 0.2s, 0.4s backoff) before raising `BadResponse`. 401/403 are not retried.

```python
from massive.exceptions import BadResponse

try:
    snaps = client.get_snapshot_all("stocks", tickers=["AAPL"])
except BadResponse as e:
    body = str(e)
    if "NOT_AUTHORIZED" in body:
        ...  # plan lacks snapshots: switch to grouped-daily EOD mode
    elif "Unknown API Key" in body:
        ...  # misconfiguration: log loudly, stop polling
    else:
        ...  # transient (already retried): log and try next interval
```

---

## 8. Complete example: async multi-ticker poller with free-tier fallback

```python
import asyncio, datetime as dt, logging
from massive import RESTClient
from massive.exceptions import BadResponse
from massive.rest.models import SnapshotMarketType

log = logging.getLogger(__name__)

def _pos(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 else None

def price_from_snapshot(s):
    """(price, unix_seconds | None, prev_close | None) or None."""
    lt, mn, day, prev = s.last_trade, s.min, s.day, s.prev_day
    prev_close = _pos(getattr(prev, "close", None))
    if (p := _pos(getattr(lt, "price", None))) is not None:
        ns = getattr(lt, "sip_timestamp", None) or getattr(lt, "participant_timestamp", None)
        return p, (ns / 1e9 if ns else None), prev_close
    for p in (_pos(getattr(mn, "close", None)), _pos(getattr(day, "close", None)), prev_close):
        if p is not None:
            return p, None, prev_close
    return None

async def poll(client: RESTClient, tickers: list[str], on_price, interval: float = 15.0):
    eod_mode = False
    while True:
        try:
            if not eod_mode:
                snaps = await asyncio.to_thread(
                    client.get_snapshot_all, SnapshotMarketType.STOCKS, tickers)
                for s in snaps:
                    if (r := price_from_snapshot(s)):
                        on_price(s.ticker, *r)
            else:
                day = dt.date.today()
                for _ in range(7):
                    bars = await asyncio.to_thread(client.get_grouped_daily_aggs, day.isoformat())
                    if bars:
                        break
                    day -= dt.timedelta(days=1)
                want = set(tickers)
                for b in bars or []:
                    if b.ticker in want and _pos(b.close):
                        on_price(b.ticker, b.close, (b.timestamp or 0) / 1000 or None, None)
        except BadResponse as e:
            if "NOT_AUTHORIZED" in str(e) and not eod_mode:
                log.warning("Plan lacks snapshots; falling back to end-of-day prices")
                eod_mode = True
                continue
            log.error("Massive poll failed: %s", e)
        await asyncio.sleep(interval)
```

---

## Sources

- [Full Market Snapshot](https://massive.com/docs/rest/stocks/snapshots/full-market-snapshot): params, fields, sample, plan table
- [Unified Snapshot](https://massive.com/docs/rest/stocks/snapshots/unified-snapshot): `ticker.any_of` (250), session fields, `NOT_FOUND`
- [Single Ticker Snapshot](https://massive.com/docs/rest/stocks/snapshots/single-ticker-snapshot)
- [Previous Day Bar](https://massive.com/docs/rest/stocks/aggregates/previous-day-bar) · [Daily Market Summary](https://massive.com/docs/rest/stocks/aggregates/daily-market-summary)
- [Last Trade](https://massive.com/docs/rest/stocks/trades-quotes/last-trade): nanosecond SIP timestamps
- [KB: why the snapshot day bar is zero before the open](https://massive.com/knowledge-base/article/why-is-the-stocks-snapshots-day-bar-zero-before-the-open-and-how-do-i-get-the-pre-market-change): reset schedule, per-plan `lastTrade`/`lastQuote`
- [Docs index (llms.txt)](https://massive.com/docs/llms.txt)
- Pricing and rate limits (third-party, unverified): [QVeris](https://qveris.ai/guides/polygon-pricing-optimized/), [NexusFi](https://nexusfi.com/d/data-providers/polygonio/), [apicostcalc: Polygon→Massive rebrand](https://apicostcalc.com/blog/polygon-massive-rebrand-api-pricing.html)
- SDK source: `massive` 2.2.0 (`rest/__init__.py`, `rest/base.py`, `rest/snapshot.py`, `rest/aggs.py`, `rest/models/{snapshot,aggs,trades,quotes}.py`, `exceptions.py`)
