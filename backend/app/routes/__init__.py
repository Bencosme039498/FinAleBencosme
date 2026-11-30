"""REST API routers."""

from . import chat, health, portfolio, watchlist

API_ROUTERS = [health.router, portfolio.router, watchlist.router, chat.router]

__all__ = ["API_ROUTERS"]
