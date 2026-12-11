#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

raw="${ENERGYMAP_DATA_DIR:-data}/raw"
api="https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/eco2mix-regional-cons-def/exports/csv"
geo="https://etalab-datasets.geo.data.gouv.fr/contours-administratifs/2025/geojson/regions-1000m.geojson"
mkdir -p "$raw"
tmp=$(mktemp -d "$raw/.download.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT

download() {
    local file=$1
    shift
    echo "Téléchargement de $file…"
    if ! curl --fail --location --silent --show-error --compressed \
        --connect-timeout 20 --max-time 600 --retry 3 --retry-delay 3 \
        --output "$tmp/$file" "$@" || [[ ! -s "$tmp/$file" ]]; then
        echo "Échec du téléchargement de $file. Vérifiez le réseau et la disponibilité de la source." >&2
        exit 1
    fi
}

export_csv() {
    download "$1" --get "$api" --data-urlencode "where=$2" \
        --data-urlencode 'timezone=Europe/Paris' --data-urlencode 'delimiter=;'
}

start="date_heure >= '2025-01-01T00:00:00+01:00'"
export_csv temoin.csv "$start AND date_heure < '2025-01-02T00:00:00+01:00'"
python -m energymap.probe "$tmp/temoin.csv"
export_csv eco2mix-2025.csv "$start AND date_heure < '2026-01-01T00:00:00+01:00'"
download regions-2025.geojson "$geo"
mv -f "$tmp"/{temoin.csv,eco2mix-2025.csv,regions-2025.geojson} "$raw/"
echo "Fichiers bruts conservés dans $raw."
