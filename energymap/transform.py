"""Calendrier réel de Paris et indicateurs aux trois granularités."""

import duckdb

from energymap.config import MEASURES, TIMEZONE


def aggregate(con: duckdb.DuckDBPyConnection, period: str):
    """N'afficher une énergie que si toute la série correspondante est connue."""
    group = {"jour": "jour", "mois": "date_trunc('month', jour)::DATE"}[period]
    totals = ",\n".join(
        f"CASE WHEN count({m}) = count(*) THEN sum({m}) * 0.5 END AS {m}_mwh" for m in MEASURES
    )
    con.execute(f"""
        CREATE TABLE bilan_{period} AS
        WITH energies AS (
            SELECT code, {group} AS periode, count(*) AS attendus,
                   count(*) FILTER (WHERE present) AS recus,
                   count(*) FILTER (WHERE complet) AS complets,
                   {totals}
            FROM demi_heures GROUP BY code, periode
        )
        SELECT *, CASE WHEN consommation_mwh > 0
                       THEN 100 * solaire_mwh / consommation_mwh END AS ratio_solaire
        FROM energies ORDER BY periode, code
    """)


def transform(con: duckdb.DuckDBPyConnection):
    con.execute(f"SET TimeZone = '{TIMEZONE}'")
    # La série d'instants absolus conserve les deux 02:00 d'octobre avec leur décalage.
    con.execute(f"""
        CREATE TABLE demi_heures AS
        WITH calendrier AS (
            SELECT code, instant FROM regions CROSS JOIN range(
                TIMESTAMPTZ '2025-01-01 00:00:00+01',
                TIMESTAMPTZ '2026-01-01 00:00:00+01',
                INTERVAL '30 minutes'
            ) t(instant)
        )
        SELECT c.code, c.instant, c.instant::DATE AS jour,
               strftime(c.instant, '%H:%M') AS heure, strftime(c.instant, '%z') AS decalage,
               r.code IS NOT NULL AS present,
               {" AND ".join(f"r.{m} IS NOT NULL" for m in MEASURES)} AS complet,
               {", ".join(MEASURES)},
               CASE WHEN consommation > 0 THEN 100 * solaire / consommation END AS ratio_solaire
        FROM calendrier c LEFT JOIN releves r USING (code, instant)
        ORDER BY c.instant, c.code
    """)
    for period in ("jour", "mois"):
        aggregate(con, period)
    con.execute("""
        CREATE TABLE qualite AS
        SELECT min(jour) AS debut, max(jour) AS fin, count(DISTINCT code) AS regions,
               count(*) FILTER (WHERE present) AS releves,
               (SELECT count(*) FROM ecarts_horaires) AS ecartes,
               count(*) FILTER (WHERE NOT present) AS absents,
               count(*) FILTER (WHERE present AND NOT complet) AS partiels
        FROM demi_heures
    """)
