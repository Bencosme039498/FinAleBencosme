#!/usr/bin/env bash
# Start FinAle Bencosme in Docker (macOS/Linux). Idempotent: safe to run repeatedly.
#
# Usage: ./scripts/start_mac.sh [--build] [--no-open]
#   --build    rebuild the image even if it already exists
#   --no-open  don't open the browser
set -euo pipefail

IMAGE="finally"
CONTAINER="finally"
VOLUME="finally-data"
PORT="${PORT:-8000}"
URL="http://localhost:${PORT}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

BUILD=0
OPEN=1
for arg in "$@"; do
  case "$arg" in
    --build) BUILD=1 ;;
    --no-open) OPEN=0 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  echo "Error: docker is not installed or not on PATH." >&2
  exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "Error: the Docker daemon is not running. Start Docker Desktop and retry." >&2
  exit 1
fi

# Build the image if missing or if --build was passed
if [[ "$BUILD" -eq 1 ]] || ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "Building image '$IMAGE'..."
  docker build -t "$IMAGE" .
fi

# Already running? Nothing to do (unless we just rebuilt, then restart it).
if [[ -n "$(docker ps -q -f "name=^${CONTAINER}$")" ]]; then
  if [[ "$BUILD" -eq 1 ]]; then
    echo "Restarting container '$CONTAINER' with the new image..."
    docker rm -f "$CONTAINER" >/dev/null
  else
    echo "FinAle Bencosme is already running at $URL"
    exit 0
  fi
fi

# Remove a stopped container with the same name
if [[ -n "$(docker ps -aq -f "name=^${CONTAINER}$")" ]]; then
  docker rm "$CONTAINER" >/dev/null
fi

ENV_ARGS=()
if [[ -f .env ]]; then
  ENV_ARGS=(--env-file .env)
else
  echo "Warning: no .env file found. Copy .env.example to .env and set OPENROUTER_API_KEY (or LLM_MOCK=true) to enable AI chat." >&2
fi

docker run -d \
  --name "$CONTAINER" \
  -v "${VOLUME}:/app/db" \
  -p "${PORT}:8000" \
  ${ENV_ARGS[@]+"${ENV_ARGS[@]}"} \
  "$IMAGE" >/dev/null

echo "FinAle Bencosme is starting at $URL"

if [[ "$OPEN" -eq 1 ]]; then
  if command -v open >/dev/null 2>&1; then
    open "$URL" >/dev/null 2>&1 || true
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$URL" >/dev/null 2>&1 || true
  fi
fi
