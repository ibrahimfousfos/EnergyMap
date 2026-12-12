"""Calendrier de Paris, priorités de source et bilans des périodes modifiées."""

from datetime import date

from energymap.config import MEASURES, TIMEZONE, next_month


def energy_columns():
    return ", ".join(
        f"CASE WHEN count({m}) = count(*) THEN sum({m}) * 0.5 END AS {m}_mwh" for m in MEASURES
    )


def energy_query(period: str, where: str):
    group = {"jour": "jour", "mois": "date_trunc('month', jour)::DATE"}[period]
    return f"""
        WITH energies AS (
            SELECT code, {group} AS periode, count(*) AS attendus,
                   count(*) FILTER (WHERE present) AS recus,
                   count(*) FILTER (WHERE complet) AS complets, {energy_columns()}
            FROM demi_heures WHERE {where} GROUP BY code, periode
        )
        SELECT *, CASE WHEN consommation_mwh > 0
                       THEN 100 * solaire_mwh / consommation_mwh END AS ratio_solaire
        FROM energies ORDER BY periode, code
    """


def replace_period(con, table, column, select, bounds):
    con.execute(f"CREATE TABLE IF NOT EXISTS {table} AS SELECT * FROM ({select}) LIMIT 0", bounds)
    con.execute(f"DELETE FROM {table} WHERE {column} >= ? AND {column} < ?", bounds)
    con.execute(f"INSERT INTO {table} {select}", bounds)


def transform(con, start: date | None = None, stop: date | None = None):
    con.execute(f"SET TimeZone = '{TIMEZONE}'")
    if start is None or stop is None:
        first, last = con.execute(
            "SELECT min(instant)::DATE, max(instant)::DATE FROM releves"
        ).fetchone()
        start, stop = first.replace(day=1), next_month(last)
    bounds = [start, stop]
    con.execute(
        """
        CREATE OR REPLACE TEMP TABLE calendrier AS
        SELECT instant, instant::DATE AS jour, strftime(instant, '%H:%M') AS heure,
               strftime(instant, '%z') AS decalage
        FROM range(?::DATE::TIMESTAMPTZ, ?::DATE::TIMESTAMPTZ, INTERVAL '30 minutes') t(instant)
    """,
        bounds,
    )
    select = f"""
        WITH observations AS (
            SELECT * FROM releves WHERE instant >= ?::DATE::TIMESTAMPTZ AND instant < ?::DATE::TIMESTAMPTZ
        )
        SELECT g.code, c.instant, c.jour, c.heure, c.decalage, r.source, r.nature,
               r.code IS NOT NULL AS present,
               {" AND ".join(f"r.{m} IS NOT NULL" for m in MEASURES)} AS complet,
               {", ".join(MEASURES)},
               CASE WHEN consommation > 0 THEN 100 * solaire / consommation END AS ratio_solaire
        FROM calendrier c CROSS JOIN regions g LEFT JOIN observations r
        ON r.code = g.code AND r.instant = c.instant ORDER BY c.instant, g.code
    """
    replace_period(con, "demi_heures", "jour", select, bounds)
    for period in ("jour", "mois"):
        replace_period(
            con,
            f"bilan_{period}",
            "periode",
            energy_query(period, "jour >= ? AND jour < ?"),
            bounds,
        )
    con.execute("DROP TABLE calendrier")


def quality(con):
    observed = " OR ".join(f"{m} IS NOT NULL" for m in MEASURES)
    con.execute(f"""
        CREATE OR REPLACE TABLE qualite AS
        WITH borne AS (SELECT max(instant) AS dernier FROM demi_heures WHERE {observed})
        SELECT min(jour) FILTER (WHERE present) AS debut, max(jour) FILTER (WHERE present) AS fin,
               max(jour) AS fin_calendrier, count(DISTINCT code) AS regions,
               count(*) FILTER (WHERE present) AS releves,
               (SELECT count(*) FROM ecarts_horaires) AS ecartes,
               count(*) FILTER (WHERE NOT present AND instant <= dernier) AS absents,
               count(*) FILTER (WHERE present AND NOT complet) AS partiels,
               max(dernier) AS dernier, count(*) FILTER (WHERE source = 'direct') AS provisoires,
               (SELECT max(dernier) FROM imports WHERE fichier LIKE 'direct-%') AS dernier_quart
        FROM demi_heures CROSS JOIN borne
    """)
