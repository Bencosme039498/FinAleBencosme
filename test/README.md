# FinAle Bencosme E2E tests

Playwright specs covering the PLAN §12 key scenarios, plus an API contract spec (§8).

| Spec | Covers |
|---|---|
| `01-fresh-start` | 10 default tickers, $10,000.00 cash, prices streaming, green connection dot (**needs a fresh DB**) |
| `02-watchlist` | add / remove a ticker through the UI |
| `03-buy` | cash decreases by `qty × fill price`, position row appears |
| `04-sell` | partial sell, oversell rejected, full sell removes the row |
| `05-portfolio-viz` | heatmap tiles coloured by P&L, P&L chart canvas has data |
| `06-chat` | mock LLM: `buy 1 AAPL` → green chip; failing sell → red chip + ⚠️ note; history restore; watch via chat |
| `07-sse-resilience` | `context.setOffline` → dot leaves green, returns to green, prices resume |
| `08-api` | §8 response shapes and error codes, SSE event format |

Specs run serially (`workers: 1`) in file-name order. Apart from `01-fresh-start`, they assert only
relative changes and never hard-code prices (simulator prices are random).

## 1. Docker Compose (recommended)

From the repo root:

```bash
docker compose -f test/docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from playwright
docker compose -f test/docker-compose.test.yml down -v
```

This builds the app image from the root `Dockerfile`, runs it with `LLM_MOCK=true`, no `MASSIVE_API_KEY`,
and the DB on a tmpfs (fresh every run), waits for `/api/health`, then runs the suite in
`mcr.microsoft.com/playwright:v1.65.1-noble` against `http://finally:8000`.
The HTML report lands in `test/playwright-report/`; traces of failures in `test/test-results/`.

The image tag must match the `@playwright/test` version in `package.json`.

## 2. Locally against a running backend

Start the app with mock LLM, the simulator, and a throwaway DB (so `01-fresh-start` passes). If port 8000 is
taken on your machine, use another port and set `BASE_URL` accordingly. Allow ~30s for startup (litellm import). E.g.:

```bash
cd backend
LLM_MOCK=true MASSIVE_API_KEY= DB_PATH=/tmp/finally-e2e.db uv run uvicorn app.main:app --port 8765
```

and run the specs with `BASE_URL=http://localhost:8765`.

(The frontend must be built and served by the backend at `/`; see the root README / Dockerfile.)
Or just run the production container with a fresh volume:

```bash
docker run --rm -p 8000:8000 -e LLM_MOCK=true --tmpfs /app/db finally
```

Then:

```bash
cd test
npm install
npx playwright install chromium
npx playwright test                       # BASE_URL defaults to http://localhost:8000
BASE_URL=http://localhost:3000 npx playwright test   # another host
npx playwright test 06-chat               # a single spec
npx playwright show-report
```

Re-running against the same DB: everything except `01-fresh-start` is re-runnable; delete the DB file
(or restart with a new `DB_PATH`) to run `01` again.

## Selectors

Specs rely on the PLAN §10 `data-testid`s. For elements without a mandated test id they try, in order:

- watchlist add input: `watchlist-add-input`, `watchlist-input` (submitted with Enter)
- watchlist remove: `watchlist-remove-<TICKER>`, else a button named remove/delete/× in the row
- heatmap: `portfolio-heatmap` · P&L chart: `pnl-chart` (must contain the Lightweight Charts canvas)

Connection status / chip colour is read from `data-status`/`aria-label`/`title`/class/text
(e.g. `connected`, `reconnecting`, `executed`, `failed`), falling back to computed colour hue.
