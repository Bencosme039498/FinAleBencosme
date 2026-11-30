# Market Simulator

The approach and code structure for FinAle Bencosme's built-in price simulator: the default market data source, used whenever `MASSIVE_API_KEY` is not set, and in every test.

- Status: **implemented** in `backend/app/market/simulator.py` and `seed_prices.py`. It conforms to the `MarketDataSource` contract in `MARKET_INTERFACE.md`.

---

## 1. Goals

| Goal | How |
|---|---|
| Looks like a real market | Geometric Brownian Motion (GBM): log-normal, always-positive prices, volatility proportional to price |
| Tickers move together | Correlated random shocks via a Cholesky factor of a sector correlation matrix |
| Something interesting happens | Rare random "events": sudden 2–5% jumps |
| Realistic levels | Seed prices near real values (AAPL ~$190, NVDA ~$800, …) |
| Live feel | A new tick every 500 ms, pushed to the frontend through the shared `PriceCache` |
| Any ticker works | Unknown symbols get a random $50–300 start and default parameters, with a price immediately |
| Zero dependencies | Pure Python + NumPy, in-process asyncio task, no network |

## 2. Code structure

```
backend/app/market/
├── seed_prices.py     # data only: SEED_PRICES, TICKER_PARAMS, DEFAULT_PARAMS, correlation constants
└── simulator.py
    ├── GBMSimulator         # pure, synchronous math engine (no asyncio, no cache)
    └── SimulatorDataSource  # MarketDataSource adapter: owns the loop and writes to PriceCache
```

The split keeps the math unit-testable without an event loop: `GBMSimulator.step()` is a plain function call that returns `{ticker: price}`. `SimulatorDataSource` adds only lifecycle and I/O.

### `GBMSimulator` (engine)

```python
class GBMSimulator:
    TRADING_SECONDS_PER_YEAR = 252 * 6.5 * 3600         # 5,896,800
    DEFAULT_DT = 0.5 / TRADING_SECONDS_PER_YEAR         # ≈ 8.48e-8 (one 500 ms tick)

    def __init__(self, tickers, dt=DEFAULT_DT, event_probability=0.001)
    def step(self) -> dict[str, float]      # advance every ticker one tick; returns prices rounded to cents
    def add_ticker(self, ticker)            # idempotent; rebuilds Cholesky
    def remove_ticker(self, ticker)         # idempotent; rebuilds Cholesky
    def get_price(self, ticker) -> float | None
    def get_tickers(self) -> list[str]
```

State: an ordered `_tickers` list (its index matches the correlation-matrix row), full-precision `_prices`, per-ticker `_params` (`mu`, `sigma`), and `_cholesky` (`None` for 0–1 tickers).

### `SimulatorDataSource` (adapter)

```python
class SimulatorDataSource(MarketDataSource):
    def __init__(self, price_cache, update_interval=0.5, event_probability=0.001)
    async def start(tickers)    # build GBMSimulator, seed cache with starting prices, spawn "simulator-loop" task
    async def stop()            # cancel and await the task; idempotent
    async def add_ticker(t)     # normalize, add to engine, write its price to the cache immediately
    async def remove_ticker(t)  # normalize, remove from engine, cache.remove(t)
    def get_tickers()

    async def _run_loop(self):
        while True:
            try:
                for ticker, price in self._sim.step().items():
                    self._cache.update(ticker=ticker, price=price)
            except Exception:
                logger.exception("Simulator step failed")   # never kill the loop
            await asyncio.sleep(self._interval)
```

The simulator never passes `session_open`. The cache therefore fixes each ticker's session reference price at its **first** cached price: the seed price for defaults, or the random start for new tickers. "Daily change %" thus means change since the ticker started being simulated (PLAN §6).

## 3. The price model

### 3.1 GBM step

For each ticker, every tick:

$$S_{t+\Delta t} = S_t \cdot \exp\!\Big(\big(\mu - \tfrac{1}{2}\sigma^2\big)\Delta t + \sigma\sqrt{\Delta t}\,Z\Big)$$

| Symbol | Meaning | Value |
|---|---|---|
| $\mu$ | annualized drift | 0.03–0.08 (per ticker) |
| $\sigma$ | annualized volatility | 0.17–0.50 (per ticker) |
| $\Delta t$ | tick length in trading years | 0.5 s / 5,896,800 s ≈ 8.48 × 10⁻⁸ |
| $Z$ | correlated standard normal | from Cholesky (§3.2) |

Measuring time in **trading** seconds (252 days × 6.5 h) makes $\sigma$ mean the same thing as a quoted annual volatility, and the simulator compresses one trading year into ~68 days of wall-clock ticking. The $-\tfrac12\sigma^2$ term makes $\mu$ the expected growth rate of the price itself. At this $\Delta t$ drift is negligible ($\mu\Delta t \approx 4\times10^{-9}$), so motion is essentially pure diffusion.

### 3.2 Correlated moves

1. Draw an independent vector $z \sim N(0, I_n)$ (`np.random.standard_normal(n)`).
2. Correlate it: $Z = L z$, where $L$ is the lower Cholesky factor of the correlation matrix $C$ ($C = LL^\top$).

$C_{ij}$ comes from `_pairwise_correlation()` using the sector groups in `seed_prices.py`:

| Pair | ρ |
|---|---|
| Either ticker is TSLA | 0.3 (`TSLA_CORR`). Tesla "does its own thing", even though it's in the tech set |
| Both tech (AAPL, GOOGL, MSFT, AMZN, META, NVDA, NFLX) | 0.6 (`INTRA_TECH_CORR`) |
| Both finance (JPM, V) | 0.5 (`INTRA_FINANCE_CORR`) |
| Anything else, including unknown tickers | 0.3 (`CROSS_GROUP_CORR`) |

**Cholesky always succeeds.** $C$ can be written as $0.3J + 0.3J_{\text{tech}} + 0.2J_{\text{fin}} + D$. Here the $J$ terms are all-ones blocks (positive semi-definite), and $D$ is diagonal with entries 0.4 (tech), 0.5 (finance) or 0.7 (others). So $C$ is positive definite with smallest eigenvalue ≥ 0.4, for any mix and number of tickers. Rebuilding is $O(n^3)$ but only happens on add/remove, with $n$ in the tens.

### 3.3 Random events

After the GBM move, each ticker independently has probability `event_probability` (default **0.001**) of a shock:

```python
if random.random() < self._event_prob:
    self._prices[ticker] *= 1 + random.uniform(0.02, 0.05) * random.choice([-1, 1])
```

With 10 tickers at 2 ticks/s that's one event somewhere about every 50 s, which is enough for regular "drama" on the watchlist and heatmap.

### 3.4 Rounding

The engine keeps **full-precision** prices internally and returns values rounded to cents, and the cache rounds again. Internal precision prevents rounding drift. Because one tick's move is about a cent, roughly 30% of ticks for a $190 stock round to "flat", which reads like a real tape.

## 4. Parameters (`seed_prices.py`)

| Ticker | Seed $ | σ | μ | ≈ 1σ per tick | ≈ 1σ per minute | ≈ 1σ per sim "day" (6.5 h) |
|---|---|---|---|---|---|---|
| AAPL | 190 | 0.22 | 0.05 | $0.012 | 0.07% | 1.39% |
| GOOGL | 175 | 0.25 | 0.05 | | | 1.57% |
| MSFT | 420 | 0.20 | 0.05 | | | 1.26% |
| AMZN | 185 | 0.28 | 0.05 | | | 1.76% |
| TSLA | 250 | 0.50 | 0.03 | $0.036 | 0.16% | 3.15% |
| NVDA | 800 | 0.40 | 0.08 | $0.093 | 0.13% | 2.52% |
| META | 500 | 0.30 | 0.05 | | | 1.89% |
| JPM | 195 | 0.18 | 0.04 | | | 1.13% |
| V | 280 | 0.17 | 0.04 | $0.014 | 0.05% | 1.07% |
| NFLX | 600 | 0.35 | 0.05 | | | 2.20% |
| *other* | U(50, 300) | 0.25 | 0.05 | | | 1.57% |

Per-tick σ = $S\sigma\sqrt{\Delta t}$; per-day = $\sigma/\sqrt{252}$. Seed prices are "as of project creation", chosen for familiarity rather than accuracy.

## 5. Behavior worth knowing

**Events dominate visible volatility.** Per ticker there are ~7.2 events per hour, each with mean squared size ≈ 1.3 × 10⁻³. That is about **10% hourly standard deviation from events**, versus ~0.5%/hour from GBM for AAPL. Effects:
- In a demo this is good: prices visibly wander, and the heatmap gets real winners and losers within minutes.
- Over a long-running container, prices random-walk widely: roughly 50% one-sigma over a day, with no mean reversion. Prices can never go negative (multiplicative shocks are bounded at −5%).
- Knob: `event_probability`. 0.0002 gives one event per ticker per ~40 min, if calmer behavior is ever wanted.

**Session baseline equals the seed price**, so `daily_change_percent` grows without bound over a long run. That matches PLAN §6 ("since the backend process started").

**Prices are not persisted.** Every restart begins again from seed prices. Positions keep their `avg_cost`, so unrealized P&L can jump on restart. This is expected for a simulator.

**Removing and re-adding** a ticker restarts it from its seed (or a new random price) and resets its session baseline, because `remove_ticker` clears it from both the engine and the cache.

## 6. Lifecycle & concurrency

- Everything runs on the asyncio event loop. `step()` for 10–50 tickers is microseconds of NumPy plus a Python loop, so it doesn't need a thread.
- `add_ticker`/`remove_ticker` are called by `MarketTracker` (under its lock) between loop iterations, so the engine's lists and matrix never change mid-step.
- `start()` writes the starting prices to the cache **before** the first tick, so SSE and trades have prices the moment startup completes. `add_ticker()` does the same for new symbols. This is why simulator mode never returns `price_unavailable`.
- `stop()` cancels the task and awaits it, swallowing `CancelledError`.

## 7. Testing

Existing suites: `tests/market/test_simulator.py` (engine) and `test_simulator_source.py` (adapter), 29 tests.

What they cover, and what any change must keep true:
- Prices stay positive, change over time, and are rounded to 2 decimals
- Seed prices are used for known tickers; unknown tickers start in [50, 300]
- `step()` returns exactly the tracked tickers; an empty simulator returns `{}`
- Add/remove are idempotent and rebuild the correlation factor (`None` for ≤ 1 ticker)
- Pairwise correlation rules (TSLA override, tech, finance, cross); `DEFAULT_DT` is sane
- Adapter: seeds the cache on `start`/`add_ticker`, removes on `remove_ticker`, updates over time, handles an empty start, survives a failing step, honors custom `update_interval` / `event_probability`, and stops cleanly

Gaps worth adding: a seeded statistical test that the realized per-tick log-return σ ≈ $\sigma\sqrt{\Delta t}$ (with `event_probability=0`), an empirical check that correlated tickers co-move (sample correlation of log returns ≈ ρ), and an assertion that every jump with `event_probability=1` falls in 2–5%.

**Determinism:** the engine uses the global `np.random` and `random` modules, so tests call `np.random.seed(...)` and `random.seed(...)`. A worthwhile small refactor is to accept an optional `rng: np.random.Generator` in `GBMSimulator.__init__` and use it for normals, uniforms and choices. That removes global-state coupling between tests.

## 8. Extension points

| Want | Change |
|---|---|
| Calmer or wilder market | `event_probability`, the shock range in `step()`, or σ in `TICKER_PARAMS` |
| Faster or slower ticks | `SimulatorDataSource(update_interval=...)`, and pass `dt=interval / TRADING_SECONDS_PER_YEAR` so σ keeps its meaning |
| New sector | Add a set to `CORRELATION_GROUPS` and a branch in `_pairwise_correlation()`. Keep intra-group ρ ≥ cross-group ρ so the PD argument (§3.2) still holds |
| Prices that hover around a level | Replace GBM with a mean-reverting log price (Ornstein–Uhlenbeck on $\ln S$) inside `step()`; the interface is unchanged |
| Prices that survive restarts | Persist the last prices to SQLite on shutdown and seed from them in `start()`. Not in the PLAN; probably not worth it |
