# Review: Changes Since Last Commit

## Findings

### Medium: Massive trade timestamps are dropped for real SDK snapshots

- Location: `backend/app/market/massive_client.py:154-156`, `backend/tests/market/test_session_and_tracking.py:158-164`
- `_extract_price()` still reads `last_trade.timestamp`, but the installed Massive SDK's stock `LastTrade` model exposes `sip_timestamp` / `participant_timestamp` rather than `timestamp`. The new test uses a `SimpleNamespace(timestamp=...)`, so it verifies the helper against a shape the real SDK does not produce.
- Impact: in Massive mode, valid last-trade prices are cached with `timestamp=None`, so `PriceCache.update()` substitutes the poller's wall-clock time. The UI/API will show freshness based on poll time instead of exchange trade time, and stale after-hours or delayed data can look current.
- Recommendation: read `sip_timestamp` first, then fall back to `participant_timestamp` and finally `timestamp` if supporting older/fake objects. Add a test using `massive.rest.models.snapshot.TickerSnapshot.from_dict(...)` or a namespace with `sip_timestamp`.

### Medium: Shared Stop hook runs Codex and rewrites the review on every Claude stop

- Location: `.claude/settings.json:3-8`, `independent-reviewer/hooks/hooks.json:3-8`
- The tracked project settings now install a `Stop` hook that runs `codex exec "Review all changes since the last commit and write results to a file name planning/REVIEW.md."`
- Impact: every Claude session that stops in this repo can spawn another agent, spend tokens, inspect the whole worktree, and rewrite `planning/REVIEW.md`, even for unrelated work. Because it is in tracked project config, this behavior follows the repo to other collaborators.
- Recommendation: keep this as a manual command/plugin action, or move it to local/untracked settings with an explicit opt-in guard.

### Medium: Root README Quick Start points to startup files that do not exist yet

- Location: `README.md:23-30`, `README.md:50-63`
- The new Quick Start tells users to run `./scripts/start_mac.sh` or `.\scripts\start_windows.ps1`, then open `http://localhost:8000`, but this change set has no `scripts/` directory, no frontend, no Dockerfile, and no FastAPI app entrypoint.
- Impact: the first setup path fails immediately for a fresh reader. The Status section later says these pieces are still in progress, but a Quick Start is usually read as executable current-state guidance.
- Recommendation: make the top-level Quick Start use only working backend commands for now, and move the full-app script commands under a clearly marked "planned" or "once implemented" section.

### Low: Shared Claude plugin configuration was moved into an untracked local file

- Location: `.claude/settings.json:1-14`, `.claude/settings.local.json:1-7`
- The tracked `.claude/settings.json` used to enable the official `frontend-design`, `context7`, and `playwright` plugins. Those settings were removed from the tracked file and now appear only in untracked `.claude/settings.local.json`.
- Impact: fresh checkouts no longer receive the shared plugin setup, while the local settings file is easy to accidentally commit because `.gitignore` does not ignore it.
- Recommendation: either restore shared plugin config in `.claude/settings.json` alongside any desired hooks, or add `.claude/settings.local.json` to `.gitignore` and document that plugin setup is local.

## Notes

- Reviewed tracked diffs plus untracked files: `.claude-plugin/`, `.claude/agents/`, `.claude/commands/`, `.claude/settings.local.json`, `.env.example`, `backend/app/market/tickers.py`, `backend/app/market/tracker.py`, `backend/tests/market/test_session_and_tracking.py`, `db/.gitkeep`, and `independent-reviewer/`.
- The market tracker, ticker validation, cache versioning on removal, fresh SSE router factory, and session baseline behavior are covered by the new tests and look consistent with the updated planning docs.

## Verification

- `uv run pytest` initially failed because the default uv cache lock at `C:\Users\benco\AppData\Local\uv\cache\.lock` was inaccessible in this environment.
- Reran with `UV_CACHE_DIR` inside the workspace: `uv run pytest` passed, 101 tests.
- `uv run ruff check .` passed.
- `git diff --check HEAD` passed, with only Git's existing line-ending/global-ignore warnings.

## Resolution (2026-11-30)

| Finding | Resolution |
|---|---|
| Massive trade timestamps dropped | `_trade_timestamp()` in `massive_client.py` reads `sip_timestamp`, then `participant_timestamp`, then `timestamp`. `_to_epoch_seconds()` infers the unit from magnitude, because the snapshot's `lastTrade.t` is **nanoseconds**, not milliseconds: renaming the field alone would have produced timestamps 10^6× too large. New tests build a real `TickerSnapshot.from_dict(...)` and cover the s/ms/µs/ns units and invalid values. |
| Shared Stop hook runs Codex | Removed from the tracked `.claude/settings.json`. The hook is still available opt-in through the `independent-reviewer` plugin, which only runs for people who install it. |
| README Quick Start points to missing files | Quick Start now lists only the working backend commands. The Docker start scripts moved to a "Full app (planned, not built yet)" section, and the unbuilt directories are labeled "planned". |
| Plugin config moved to an untracked file | `enabledPlugins` (frontend-design, context7, playwright) restored in the tracked `.claude/settings.json`. `.claude/settings.local.json` added to `.gitignore`. |
| Archived review §3.4 (`version` read without the lock) | `PriceCache.version` now reads under `self._lock`. The other archived items were already fixed. |

Verification: `uv run --extra dev pytest`: 112 passed (was 101). `ruff check app tests`: clean.
