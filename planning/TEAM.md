# FinAle Bencosme — Agent Team Contract

PLAN.md is the product spec. This file fixes **who owns which files** and the **Python interfaces between backend modules**, so agents can work in parallel without editing each other's code. If you need a change in a file you don't own, ask its owner (via the lead) instead of editing it. Dependencies (`litellm`, `python-dotenv`, `pydantic`, `httpx` dev) are already in `backend/pyproject.toml` — do not edit it; ask the lead if you need another package.

## Ownership

| Agent | Owns |
|---|---|
| Database Engineer | `backend/db/` (schema.sql), `backend/app/db/`, `backend/tests/db/` |
| Backend API Engineer | `backend/app/main.py`, `backend/app/config.py`, `backend/app/errors.py`, `backend/app/services/`, `backend/app/routes/`, `backend/tests/api/`, `backend/tests/conftest.py` additions |
| LLM Engineer | `backend/app/llm/`, `backend/tests/llm/` |
| Frontend Engineer | `frontend/` |
| DevOps Engineer | `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `scripts/`, root `README.md` run instructions |
| Integration Tester | `test/` (Playwright specs, `docker-compose.test.yml`, `planning/E2E_ISSUES.md`) |

`backend/app/market/` is finished — use it, don't change it.

## Backend interfaces

### `app.db` (Database Engineer)
Plain `sqlite3`, synchronous, one connection per call (`check_same_thread=False` not needed). All functions take `user_id: str = "default"`. Timestamps stored and returned as ISO 8601 UTC strings ending in `Z`. IDs are `uuid4` strings.

```python
# app/db/connection.py
def get_db_path() -> Path            # DB_PATH env, else <project root>/db/finally.db
def init_db(path: Path | None = None) -> None   # create schema + seed if empty; idempotent
def get_connection(path: Path | None = None) -> sqlite3.Connection  # row_factory=sqlite3.Row, foreign_keys on

# app/db/repository.py  — every function takes conn as first arg
get_cash(conn, user_id) -> float
set_cash(conn, cash, user_id) -> None
list_watchlist(conn, user_id) -> list[dict]          # [{ticker, added_at}] ordered by added_at
add_watchlist(conn, ticker, user_id) -> dict         # raises AlreadyExistsError
remove_watchlist(conn, ticker, user_id) -> None      # raises NotFoundError
list_positions(conn, user_id) -> list[dict]          # [{ticker, quantity, avg_cost, updated_at}]
get_position(conn, ticker, user_id) -> dict | None
upsert_position(conn, ticker, quantity, avg_cost, user_id) -> None
delete_position(conn, ticker, user_id) -> None
insert_trade(conn, ticker, side, quantity, price, user_id) -> dict  # {id,ticker,side,quantity,price,executed_at}
insert_snapshot(conn, total_value, user_id) -> None
list_snapshots(conn, hours: float, user_id) -> list[dict]          # ascending [{total_value, recorded_at}]
insert_chat_message(conn, role, content, actions: dict | None, user_id) -> dict  # returns {id, role, content, actions, created_at}
list_chat_messages(conn, limit: int, user_id) -> list[dict]        # last N, ascending, actions decoded from JSON
# app/db/__init__.py re-exports the above plus AlreadyExistsError, NotFoundError
```
Repository functions do **not** commit; callers use `with conn:` for transactions (trade = cash + position + trade row in one transaction).

### `app.services` (Backend API Engineer)
Business logic shared by REST routes and the LLM chat flow:

```python
# app/services/portfolio.py
class TradeError(Exception): code: str; message: str; status: int
# NOTE: functions that call MarketTracker (a coroutine API) are async: execute_trade,
# add_to_watchlist, remove_from_watchlist. TradeError/WatchlistError subclass app.errors.AppError.
async def execute_trade(conn, cache, tracker, ticker, side, quantity, user_id="default") -> dict  # returns trade dict; raises TradeError; follows PLAN §8 rules incl. hold/release + snapshot
def get_portfolio(conn, cache, user_id="default") -> dict   # GET /api/portfolio shape
def record_snapshot(conn, cache, user_id="default") -> None
# app/services/watchlist.py
class WatchlistError(Exception): code; message; status
async def add_to_watchlist(conn, cache, tracker, ticker, user_id="default") -> dict   # entry shape
async def remove_from_watchlist(conn, tracker, ticker, user_id="default") -> None
def list_watchlist_with_prices(conn, cache, user_id="default") -> list[dict]
```
App state: `app.state.price_cache`, `app.state.tracker`, `app.state.source`.

### `app.llm` (LLM Engineer)
```python
# app/llm/__init__.py
class LLMNotConfiguredError(Exception)   # -> 503 llm_not_configured
class LLMError(Exception)                # -> 502 llm_error
async def handle_chat(conn, cache, tracker, message: str, user_id="default") -> dict
    # Runs on the event-loop thread with conn opened there; use litellm.acompletion; never pass conn to another thread.
    # Full PLAN §9 flow: build context, history (last 20), call LLM (or mock when LLM_MOCK=true),
    # execute watchlist changes then trades via app.services, append failure notes,
    # store user + assistant messages, return the POST /api/chat response dict.
```
The chat route (owned by Backend API) is a thin wrapper around `handle_chat`.

## Frontend
Talks only to the §8 REST contract and SSE. Static export (`output: 'export'`, `trailingSlash: true`), build output in `frontend/out/`. For local dev, proxy `/api` to `http://localhost:8000`. All `data-testid`s in PLAN §10 are required.

## Docker
Built image serves the frontend from `backend/static/` (copied from `frontend/out`) via FastAPI `StaticFiles` mounted last in `app/main.py`. Run: `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000` from `/app/backend` (or equivalent). `DB_PATH=/app/db/finally.db`.

## Communication
- Report issues found by E2E tests in `planning/E2E_ISSUES.md` (owner, symptom, repro, status).
- When you finish, summarize what you built, how it was tested, and any open issues for other owners.
