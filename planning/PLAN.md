# FinAle Bencosme — AI Trading Workstation

## Project Specification

## 1. Vision

FinAle Bencosme is a visually stunning AI-powered trading workstation that streams live market data, lets users trade a simulated portfolio, and integrates an LLM chat assistant that can analyze positions and execute trades on the user's behalf. It looks and feels like a modern Bloomberg terminal with an AI copilot.

This is the capstone project for an agentic AI coding course. It is built entirely by Coding Agents demonstrating how orchestrated AI agents can produce a production-quality full-stack application. Agents interact through files in `planning/`.

## 2. User Experience

### First Launch

The user runs a single Docker command (or a provided start script). A browser opens to `http://localhost:8000`. No login, no signup. They immediately see:

- A watchlist of 10 default tickers with live-updating prices in a grid
- $10,000 in virtual cash
- A dark, data-rich trading terminal aesthetic
- An AI chat panel ready to assist

### What the User Can Do

- **Watch prices stream** — prices flash green (uptick) or red (downtick) with subtle CSS animations that fade
- **View sparkline mini-charts** — price action beside each ticker in the watchlist, accumulated on the frontend from the SSE stream since page load (sparklines fill in progressively)
- **Click a ticker** to see a larger detailed chart in the main chart area
- **Buy and sell shares** — market orders only, instant fill at current price, no fees, no confirmation dialog
- **Monitor their portfolio** — a heatmap (treemap) showing positions sized by weight and colored by P&L, plus a P&L chart tracking total portfolio value over time
- **View a positions table** — ticker, quantity, average cost, current price, unrealized P&L, % change
- **Chat with the AI assistant** — ask about their portfolio, get analysis, and have the AI execute trades and manage the watchlist through natural language
- **Manage the watchlist** — add/remove tickers manually or via the AI chat

### Visual Design

- **Dark theme**: backgrounds around `#0d1117` or `#1a1a2e`, muted gray borders, no pure black
- **Price flash animations**: brief green/red background highlight on price change, fading over ~500ms via CSS transitions
- **Connection status indicator**: a small colored dot (green = connected, yellow = reconnecting, red = disconnected) visible in the header
- **Professional, data-dense layout**: inspired by Bloomberg/trading terminals — every pixel earns its place
- **Responsive but desktop-first**: optimized for wide screens, functional on tablet

### Color Scheme
- Accent Yellow: `#ecad0a`
- Blue Primary: `#209dd7`
- Purple Secondary: `#753991` (submit buttons)

## 3. Architecture Overview

### Single Container, Single Port

```
┌─────────────────────────────────────────────────┐
│  Docker Container (port 8000)                   │
│                                                 │
│  FastAPI (Python/uv)                            │
│  ├── /api/*          REST endpoints             │
│  ├── /api/stream/*   SSE streaming              │
│  └── /*              Static file serving         │
│                      (Next.js export)            │
│                                                 │
│  SQLite database (volume-mounted)               │
│  Background task: market data polling/sim        │
└─────────────────────────────────────────────────┘
```

- **Frontend**: Next.js with TypeScript, built as a static export (`output: 'export'`), served by FastAPI as static files
- **Backend**: FastAPI (Python), managed as a `uv` project
- **Database**: SQLite, single file at `db/finally.db`, volume-mounted for persistence
- **Real-time data**: Server-Sent Events (SSE) — simpler than WebSockets, one-way server→client push, works everywhere
- **AI integration**: LiteLLM → OpenRouter (Cerebras for fast inference), with structured outputs for trade execution
- **Market data**: Environment-variable driven — simulator by default, real data via Massive API if key provided

### Why These Choices

| Decision | Rationale |
|---|---|
| SSE over WebSockets | One-way push is all we need; simpler, no bidirectional complexity, universal browser support |
| Static Next.js export | Single origin, no CORS issues, one port, one container, simple deployment |
| SQLite over Postgres | No auth = no multi-user = no need for a database server; self-contained, zero config |
| Single Docker container | Students run one command; no docker-compose for production, no service orchestration |
| uv for Python | Fast, modern Python project management; reproducible lockfile; what students should learn |
| Market orders only | Eliminates order book, limit order logic, partial fills — dramatically simpler portfolio math |

---

## 4. Directory Structure

```
finally/
├── frontend/                 # Next.js TypeScript project (static export)
├── backend/                  # FastAPI uv project (Python)
│   └── db/                   # Schema definitions, seed data, migration logic
├── planning/                 # Project-wide documentation for agents
│   ├── PLAN.md               # This document
│   └── ...                   # Additional agent reference docs
├── scripts/
│   ├── start_mac.sh          # Launch Docker container (macOS/Linux)
│   ├── stop_mac.sh           # Stop Docker container (macOS/Linux)
│   ├── start_windows.ps1     # Launch Docker container (Windows PowerShell)
│   └── stop_windows.ps1      # Stop Docker container (Windows PowerShell)
├── test/                     # Playwright E2E tests + docker-compose.test.yml
├── db/                       # Volume mount target (SQLite file lives here at runtime)
│   └── .gitkeep              # Directory exists in repo; finally.db is gitignored
├── Dockerfile                # Multi-stage build (Node → Python)
├── docker-compose.yml        # Optional convenience wrapper
├── .env                      # Environment variables (gitignored, .env.example committed)
└── .gitignore
```

### Key Boundaries

- **`frontend/`** is a self-contained Next.js project. It knows nothing about Python. It talks to the backend via `/api/*` endpoints and `/api/stream/*` SSE endpoints. Internal structure is up to the Frontend Engineer agent.
- **`backend/`** is a self-contained uv project with its own `pyproject.toml`. It owns all server logic including database initialization, schema, seed data, API routes, SSE streaming, market data, and LLM integration. Internal structure is up to the Backend/Market Data agents.
- **`backend/db/`** contains schema SQL definitions and seed logic. The backend initializes the database at startup (see §7) — creating tables and seeding default data if the SQLite file doesn't exist or is empty.
- **`db/`** at the top level holds the SQLite file (`db/finally.db`) during local development. In Docker, the database lives at `/app/db` on the named volume `finally-data` (see §11) and persists across container restarts. The backend resolves the database location from the `DB_PATH` environment variable (see §5), never from a path relative to the working directory — this avoids accidentally creating the database inside `backend/db/` (the schema directory) during local development.
- **`planning/`** contains project-wide documentation, including this plan. All agents reference files here as the shared contract.
- **`test/`** contains Playwright E2E tests and supporting infrastructure (e.g., `docker-compose.test.yml`). Unit tests live within `frontend/` and `backend/` respectively, following each framework's conventions.
- **`scripts/`** contains start/stop scripts that wrap Docker commands.

---

## 5. Environment Variables

```bash
# Required: OpenRouter API key for LLM chat functionality
OPENROUTER_API_KEY=your-openrouter-api-key-here

# Optional: Massive (Polygon.io) API key for real market data
# If not set, the built-in market simulator is used (recommended for most users)
MASSIVE_API_KEY=

# Optional: Set to "true" for deterministic mock LLM responses (testing)
LLM_MOCK=false

# Optional: Absolute path to the SQLite database file
# Default: <project root>/db/finally.db locally; the Dockerfile sets /app/db/finally.db
DB_PATH=
```

A `.env.example` with these keys (and empty/placeholder values) is committed to the repo.

### Behavior

- If `MASSIVE_API_KEY` is set and non-empty → backend uses Massive REST API for market data
- If `MASSIVE_API_KEY` is absent or empty → backend uses the built-in market simulator
- If `LLM_MOCK=true` → backend returns deterministic mock LLM responses (for E2E tests). `OPENROUTER_API_KEY` is not required in this mode.
- **In Docker**, environment variables are injected with `docker run --env-file .env`; no `.env` file exists inside the container.
- **In local development**, the backend loads `.env` from the project root (via `python-dotenv`) if present. Real environment variables take precedence over `.env` values.

---

## 6. Market Data

### Two Implementations, One Interface

Both the simulator and the Massive client implement the same abstract interface. The backend selects which to use based on the environment variable. All downstream code (SSE streaming, price cache, frontend) is agnostic to the source.

### Simulator (Default)

- Generates prices using geometric Brownian motion (GBM) with configurable drift and volatility per ticker
- Updates at ~500ms intervals
- Correlated moves across tickers (e.g., tech stocks move together)
- Occasional random "events" — sudden 2-5% moves on a ticker for drama
- Starts from realistic seed prices (e.g., AAPL ~$190, GOOGL ~$175, etc.)
- Runs as an in-process background task — no external dependencies

### Massive API (Optional)

- REST API polling (not WebSocket) — simpler, works on all tiers
- Polls for all tracked tickers (watchlist ∪ held positions, see Tracked Tickers) in one snapshot call on a configurable interval
- Free tier (5 calls/min): poll every 15 seconds
- Paid tiers: poll every 2-15 seconds depending on tier
- Parses REST response into the same format as the simulator. Price is taken from the last trade, falling back to today's close, then the previous day's close (so prices exist when the market is closed). The previous day's close, when present, is the session reference price.
- Massive is a best-effort, optional path; the simulator is the primary supported mode for the demo and all tests.

### Shared Price Cache

- A single background task (simulator or Massive poller) writes to an in-memory price cache
- The cache holds the latest price, previous price (previous tick), session reference price, and timestamp for each ticker
- **Session reference price**: the first price recorded for a ticker since the backend process started (for the simulator this is the seed price; for Massive it is the first polled price, or the previous close if the API provides it). This is the baseline for "daily change %" shown in the watchlist. `previous_price` is only the prior tick and must not be used for daily change.
- The cache version counter is bumped on every update **and every removal**, so SSE clients see removals promptly
- SSE streams read from this cache and push updates to connected clients
- This architecture supports future multi-user scenarios without changes to the data layer

### Tracked Tickers

The market data source tracks the **union of the watchlist and all tickers with an open position**. This rule is owned by a single component, `MarketTracker` (`backend/app/market/tracker.py`); no other code calls the source's `add_ticker`/`remove_ticker` directly.

| Event | Tracker call |
|---|---|
| Startup | `tracker.start(watched=<watchlist rows>, held=<position tickers>)` |
| Watchlist add / remove | `tracker.watch(t)` / `tracker.unwatch(t)` |
| Before any trade | `tracker.hold(t)` (ensures a price exists for untracked tickers) |
| Sell closes a position, or a buy fails and no position exists | `tracker.release(t)` |

A ticker is dropped from the source (and the price cache) only when it is neither watched nor held, so removing a held ticker from the watchlist never breaks portfolio valuation.

### Ticker Validation

- Tickers are normalized (trimmed, uppercased) and validated in one place, `validate_ticker()` (`backend/app/market/tickers.py`), before reaching any data source. They must match `^[A-Z][A-Z.]{0,9}$`. Anything else → 400 `invalid_ticker`.
- **Simulator mode**: any well-formed ticker is accepted. Tickers without a seed price start at a random price between $50 and $300 with default volatility, and have a price immediately.
- **Massive mode**: any well-formed ticker is accepted; there is no synchronous existence check. A ticker the API doesn't know simply never gets a price: the watchlist shows it with `null` price, and trades on it fail with 409 `price_unavailable`. (A new ticker also has no price until the next poll, up to the poll interval.)

### SSE Streaming

- Endpoint: `GET /api/stream/prices`
- Long-lived SSE connection; client uses native `EventSource` API
- Server pushes price updates for all tracked tickers (watchlist ∪ held positions) at a regular cadence (~500ms), only when the cache has changed since the last push
- The stream begins with `retry: 1000` so the browser reconnects after 1 second
- Each SSE event is a single `data:` line containing a JSON object **keyed by ticker**, with a snapshot of every tracked ticker:

```
data: {"AAPL": {"ticker": "AAPL", "price": 190.52, "previous_price": 190.41, "session_open": 189.80, "timestamp": 1764200000.123, "change": 0.11, "change_percent": 0.0578, "daily_change": 0.72, "daily_change_percent": 0.3794, "direction": "up"}, "GOOGL": {...}}
```

  - `timestamp` — Unix epoch seconds (float)
  - `change` / `change_percent` — vs. previous tick
  - `session_open` / `daily_change` / `daily_change_percent` — vs. session reference price (what the watchlist displays)
  - Percent fields are already multiplied by 100 (`0.3794` means 0.38%)
  - If nothing is tracked, the event is `data: {}`
  - `direction` — `"up"`, `"down"`, or `"flat"` vs. previous tick (drives the flash animation)
- Client handles reconnection automatically (EventSource has built-in retry)

---

## 7. Database

### SQLite with Startup Initialization

The backend initializes the SQLite database during application startup (FastAPI `lifespan` hook), before serving requests. If the file at `DB_PATH` doesn't exist or tables are missing, it creates the schema (`CREATE TABLE IF NOT EXISTS`) and seeds default data.

Startup order in `lifespan`: (1) initialize/seed the database, (2) load watchlist and position tickers, (3) `tracker.start(watched, held)`, (4) record a portfolio snapshot, (5) start the 30-second snapshot task. Shutdown reverses this. This means:

- No separate migration step
- No manual database setup
- Fresh Docker volumes start with a clean, seeded database automatically

### Schema

All tables are scoped to a user, with the user id defaulting to `"default"`. This is hardcoded for now (single-user) but enables future multi-user support without schema migration. In `users_profile` the primary key `id` **is** the user id; every other table has a `user_id` column referencing it.

**users_profile** — User state (cash balance)
- `id` TEXT PRIMARY KEY (default: `"default"`) — this is the user id
- `cash_balance` REAL (default: `10000.0`)
- `created_at` TEXT (ISO timestamp)

**watchlist** — Tickers the user is watching
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `ticker` TEXT
- `added_at` TEXT (ISO timestamp)
- UNIQUE constraint on `(user_id, ticker)`

**positions** — Current holdings (one row per ticker per user)
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `ticker` TEXT
- `quantity` REAL (fractional shares supported)
- `avg_cost` REAL
- `updated_at` TEXT (ISO timestamp)
- UNIQUE constraint on `(user_id, ticker)`

**trades** — Trade history (append-only log)
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `ticker` TEXT
- `side` TEXT (`"buy"` or `"sell"`)
- `quantity` REAL (fractional shares supported)
- `price` REAL
- `executed_at` TEXT (ISO timestamp)

**portfolio_snapshots** — Portfolio value over time (for P&L chart). Recorded every 30 seconds by a background task, and immediately after each trade execution. A snapshot is also recorded at startup so the chart is never empty. No pruning: at one row per 30 seconds the table stays small for a demo app.
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `total_value` REAL
- `recorded_at` TEXT (ISO timestamp)

**chat_messages** — Conversation history with LLM
- `id` TEXT PRIMARY KEY (UUID)
- `user_id` TEXT (default: `"default"`)
- `role` TEXT (`"user"` or `"assistant"`)
- `content` TEXT
- `actions` TEXT (JSON — trades executed, watchlist changes made; null for user messages)
- `created_at` TEXT (ISO timestamp)

### Default Seed Data

- One user profile: `id="default"`, `cash_balance=10000.0`
- Ten watchlist entries: AAPL, GOOGL, MSFT, AMZN, TSLA, NVDA, META, JPM, V, NFLX

---

## 8. API Endpoints

### Market Data
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/stream/prices` | SSE stream of live price updates |

### Portfolio
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/portfolio` | Current positions, cash balance, total value, unrealized P&L |
| POST | `/api/portfolio/trade` | Execute a trade: `{ticker, quantity, side}` |
| GET | `/api/portfolio/history` | Portfolio value snapshots over time (for P&L chart) |

### Watchlist
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/watchlist` | Current watchlist tickers with latest prices |
| POST | `/api/watchlist` | Add a ticker: `{ticker}` |
| DELETE | `/api/watchlist/{ticker}` | Remove a ticker |

### Chat
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/chat` | Recent conversation history (for restoring the chat panel on reload) |
| POST | `/api/chat` | Send a message, receive complete JSON response (message + executed actions) |

### System
| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/health` | Health check (for Docker/deployment) |

### Response Contracts

This is the contract between frontend and backend. All bodies are JSON. Timestamps in REST responses are ISO 8601 UTC strings; prices and money are floats (USD).

**Error body** (all 4xx/5xx responses):
```json
{"error": {"code": "insufficient_cash", "message": "Need $1,905.20, have $1,200.00"}}
```
Codes: `invalid_request` (400), `invalid_ticker` (400), `invalid_quantity` (400), `invalid_side` (400), `insufficient_cash` (400), `insufficient_shares` (400), `not_found` (404), `already_exists` (409), `price_unavailable` (409), `llm_error` (502), `llm_not_configured` (503).

FastAPI's default 422 validation response is replaced by an exception handler that returns 400 `invalid_request` in this shape (message = first validation error).

**`GET /api/portfolio`** → 200
```json
{
  "cash_balance": 8095.00,
  "positions_value": 1912.40,
  "total_value": 10007.40,
  "unrealized_pnl": 7.40,
  "positions": [
    {"ticker": "AAPL", "quantity": 10, "avg_cost": 190.50, "current_price": 191.24,
     "market_value": 1912.40, "unrealized_pnl": 7.40, "unrealized_pnl_percent": 0.388}
  ]
}
```
If a held ticker has no cached price yet, `current_price` falls back to `avg_cost`.

**`POST /api/portfolio/trade`** — body `{"ticker": "AAPL", "quantity": 10, "side": "buy"}` → 200
```json
{
  "trade": {"id": "…", "ticker": "AAPL", "side": "buy", "quantity": 10, "price": 190.50, "executed_at": "2026-11-27T14:03:22Z"},
  "portfolio": { /* same shape as GET /api/portfolio */ }
}
```

**`GET /api/portfolio/history`** → 200 — snapshots in ascending time order (at most the last 24 hours; query param `?hours=N` overrides, max 168)
```json
{"snapshots": [{"total_value": 10000.0, "recorded_at": "2026-11-27T14:00:00Z"}]}
```

**`GET /api/watchlist`** → 200
```json
{"tickers": [{"ticker": "AAPL", "price": 190.52, "session_open": 189.80, "daily_change_percent": 0.379, "added_at": "…"}]}
```
`price`, `session_open`, `daily_change_percent` are `null` if no price is cached yet.

**`POST /api/watchlist`** — body `{"ticker": "PYPL"}` → 201 with the new entry (same shape as an element of `tickers`). Already present → 409 `already_exists`.

**`DELETE /api/watchlist/{ticker}`** → 204. Not on watchlist → 404 `not_found`.

**`POST /api/chat`** — body `{"message": "Buy 5 NVDA"}` → 200
```json
{
  "id": "…",
  "role": "assistant",
  "message": "Placing an order to buy 5 NVDA and sell 100 TSLA.\n\n⚠️ Could not sell 100 TSLA: insufficient_shares (you hold 0).",
  "actions": {
    "trades": [
      {"ticker": "NVDA", "side": "buy", "quantity": 5, "status": "executed", "price": 135.20, "error": null},
      {"ticker": "TSLA", "side": "sell", "quantity": 100, "status": "failed", "price": null, "error": {"code": "insufficient_shares", "message": "…"}}
    ],
    "watchlist_changes": [
      {"ticker": "PYPL", "action": "add", "status": "applied", "error": null}
    ]
  },
  "created_at": "…"
}
```
The `actions` object is stored verbatim in `chat_messages.actions`. Frontend renders `actions` inline as confirmation chips (green for executed/applied, red for failed). LLM provider failure → 502 `llm_error`; the user message is still stored. If `OPENROUTER_API_KEY` is unset and `LLM_MOCK` is not `true` → 503 `llm_not_configured`; the chat panel shows a notice ("AI chat is not configured — set OPENROUTER_API_KEY or LLM_MOCK=true") instead of failing silently. The rest of the app works normally.

**`GET /api/chat`** → 200 — `{"messages": [ /* same shape as above; user messages have actions: null */ ]}` (last 50, ascending), so the chat panel can restore history on reload.

**`GET /api/health`** → 200 `{"status": "ok"}`

### Trade Validation Rules

Applied identically to manual trades and LLM-initiated trades:
- `side` must be `"buy"` or `"sell"` → else 400 `invalid_side`
- `quantity` must be > 0; fractional shares allowed, rounded to 4 decimal places (a quantity that rounds to 0 is invalid) → else 400 `invalid_quantity`
- Ticker must pass ticker validation (§6) → else 400 `invalid_ticker`
- The backend calls `tracker.hold(ticker)`, then requires a cached price → else 409 `price_unavailable`. A ticker does not need to be on the watchlist to be traded (simulator prices new tickers immediately; in Massive mode the trade fails until the next poll)
- If the trade fails and the user holds no position in that ticker, call `tracker.release(ticker)`
- Fill price = current cached price
- Buy: `quantity × price` ≤ cash balance; new `avg_cost` = weighted average of old and new lots
- Sell: `quantity` ≤ held quantity; `avg_cost` unchanged; cash increases by `quantity × price`
- When a sell brings quantity to 0 (within 1e-9), the position row is deleted and `tracker.release(ticker)` is called
- Each trade: update cash + position + append to `trades` in a single DB transaction, then record a portfolio snapshot

---

## 9. LLM Integration

When writing code to make calls to LLMs, use cerebras-inference skill to use LiteLLM via OpenRouter to the `openrouter/openai/gpt-oss-120b` model with Cerebras as the inference provider. Structured Outputs should be used to interpret the results.

There is an OPENROUTER_API_KEY in the .env file in the project root.

### How It Works

When the user sends a chat message, the backend:

1. Loads the user's current portfolio context (cash, positions with P&L, watchlist with live prices, total portfolio value)
2. Loads recent conversation history from the `chat_messages` table — the last 20 messages (user + assistant), oldest first
3. Constructs a prompt with a system message, portfolio context, conversation history, and the user's new message
4. Calls the LLM via LiteLLM → OpenRouter, requesting structured output, using the cerebras-inference skill
5. Parses the complete structured JSON response
6. Auto-executes any trades and watchlist changes specified in the response, in order (watchlist changes first, then trades), recording a per-action result (`executed`/`applied` or `failed` with error)
7. If any action failed, the backend appends a short, deterministic failure note to the LLM's `message` (e.g. `⚠️ Could not sell 100 TSLA: insufficient_shares (you hold 0).`). There is **one LLM call per user message** — no second round-trip to re-phrase results
8. Stores the user message, then the assistant message (final text + `actions` results) in `chat_messages`
9. Returns the complete JSON response to the frontend (see §8 Response Contracts; no token-by-token streaming — Cerebras inference is fast enough that a loading indicator is sufficient)

On the next turn, the stored `actions` results are included in the conversation history, so the LLM knows what actually succeeded.

If the LLM output is not valid JSON or fails schema validation, the backend treats the raw text (if any) as `message` with no actions; if there is no usable text, it returns 502 `llm_error`.

### Structured Output Schema

The LLM is instructed to respond with JSON matching this schema. It is sent as a strict JSON Schema, so **every field is required**; unused arrays are empty (`[]`). `side` is an enum (`"buy"`, `"sell"`), `action` is an enum (`"add"`, `"remove"`), `quantity` is a number, and `additionalProperties` is false at every level:

```json
{
  "message": "Your conversational response to the user",
  "trades": [
    {"ticker": "AAPL", "side": "buy", "quantity": 10}
  ],
  "watchlist_changes": [
    {"ticker": "PYPL", "action": "add"}
  ]
}
```

- `message`: The conversational text shown to the user
- `trades`: Array of trades to auto-execute (may be empty). Each trade goes through the same validation as manual trades (§8 Trade Validation Rules)
- `watchlist_changes`: Array of watchlist modifications (may be empty)

### Auto-Execution

Trades specified by the LLM execute automatically — no confirmation dialog. This is a deliberate design choice:
- It's a simulated environment with fake money, so the stakes are zero
- It creates an impressive, fluid demo experience
- It demonstrates agentic AI capabilities — the core theme of the course

If a trade fails validation (e.g., insufficient cash), it is not executed; the failure is reported in `actions` and appended to the message (step 7 above). Because the LLM response is generated before execution, the system prompt tells the LLM to describe trades as requested ("Placing an order to buy…") rather than claiming they succeeded.

### System Prompt Guidance

The LLM should be prompted as "FinAle Bencosme, an AI trading assistant" with instructions to:
- Analyze portfolio composition, risk concentration, and P&L
- Suggest trades with reasoning
- Execute trades when the user asks or agrees
- Manage the watchlist proactively
- Be concise and data-driven in responses
- Always respond with valid structured JSON

### LLM Mock Mode

When `LLM_MOCK=true`, the backend returns deterministic mock responses instead of calling OpenRouter. The mock applies these rules to the user message (case-insensitive, first match wins):

| User message matches | Mock response |
|---|---|
| `buy <qty> <TICKER>` (e.g. "buy 5 AAPL") | `message: "Buying <qty> <TICKER>."`, `trades: [{ticker, side: "buy", quantity}]` |
| `sell <qty> <TICKER>` | `message: "Selling <qty> <TICKER>."`, `trades: [{ticker, side: "sell", quantity}]` |
| `watch <TICKER>` / `add <TICKER>` | `message: "Adding <TICKER> to your watchlist."`, `watchlist_changes: [{ticker, action: "add"}]` |
| `unwatch <TICKER>` / `remove <TICKER>` | `message: "Removing <TICKER> from your watchlist."`, `watchlist_changes: [{ticker, action: "remove"}]` |
| anything else | `message: "Mock response: I received your message."`, no actions |

Mock-initiated actions go through the real execution path, so validation and failure notes behave exactly as in production. This enables:
- Fast, free, reproducible E2E tests
- Development without an API key
- CI/CD pipelines

---

## 10. Frontend Design

### Layout

The frontend is a single-page application with a dense, terminal-inspired layout. The specific component architecture and layout system is up to the Frontend Engineer, but the UI should include these elements:

- **Watchlist panel** — grid/table of watched tickers with: ticker symbol, current price (flashing green/red on change), daily change % (`daily_change_percent` from SSE — change since session reference price, not since the last tick), and a sparkline mini-chart (accumulated from SSE since page load)
- **Main chart area** — larger chart for the currently selected ticker, with at minimum price over time. Clicking a ticker in the watchlist selects it here.
- **Portfolio heatmap** — treemap visualization where each rectangle is a position, sized by portfolio weight, colored by P&L (green = profit, red = loss)
- **P&L chart** — line chart showing total portfolio value over time, using data from `portfolio_snapshots`
- **Positions table** — tabular view of all positions: ticker, quantity, avg cost, current price, unrealized P&L, % change
- **Trade bar** — simple input area: ticker field, quantity field, buy button, sell button. Market orders, instant fill.
- **AI chat panel** — docked/collapsible sidebar. Message input, scrolling conversation history, loading indicator while waiting for LLM response. Trade executions and watchlist changes shown inline as confirmations.
- **Header** — portfolio total value (updating live), connection status indicator, cash balance

### Technical Notes

- Use `EventSource` for SSE connection to `/api/stream/prices`
- **Live valuation is computed on the frontend**: fetch `/api/portfolio` on load and after every trade/chat action; between fetches, recompute position values, unrealized P&L, and header total as `cash_balance + Σ(quantity × latest SSE price)`. Do not poll the portfolio endpoint for price changes.
- Charting: **Lightweight Charts** (canvas-based) for the main price chart and P&L chart. Sparklines are a small inline SVG `<polyline>` per row (one chart instance per watchlist row would be wasteful). The treemap may use an SVG/HTML approach (e.g. a small custom squarified layout or Recharts `Treemap`) since it updates infrequently.
- Lightweight Charts requires strictly ascending, unique time values: bucket points by whole second (keep the last value per second) before calling `setData`/`update`. Snapshots recorded in the same second (e.g. startup + immediate trade) must be de-duplicated the same way.
- Key elements carry `data-testid` attributes for E2E tests: `watchlist-row-<TICKER>`, `price-<TICKER>`, `cash-balance`, `total-value`, `connection-status`, `trade-ticker`, `trade-quantity`, `trade-buy`, `trade-sell`, `position-row-<TICKER>`, `chat-input`, `chat-send`, `chat-message`, `chat-action`.
- Price flash effect: on receiving a new price, briefly apply a CSS class with background color transition, then remove it
- All API calls go to the same origin (`/api/*`) — no CORS configuration needed
- Tailwind CSS for styling with a custom dark theme

---

## 11. Docker & Deployment

### Multi-Stage Dockerfile

```
Stage 1: Node 22 slim (LTS)
  - Copy frontend/
  - npm install && npm run build (produces static export)

Stage 2: Python 3.12 slim
  - Install uv
  - Copy backend/
  - uv sync (install Python dependencies from lockfile)
  - Copy frontend build output into a static/ directory
  - ENV DB_PATH=/app/db/finally.db
  - Expose port 8000
  - CMD: uvicorn serving FastAPI app
```

FastAPI serves the static frontend files and all API routes on port 8000. Route order matters: include all `/api/*` routers first, then mount `StaticFiles(directory="static", html=True)` at `/` last, so API routes are never shadowed. The Next.js config uses `output: 'export'` with `trailingSlash: true` so exported pages resolve as `/path/index.html`.

### Docker Volume

The SQLite database persists via a named Docker volume:

```bash
docker run -d --name finally -v finally-data:/app/db -p 8000:8000 --env-file .env finally
```

The container's `/app/db` is backed by the named volume `finally-data`; the backend writes `finally.db` there. The project-root `db/` directory is only used for local (non-Docker) development, where `DB_PATH` defaults to `db/finally.db`. `db/*.db` is gitignored. The start/stop scripts use the container name `finally`.

### Start/Stop Scripts

**`scripts/start_mac.sh`** (macOS/Linux):
- Builds the Docker image if not already built (or if `--build` flag passed)
- Runs the container with the volume mount, port mapping, and `.env` file
- Prints the URL to access the app
- Optionally opens the browser

**`scripts/stop_mac.sh`** (macOS/Linux):
- Stops and removes the running container
- Does NOT remove the volume (data persists)

**`scripts/start_windows.ps1`** / **`scripts/stop_windows.ps1`**: PowerShell equivalents for Windows.

All scripts should be idempotent — safe to run multiple times.

### Optional Cloud Deployment

The container is designed to deploy to AWS App Runner, Render, or any container platform. A Terraform configuration for App Runner may be provided in a `deploy/` directory as a stretch goal, but is not part of the core build.

---

## 12. Testing Strategy

### Unit Tests (within `frontend/` and `backend/`)

**Backend (pytest)**:
- Market data: simulator generates valid prices, GBM math is correct, Massive API response parsing works, both implementations conform to the abstract interface
- Portfolio: trade execution logic, P&L calculations, edge cases (selling more than owned, buying with insufficient cash, selling at a loss)
- LLM: structured output parsing handles all valid schemas, graceful handling of malformed responses, trade validation within chat flow
- API routes: correct status codes, response shapes, error handling

**Frontend (React Testing Library or similar)**:
- Component rendering with mock data
- Price flash animation triggers correctly on price changes
- Watchlist CRUD operations
- Portfolio display calculations
- Chat message rendering and loading state

### E2E Tests (in `test/`)

**Infrastructure**: A separate `docker-compose.test.yml` in `test/` that spins up the app container plus a Playwright container. This keeps browser dependencies out of the production image.

**Environment**: Tests run with `LLM_MOCK=true` and the simulator (no `MASSIVE_API_KEY`) for speed and determinism.

**Isolation**: the test app container uses a fresh, unnamed volume per `docker compose up`. Specs run serially (`workers: 1`) with the fresh-start spec first; all later specs assert *relative* changes (e.g. cash decreased by `quantity × fill price`, reading the fill price from the trade response or UI), never absolute values. Simulator prices are random, so never hard-code a price.

**SSE resilience**: use Playwright's `context.setOffline(true)` then `false`, and assert the connection dot leaves green, returns to green, and prices resume updating.

**Key Scenarios**:
- Fresh start (runs first): default watchlist appears, $10k balance shown, prices are streaming
- Add and remove a ticker from the watchlist
- Buy shares: cash decreases, position appears, portfolio updates
- Sell shares: cash increases, position updates or disappears
- Portfolio visualization: heatmap renders with correct colors, P&L chart has data points
- AI chat (mocked): send a message, receive a response, trade execution appears inline
- SSE resilience: disconnect and verify reconnection

---

## 13. Implementation Status

This plan describes the finished product. As of 2026-11-27:

| Area | Status |
|---|---|
| Market data (`backend/app/market/`): simulator, Massive poller, price cache with session baseline, SSE router, `MarketTracker`, ticker validation | **Built and tested** — see `planning/MARKET_DATA_SUMMARY.md` and `backend/CLAUDE.md` |
| `.env.example`, `db/.gitkeep`, `.gitignore` entry for `db/*.db` | **Present** |
| FastAPI app entrypoint, database (`app/db`), services, portfolio/watchlist/chat routes, LLM (`app/llm`) | **Built and tested** (2026-11-30) — 257 backend unit tests |
| `frontend/` | **Built and tested** — 47 Vitest/RTL tests, static export |
| `Dockerfile`, `docker-compose.yml`, `scripts/`, `test/` | **Built** — 16 Playwright E2E specs pass via `test/docker-compose.test.yml` |

Team ownership and module interfaces: `planning/TEAM.md`. E2E issue log: `planning/E2E_ISSUES.md`. Live OpenRouter/Cerebras call not yet verified (no API key was available during the build).

Review history: `planning/REVIEW.md` lists every review finding and how it was resolved.
