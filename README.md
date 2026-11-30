# FinAle Bencosme — AI Trading Workstation

A Bloomberg-style trading terminal with an AI copilot. It streams live prices, runs a simulated $10,000 portfolio, and includes a chat assistant that can analyze your positions and place trades for you.

This is the capstone project for an agentic AI coding course. Coding agents build the whole app and coordinate through the docs in `planning/`.

## Features

- Live price streaming over SSE, with green/red flashes and sparklines
- Market orders on a simulated portfolio, with a positions table, P&L chart and heatmap
- AI chat (LiteLLM → OpenRouter → Cerebras) that can execute trades and manage the watchlist
- Built-in market simulator by default, or real data from the Massive (Polygon.io) API

## Stack

| Layer | Tech |
|---|---|
| Frontend | Next.js + TypeScript (static export), Tailwind, Lightweight Charts |
| Backend | FastAPI (Python 3.12, `uv`), SSE |
| Database | SQLite (`db/finally.db`) |
| Deployment | Single Docker container on port 8000 |

## Quick Start

```bash
cp .env.example .env          # add OPENROUTER_API_KEY, or set LLM_MOCK=true
./scripts/start_mac.sh        # Windows: .\scripts\start_windows.ps1
```

Then open http://localhost:8000.

### Backend development

```bash
cd backend
uv sync --extra dev
uv run pytest
uv run python market_data_demo.py   # terminal demo of the price simulator
```

## Configuration

| Variable | Purpose |
|---|---|
| `OPENROUTER_API_KEY` | Required for AI chat |
| `MASSIVE_API_KEY` | Optional. Uses real market data instead of the simulator |
| `LLM_MOCK` | `true` returns deterministic mock chat replies (for tests) |
| `DB_PATH` | Optional. Path to the SQLite file |

## Project Layout

```
backend/    FastAPI app (market data, portfolio, chat)
frontend/   Next.js app
planning/   Spec (PLAN.md) and agent docs
scripts/    Docker start/stop scripts
test/       Playwright E2E tests
db/         SQLite volume mount
```

## Status

The market data layer is built and tested. The API routes, frontend, Docker setup and E2E tests are still in progress. See [`planning/PLAN.md`](planning/PLAN.md) for the full spec.

## License

See [LICENSE](LICENSE).
