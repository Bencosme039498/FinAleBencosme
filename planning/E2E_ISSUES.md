# E2E Issues

Issues found by the Playwright suite in `test/`. The Integration Tester maintains this file. Owners fix their issues and mark the status.
Run: `docker compose -f test/docker-compose.test.yml up --build --abort-on-container-exit --exit-code-from playwright`
(then `docker compose -f test/docker-compose.test.yml down -v`).

## Latest run: 2026-11-30, docker compose, image built from the current tree

**16/16 passed**, and a second run from a fresh tmpfs DB also passed (no flakes).

| Spec | Result |
|---|---|
| 01-fresh-start | pass |
| 02-watchlist (UI add/remove) | pass |
| 03-buy | pass |
| 04-sell (partial, oversell rejected, full) | pass |
| 05-portfolio-viz (heatmap colours/sizes, P&L chart canvas) | pass |
| 06-chat ×4 (buy→green chip, failing sell→red chip + ⚠️, history restore, watch/unwatch) | pass |
| 07-sse-resilience (setOffline) | pass |
| 08-api ×6 (§8 shapes, error codes, SSE format incl. `retry: 1000`) | pass |

## Open app issues

| # | Owner | Status | Summary |
|---|---|---|---|
| none | | | |

## Notes

- **Test-infra (fixed):** the compose service was first named `app`. `.app` is an HSTS-preloaded TLD, so Chromium
  upgraded `http://app:8000` to https and every page navigation failed with `ERR_SSL_PROTOCOL_ERROR`. The service
  is now `finally`. Don't name the service `app`.
- **R1 (resolved):** the frontend exposes `watchlist-input`, `remove-<TICKER>`, `heatmap` / `heatmap-cell-<TICKER>`
  (`data-pnl`), `pnl-chart` (`data-points`), `position-qty-<TICKER>`, and `data-status` on `connection-status` and
  `chat-action`. The specs use these.
- Local (non-Docker) runs need the frontend served from `backend/static/` (`config.STATIC_DIR` has no env override).
  Port 8000 is busy on the dev host, so use e.g. 8765 with `BASE_URL`.
