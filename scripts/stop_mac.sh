#!/usr/bin/env bash
# Stop and remove the FinAle Bencosme container (macOS/Linux). Idempotent.
# The 'finally-data' volume is NOT removed, so your portfolio persists.
set -euo pipefail

CONTAINER="finally"

if [[ -n "$(docker ps -aq -f "name=^${CONTAINER}$")" ]]; then
  docker rm -f "$CONTAINER" >/dev/null
  echo "FinAle Bencosme stopped. Data is kept in the 'finally-data' volume."
else
  echo "FinAle Bencosme is not running."
fi
