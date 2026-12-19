"""Analyses sur les créneaux réellement observés, en heure de Paris."""

from dataclasses import dataclass
from datetime import date, datetime

import pandas as pd

from energymap.balance import observations, regional_totals
from energymap.config import CODES, SOURCES, next_month
from energymap.queries import query, series


def hourly_series(month: date, code: str | None, latest: datetime) -> pd.DataFrame:
    """Un point par heure révolue. Une seule demi-heure absente invalide sa série."""
    required = 2 if code else 2 * len(CODES)
    cols = ", ".join(
        f"CASE WHEN count({field}) = {required} THEN sum({field}) / 2 END AS {field}"
        for field in ("consommation", "eolien", "solaire")
    )
    net = " + ".join(SOURCES) + " - consommation"
    # Les tranches UTC de 3 600 secondes distinguent les deux heures d'automne.
    return query(
        f"""SELECT time_bucket(INTERVAL '1 hour', instant) AS debut, {cols},
                CASE WHEN count({net}) = {required} THEN sum({net}) / 2 END AS solde
            FROM demi_heures
            WHERE jour >= ? AND jour < ? AND instant <= ? AND (? IS NULL OR code = ?)
            GROUP BY debut HAVING count(*) = {required} ORDER BY debut""",
        month.replace(day=1),
        next_month(month),
        latest,
        code,
        code,
    )


def heatmap_grid(
    hours: pd.DataFrame, field: str = "consommation"
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Isoler l'heure répétée pour pouvoir la dessiner en deux cases sur la même ligne."""
    rows = hours.assign(jour=hours.debut.dt.day, heure=hours.debut.dt.hour)
    duplicate = rows.duplicated(["jour", "heure"], keep=False)
    grid = rows[~duplicate].pivot(index="jour", columns="heure", values=field)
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
    data = series(day, through=latest, monthly=monthly)
    return regional_totals(observations(data, national=True))
