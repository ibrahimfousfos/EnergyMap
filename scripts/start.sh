#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1

case "${1:-serve}" in
    ingest)
        exec python -m energymap.sync --force
        ;;
    serve)
        python -m energymap.sync
        python -m energymap.sync watch &
        updater=$!
        python -m streamlit run app.py --server.address=0.0.0.0 --server.port=8501 &
        server=$!
        trap 'kill "$updater" "$server" 2>/dev/null || true' EXIT
        trap 'exit 0' TERM INT
        wait "$server"
        ;;
    *)
        echo "Utilisation : bash scripts/start.sh [serve|ingest]" >&2
        exit 2
        ;;
esac
