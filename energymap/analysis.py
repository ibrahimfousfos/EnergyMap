"""Analyses sur les créneaux réellement observés, en heure de Paris."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd

from energymap.config import CODES, SOURCES, next_month
from energymap.queries import query


def hourly_series(month: date, code: str | None, latest: datetime) -> pd.DataFrame:
    """Un point par heure révolue. Une seule demi-heure absente invalide sa série."""
    required = 2 if code else 2 * len(CODES)
    cols = ", ".join(
        f"CASE WHEN count({field}) = {required} THEN sum({field}) / 2 END AS {field}"
        for field in ("consommation", "eolien", "solaire")
    )
    # Les tranches UTC de 3 600 secondes distinguent les deux heures d'automne.
    return query(
        f"""SELECT time_bucket(INTERVAL '1 hour', instant) AS debut, {cols}
            FROM demi_heures
            WHERE jour >= ? AND jour < ? AND instant <= ? AND (? IS NULL OR code = ?)
            GROUP BY debut HAVING count(*) = {required} ORDER BY debut""",
        month.replace(day=1),
        next_month(month),
        latest,
        code,
        code,
    )


def heatmap_grid(hours: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Isoler l'heure répétée pour pouvoir la dessiner en deux cases sur la même ligne."""
    rows = hours.assign(jour=hours.debut.dt.day, heure=hours.debut.dt.hour)
    duplicate = rows.duplicated(["jour", "heure"], keep=False)
    grid = rows[~duplicate].pivot(index="jour", columns="heure", values="consommation")
    return grid.reindex(index=sorted(rows.jour.unique()), columns=range(24)), rows[duplicate]


@dataclass
class Correlation:
    points: pd.DataFrame
    r: float | None = None
    slope: float | None = None
    intercept: float | None = None


def correlate(pairs: pd.DataFrame, field: str, power: str) -> Correlation:
    """Corrélation de Pearson et droite des moindres carrés sur les mêmes paires horaires."""
    valid = pairs[["debut", field, power]].dropna()
    x, y = valid[field], valid[power]
    if len(valid) < 3 or x.nunique() < 2 or y.nunique() < 2:
        return Correlation(valid)
    dx, dy = x - x.mean(), y - y.mean()
    slope = (dx * dy).sum() / (dx * dx).sum()
    return Correlation(valid, float(x.corr(y)), slope, y.mean() - slope * x.mean())


def autonomy(day: date, monthly: bool, latest: datetime) -> pd.DataFrame:
    """Limiter le classement aux instants comparables dans les douze régions."""
    start = day.replace(day=1) if monthly else day
    stop = next_month(start) if monthly else day + timedelta(days=1)
    production = " + ".join(SOURCES)
    return query(
        f"""WITH mesures AS (
                SELECT code, instant, consommation, {production} AS production
                FROM demi_heures WHERE jour >= ? AND jour < ? AND instant <= ?
            ), grille AS (
                SELECT *, count(consommation + production) OVER (PARTITION BY instant)
                    = {len(CODES)} AS commun FROM mesures
            ), bilan AS (
                SELECT code, count(*) AS attendus, count(*) FILTER (WHERE commun) AS communs,
                    sum(production) FILTER (WHERE commun) * 0.5 AS production_mwh,
                    sum(consommation) FILTER (WHERE commun) * 0.5 AS consommation_mwh,
                    count(*) FILTER (WHERE commun AND production >= consommation) AS couverts
                FROM grille GROUP BY code
            )
            SELECT *, production_mwh - consommation_mwh AS solde_mwh,
                   CASE WHEN consommation_mwh > 0
                       THEN 100 * production_mwh / consommation_mwh END AS taux,
                   100.0 * couverts / nullif(communs, 0) AS part_temps
            FROM bilan ORDER BY taux DESC NULLS LAST, code""",
        start,
        stop,
        latest,
    )
