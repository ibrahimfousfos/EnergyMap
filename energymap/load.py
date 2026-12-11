"""Typage, contrôle et chargement des deux exports dans DuckDB."""

import json
from pathlib import Path

import duckdb

from energymap.config import CODES, MEASURES, TIMEZONE
from energymap.probe import check_schema


def load_regions(con: duckdb.DuckDBPyConnection, path: Path):
    geo = json.loads(path.read_text(encoding="utf-8"))
    con.execute("CREATE TABLE regions (code VARCHAR PRIMARY KEY, nom VARCHAR, geometrie JSON)")
    for feature in geo["features"]:
        props = feature["properties"]
        if props["code"] not in CODES:
            continue
        shape = feature["geometry"]
        if shape["type"] not in {"Polygon", "MultiPolygon"} or not shape["coordinates"]:
            raise ValueError(f"Contour invalide pour {props['nom']}")
        con.execute(
            "INSERT INTO regions VALUES (?, ?, ?)",
            [props["code"], props["nom"], json.dumps(shape)],
        )
    if con.execute("SELECT count(*) FROM regions").fetchone()[0] != len(CODES):
        raise ValueError("Le GeoJSON ne couvre pas les 12 codes INSEE attendus.")


def _power(name: str) -> str:
    # RTE publie notamment l'éolien sous forme de texte. Un blanc reste NULL.
    return f"""
        CASE WHEN nullif(trim({name}), '') IS NULL THEN NULL
             WHEN isfinite(try_cast({name} AS DOUBLE)) THEN {name}::DOUBLE
             ELSE error('Valeur numérique invalide pour {name} : ' || {name})
        END AS {name}"""


def load_measures(con: duckdb.DuckDBPyConnection, path: Path):
    con.execute(f"SET TimeZone = '{TIMEZONE}'")
    con.execute(
        """
        CREATE TEMP TABLE brut AS
        FROM read_csv(?, delim=';', header=true, all_varchar=true, strict_mode=true)
    """,
        [str(path)],
    )
    check_schema(col[0] for col in con.execute("DESCRIBE brut").fetchall())
    invalid = con.execute("""
        SELECT count(*) FROM brut
        WHERE code_insee_region IS NULL OR code_insee_region NOT IN (SELECT code FROM regions)
           OR libelle_region IS NULL OR date IS NULL OR heure IS NULL OR date_heure IS NULL
           OR NOT regexp_matches(date_heure, '(Z|[+-][0-9]{2}:[0-9]{2})$')
           OR NOT regexp_full_match(heure, '([01][0-9]|2[0-3]):(00|30)')
    """).fetchone()[0]
    if invalid:
        raise ValueError(f"{invalid} ligne(s) sans région ou horodatage valide avec décalage UTC.")

    con.execute(f"""
        CREATE TEMP TABLE mesures AS
        SELECT code_insee_region AS code, date_heure::TIMESTAMPTZ AS instant,
               date::DATE AS jour_source, heure AS heure_source,
               {", ".join(_power(name) for name in MEASURES)}
        FROM brut
    """)
    con.execute("DROP TABLE brut")
    if con.execute("""
        SELECT 1 FROM mesures WHERE year(instant) <> 2025 OR jour_source <> instant::DATE
          OR minute(instant) NOT IN (0, 30) OR second(instant) <> 0
          OR instant <> date_trunc('minute', instant)
        LIMIT 1
    """).fetchone():
        raise ValueError("Horodatage hors de 2025 ou incompatible avec le pas demi-horaire.")

    # En mars 2025, ODRÉ publie aussi 02:00 et 02:30, inexistants à Paris.
    # N'isoler ces lignes que si la vraie mesure de 03:xx existe au même instant.
    con.execute("""
        CREATE TABLE ecarts_horaires AS FROM mesures
        WHERE heure_source <> strftime(instant, '%H:%M')
    """)
    if con.execute("""
        SELECT 1 FROM ecarts_horaires e
        WHERE jour_source <> DATE '2025-03-30' OR heure_source NOT IN ('02:00', '02:30')
           OR strftime(instant, '%H:%M') <> '03' || right(heure_source, 3)
           OR NOT EXISTS (
                SELECT 1 FROM mesures m WHERE m.code = e.code AND m.instant = e.instant
                    AND m.heure_source = strftime(m.instant, '%H:%M')
           )
        LIMIT 1
    """).fetchone():
        raise ValueError("Incohérence inattendue entre heure locale et instant RTE.")
    if con.execute("""
        SELECT 1 FROM mesures GROUP BY code, instant, heure_source HAVING count(*) > 1
        LIMIT 1
    """).fetchone():
        raise ValueError("Doublon inattendu pour une région et un instant.")
    con.execute(f"""
        CREATE TABLE releves AS
        SELECT code, instant, {", ".join(MEASURES)} FROM mesures
        WHERE heure_source = strftime(instant, '%H:%M')
        ORDER BY instant, code
    """)
    con.execute("ALTER TABLE releves ADD PRIMARY KEY (code, instant)")
    con.execute("DROP TABLE mesures")


def load(con: duckdb.DuckDBPyConnection, raw: Path):
    load_regions(con, raw / "regions-2025.geojson")
    load_measures(con, raw / "eco2mix-2025.csv")
    region_count, first, last = con.execute("""
        SELECT count(DISTINCT code), min(instant::DATE), max(instant::DATE) FROM releves
    """).fetchone()
    if (region_count, str(first), str(last)) != (12, "2025-01-01", "2025-12-31"):
        raise ValueError("Export tronqué. Les 12 régions et les bornes de 2025 sont requises.")
