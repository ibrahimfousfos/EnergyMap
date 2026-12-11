#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1
db="${ENERGYMAP_DATA_DIR:-data}/energymap.duckdb"

ingest() {
    bash scripts/extract.sh
    python -m energymap.ingest
}

case "${1:-serve}" in
    ingest)
        ingest
        ;;
    serve)
        if [[ -s "$db" ]]; then
            echo "Réutilisation de $db."
        else
            echo "Premier démarrage, préparation des données 2025…"
            ingest
        fi
        exec python -m streamlit run app.py --server.address=0.0.0.0 --server.port=8501
        ;;
    *)
        echo "Utilisation : bash scripts/start.sh [serve|ingest]" >&2
        exit 2
        ;;
esac
