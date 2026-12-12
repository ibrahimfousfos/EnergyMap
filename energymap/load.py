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
    return f"""
        CASE WHEN upper(trim({name})) IN ('', 'ND', '-') THEN NULL
             WHEN {name} IS NULL THEN NULL
             WHEN isfinite(try_cast({name} AS DOUBLE)) THEN {name}::DOUBLE
             ELSE error('Valeur numérique invalide pour {name} : ' || {name})
        END AS {name}"""


def setup(con):
    con.execute(f"SET TimeZone = '{TIMEZONE}'")
    columns = ", ".join(f"{m} DOUBLE" for m in MEASURES)
    con.execute(f"""
        CREATE TABLE IF NOT EXISTS mesures_sources (
            fichier VARCHAR, source VARCHAR, nature VARCHAR, code VARCHAR, instant TIMESTAMPTZ,
            {columns}, PRIMARY KEY (source, code, instant)
        );
        CREATE TABLE IF NOT EXISTS ecarts_horaires (
            fichier VARCHAR, code VARCHAR, instant TIMESTAMPTZ, jour_source DATE,
            heure_source VARCHAR, {columns}
        );
        CREATE TABLE IF NOT EXISTS imports (
            fichier VARCHAR PRIMARY KEY, version VARCHAR, lignes BIGINT, dernier TIMESTAMPTZ
        );
        CREATE OR REPLACE VIEW releves AS
            SELECT * EXCLUDE (fichier) FROM mesures_sources WHERE source = 'archive'
            UNION ALL
            SELECT d.* EXCLUDE (fichier) FROM mesures_sources d
            WHERE d.source = 'direct' AND NOT EXISTS (
                SELECT 1 FROM mesures_sources a WHERE a.source = 'archive'
                AND a.code = d.code AND a.instant = d.instant
            );
    """)


def load_measures(con, path: Path, source="archive", bounds=None):
    """Charge une partition. L'appelant publie la base une fois tous les contrôles passés."""
    setup(con)
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE brut AS
        FROM read_csv(?, delim=';', header=true, all_varchar=true, strict_mode=true)
    """,
        [str(path)],
    )
    columns = {r[0] for r in con.execute("DESCRIBE brut").fetchall()}
    check_schema(columns)
    step = 15 if source == "direct" else 30
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE mesures AS
        SELECT code_insee_region AS code, date_heure::TIMESTAMPTZ AS instant,
               date::DATE AS jour_source, heure AS heure_source, nature,
               try_cast(date || ' ' || heure AS TIMESTAMP) AS murale,
               {", ".join(_power(name) for name in MEASURES)},
               regexp_matches(date_heure, '(Z|[+-][0-9]{{2}}:[0-9]{{2}})$') AS avec_fuseau
        FROM brut
    """)
    con.execute("DROP TABLE brut")
    if con.execute(f"""
        SELECT 1 FROM mesures WHERE code IS NULL OR code NOT IN (SELECT code FROM regions)
            OR instant IS NULL OR avec_fuseau IS DISTINCT FROM TRUE OR murale IS NULL
            OR jour_source IS DISTINCT FROM instant::DATE OR minute(instant) % {step} <> 0
            OR instant <> date_trunc('minute', instant) LIMIT 1
    """).fetchone():
        raise ValueError(f"{path.name} : région, date, pas ou décalage UTC invalide.")
    if (
        bounds
        and con.execute(
            """
        SELECT 1 FROM mesures WHERE jour_source < ? OR jour_source >= ? LIMIT 1
    """,
            bounds,
        ).fetchone()
    ):
        raise ValueError(f"{path.name} contient des données hors période.")
    if con.execute("""
        SELECT 1 FROM mesures GROUP BY code, instant, heure_source HAVING count(*) > 1 LIMIT 1
    """).fetchone():
        raise ValueError(f"Doublon inattendu dans {path.name}.")
    con.execute("""
        CREATE OR REPLACE TEMP TABLE ecarts AS FROM mesures
        WHERE murale <> timezone('Europe/Paris', instant)
    """)
    # Une heure locale inexistante ne survit pas à un aller-retour via le fuseau.
    if con.execute("""
        SELECT 1 FROM ecarts e
        WHERE timezone('Europe/Paris', e.murale) <> e.instant OR NOT EXISTS (
            SELECT 1 FROM mesures m WHERE m.code = e.code AND m.instant = e.instant
              AND m.murale = timezone('Europe/Paris', m.instant)
        ) LIMIT 1
    """).fetchone():
        raise ValueError(f"Incohérence inattendue entre heure locale et instant dans {path.name}.")
    measures = ", ".join(MEASURES)
    con.execute("DELETE FROM ecarts_horaires WHERE fichier = ?", [path.name])
    con.execute(
        f"""
        INSERT INTO ecarts_horaires SELECT ?, code, instant, jour_source, heure_source,
               {measures} FROM ecarts
    """,
        [path.name],
    )
    con.execute("DELETE FROM mesures_sources WHERE fichier = ?", [path.name])
    valid = "murale = timezone('Europe/Paris', instant)"
    any_value = " OR ".join(f"{m} IS NOT NULL" for m in MEASURES)
    if source == "direct":
        # Deux quarts consécutifs du même instant absolu de 30 min, même lors du repli d'octobre.
        powers = ", ".join(f"CASE WHEN count({m}) = 2 THEN avg({m}) END AS {m}" for m in MEASURES)
        con.execute(
            f"""
            INSERT INTO mesures_sources
            WITH paires AS (
                SELECT code, time_bucket(INTERVAL '30 minutes', instant) AS debut,
                       min(nature) AS nature, {powers}
                FROM mesures WHERE {valid} AND instant <= now()
                GROUP BY code, debut HAVING count(*) = 2
            )
            SELECT ?, 'direct', nature, code, debut, {measures} FROM paires
            WHERE {any_value} ORDER BY debut, code
        """,
            [path.name],
        )
    else:
        con.execute(
            f"""
            INSERT INTO mesures_sources
            SELECT ?, 'archive', nature, code, instant, {measures} FROM mesures
            WHERE {valid} ORDER BY instant, code
        """,
            [path.name],
        )
    stats = con.execute(f"""
        SELECT count(*), max(instant) FILTER (WHERE ({any_value}) AND instant <= now()) FROM mesures
    """).fetchone()
    con.execute("DROP TABLE mesures; DROP TABLE ecarts")
    return stats
