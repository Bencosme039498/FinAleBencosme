"""FastAPI application entrypoint: ``uvicorn app.main:app``."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

# Importing app.config loads .env before anything reads the environment.
from app import config, db
from app.errors import install_error_handlers
from app.market import MarketTracker, PriceCache, create_market_data_source, create_stream_router
from app.routes import API_ROUTERS
from app.services.portfolio import record_snapshot

logger = logging.getLogger(__name__)


async def _snapshot_loop(cache: PriceCache, interval: float) -> None:
    """Record a portfolio snapshot every ``interval`` seconds."""
    while True:
        await asyncio.sleep(interval)
        try:
            with closing(db.get_connection()) as conn:
                record_snapshot(conn, cache)
        except Exception:
            logger.exception("Portfolio snapshot failed")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    cache: PriceCache = app.state.price_cache

    # 1. Initialize / seed the database
    db.init_db()

    # 2. Load watchlist and held tickers
    with closing(db.get_connection()) as conn:
        watched = [row["ticker"] for row in db.list_watchlist(conn)]
        held = [row["ticker"] for row in db.list_positions(conn)]

    # 3. Start market data for watchlist ∪ held
    source = create_market_data_source(cache)
    tracker = MarketTracker(source)
    app.state.source = source
    app.state.tracker = tracker
    await tracker.start(watched=watched, held=held)

    # 4. Startup snapshot so the P&L chart is never empty
    with closing(db.get_connection()) as conn:
        record_snapshot(conn, cache)

    # 5. Periodic snapshots
    task = asyncio.create_task(
        _snapshot_loop(cache, config.SNAPSHOT_INTERVAL_SECONDS), name="portfolio-snapshots"
    )
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        await tracker.stop()


def create_app() -> FastAPI:
    app = FastAPI(title="FinAle Bencosme", lifespan=lifespan)
    app.state.price_cache = PriceCache()
    install_error_handlers(app)

    for router in API_ROUTERS:
        app.include_router(router)
    app.include_router(create_stream_router(app.state.price_cache))

    # Static frontend last, so it never shadows /api routes.
    if config.STATIC_DIR.is_dir():
        app.mount("/", StaticFiles(directory=config.STATIC_DIR, html=True), name="static")
    return app


app = create_app()
