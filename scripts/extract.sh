#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONUTF8=1
raw="${ENERGYMAP_DATA_DIR:-data}/raw"
base="https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets"
geo="https://etalab-datasets.geo.data.gouv.fr/contours-administratifs/2025/geojson/regions-1000m.geojson"
fields="code_insee_region,libelle_region,nature,date,heure,date_heure,consommation,nucleaire,hydraulique,eolien,solaire,thermique,bioenergies"
mkdir -p "$raw"
tmp=$(mktemp -d "$raw/.download.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT

download() {
    local file=$1
    shift
    if ! curl --fail --location --silent --show-error --compressed \
        --connect-timeout 12 --max-time 600 --retry 2 --retry-delay 2 \
        --output "$file" "$@" || [[ ! -s "$file" ]]; then
        echo "Échec du téléchargement de $(basename "$file")." >&2
        return 1
    fi
}

export_csv() {
    download "$1" --get "$api/exports/csv" --data-urlencode "where=$2" \
        --data-urlencode "select=$fields" --data-urlencode 'timezone=Europe/Paris' \
        --data-urlencode 'delimiter=;'
}

partition() {
    local name=$1 begin=$2 end=$3 count=$4 version=$5
    version=${version%$'\r'}
    local output="$raw/$name.csv"
    if [[ "$force" != "--force" && -s "$output" ]]; then
        if [[ -f "$output.version" && "$(tr -d '\r\n' < "$output.version")" == "$version" ]]; then
            echo "Cache : $name ($count lignes)."
            return
        fi
        # L'index RTE peut momentanément perdre une partie d'une année définitive.
        local full
        if [[ "$source" == archive && -s "$output.version" ]] && \
            full=$(python -m energymap.catalog cached-full "$output" "$begin" "$end" "$count"); then
            echo "$name : archive complète vérifiée en cache ($full lignes, $count actuellement annoncées)."
            printf '%s\t%s\n' "$full" "$(tr -d '\r\n' < "$output.version")" > "$tmp/$name.reprise"
            return
        fi
        if [[ "$name" == eco2mix-2025 && ! -e "$output.version" ]] && \
           [[ "$(python -m energymap.catalog count "$output")" == "$count" ]]; then
            printf '%s\n' "$version" > "$output.version"
            echo "Export 2025 existant repris."
            return
        fi
    fi
    echo "Téléchargement de $name ($count lignes annoncées)…"
    # Le fuseau de la requête est Paris. date_heure est le champ typé de l'API.
    local condition="date_heure >= date'$begin' AND date_heure < date'$end'" received
    export_csv "$tmp/$name.csv" "$condition" || return 1
    local check=(python -m energymap.catalog count "$tmp/$name.csv")
    if [[ -s "$output.version" && "$force" != "--force" ]]; then
        check+=("$output")
    fi
    received=$("${check[@]}") || return 1
    if [[ "$received" != "$count" ]]; then
        # Pendant une réindexation, le regroupement du catalogue peut être en retard.
        download "$tmp/$name.json" --get "$api/records" --data-urlencode "where=$condition" \
            --data-urlencode 'limit=0' --data-urlencode 'timezone=Europe/Paris' || return 1
        count=$(python -c 'import json,sys; print(json.load(open(sys.argv[1]))["total_count"])' "$tmp/$name.json")
        count=${count%$'\r'}
        if [[ "$received" != "$count" ]]; then
            if [[ "$source" == archive && "$received" -gt "$count" ]] && \
                python -m energymap.catalog full "$tmp/$name.csv" "$begin" "$end"; then
                echo "$name : couverture annuelle complète vérifiée pendant la réindexation RTE."
            else
                echo "$name : $received lignes reçues pour $count annoncées par le filtre." >&2
                return 1
            fi
        fi
    fi
    if [[ "$received" != "$4" ]]; then
        printf '%s\t%s\n' "$received" "$version" > "$tmp/$name.reprise"
    fi
    rm -f -- "$output.version"
    mv -f "$tmp/$name.csv" "$output"
    printf '%s\n' "$version" > "$tmp/$name.version"
    mv -f "$tmp/$name.version" "$output.version"
}

extract() {
    local source=$1 api pattern
    if [[ "$source" == archive ]]; then
        api="$base/eco2mix-regional-cons-def"
        pattern=YYYY
        if [[ ! -s "$raw/regions-2025.geojson" || "$force" == "--force" ]]; then
            download "$tmp/regions.geojson" "$geo"
            mv -f "$tmp/regions.geojson" "$raw/regions-2025.geojson"
        fi
    else
        api="$base/eco2mix-regional-tr"
        pattern=YYYY-MM
    fi
    download "$tmp/$source.json" "$api"
    download "$tmp/$source-periodes.json" --get "$api/records" \
        --data-urlencode "group_by=date_format(date_heure,'$pattern') as periode,nature" \
        --data-urlencode 'select=count(*) as n,min(date_heure) as debut,max(date_heure) as fin' \
        --data-urlencode 'limit=100' --data-urlencode 'timezone=Europe/Paris'
    python -m energymap.catalog plan "$tmp" "$source" > "$tmp/$source.tsv"
    if [[ "$source" == archive && ! -f "$raw/catalogue-archive.tsv" ]]; then
        export_csv "$tmp/temoin.csv" "date_heure >= date'2025-01-01' AND date_heure < date'2025-01-02'"
        python -m energymap.probe "$tmp/temoin.csv"
        mv -f "$tmp/temoin.csv" "$raw/temoin.csv"
    fi
    # Deux exports simultanés au maximum. Chaque fichier terminé est réutilisable après interruption.
    local pids=() status=0
    while IFS=$'\t' read -r name begin end count version; do
        partition "$name" "$begin" "$end" "$count" "$version" &
        pids+=("$!")
        if [[ ${#pids[@]} -eq 2 ]]; then
            for pid in "${pids[@]}"; do wait "$pid" || status=1; done
            pids=()
        fi
    done < "$tmp/$source.tsv"
    for pid in "${pids[@]}"; do wait "$pid" || status=1; done
    if [[ $status -ne 0 ]]; then return 1; fi
    while IFS=$'\t' read -r name begin end count version; do
        if [[ -f "$tmp/$name.reprise" ]]; then
            IFS=$'\t' read -r count version < "$tmp/$name.reprise"
        fi
        printf '%s\t%s\t%s\t%s\t%s\n' "$name" "$begin" "$end" "$count" "$version"
    done < "$tmp/$source.tsv" > "$tmp/$source-valide.tsv"
    mv -f "$tmp/$source-valide.tsv" "$raw/catalogue-$source.tsv"
}

force=${2:-}
case "${1:-all}" in
    all) extract archive; extract direct ;;
    archive|direct) extract "$1" ;;
    *) echo "Utilisation : bash scripts/extract.sh [all|archive|direct] [--force]" >&2; exit 2 ;;
esac
