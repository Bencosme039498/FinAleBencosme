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

Requires Docker. Everything runs in one container on port 8000.

```bash
cp .env.example .env              # set OPENROUTER_API_KEY, or LLM_MOCK=true for offline chat
./scripts/start_mac.sh            # macOS/Linux
.\scripts\start_windows.ps1       # Windows PowerShell
```

Then open http://localhost:8000 (the start script opens it for you).

| Script | What it does |
|---|---|
| `start_mac.sh [--build] [--no-open]` / `start_windows.ps1 [-Build] [-NoOpen]` | Builds the `finally` image if it's missing (or when `--build`/`-Build` is passed), then runs the `finally` container with the `finally-data` volume and `.env` |
| `stop_mac.sh` / `stop_windows.ps1` | Stops and removes the container. The `finally-data` volume (your portfolio) is kept |

Both are safe to run repeatedly. If PowerShell blocks the script, run `Set-ExecutionPolicy -Scope Process Bypass` first.

Without the scripts:

```bash
docker build -t finally .
docker run -d --name finally -v finally-data:/app/db -p 8000:8000 --env-file .env finally
# or: docker compose up -d --build    /   docker compose down
```

To start over with a fresh $10,000 portfolio, stop the app and run `docker volume rm finally-data`.

### Backend development

```bash
cd backend
uv sync --extra dev                 # Windows: uv sync --python 3.13 --extra dev
uv run --extra dev pytest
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
frontend/   Next.js app (planned)
planning/   Spec (PLAN.md) and agent docs
scripts/    Docker start/stop scripts
test/       Playwright E2E tests (planned)
db/         SQLite volume mount
```

## Status

The market data layer is built and tested. The API routes, frontend, Docker setup and E2E tests are still in progress. See [`planning/PLAN.md`](planning/PLAN.md) for the full spec.

## License

See [LICENSE](LICENSE).
