"""Requêtes en lecture seule sur les tables préparées."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

import duckdb
import pandas as pd

from energymap.config import CODES, DB, MEASURES, SOURCES, TIMEZONE, next_month
from energymap.transform import energy_query


def query(sql: str, *args) -> pd.DataFrame:
    with duckdb.connect(str(DB), read_only=True) as con:
        con.execute(f"SET TimeZone = '{TIMEZONE}'")
        return con.execute(sql, args).df()


def series(
    day: date, code: str | None = None, through: datetime | None = None, *, monthly: bool = False
) -> pd.DataFrame:
    start = day.replace(day=1) if monthly else day
    stop = next_month(day) if monthly else day + timedelta(days=1)
    frame = query(
        """SELECT * FROM demi_heures
           WHERE jour >= ? AND jour < ? AND (? IS NULL OR code = ?)
           AND (? IS NULL OR instant <= ?) ORDER BY instant, code""",
        start,
        stop,
        code,
        code,
        through,
        through,
    )
    # Un seul libellé par instant, même en présence des deux 02:00 d'automne.
    hours = frame[["instant", "jour", "heure", "decalage"]].drop_duplicates("instant")
    repeated = hours.duplicated(["jour", "heure"], keep=False)
    labels = hours["heure"].where(~repeated, hours["heure"] + " UTC" + hours["decalage"])
    if monthly:
        labels = hours["instant"].dt.strftime("%d/%m · ") + labels
    frame["horaire"] = frame["instant"].map(dict(zip(hours["instant"], labels, strict=True)))
    return frame


def summary(day: date, monthly: bool = False, through: datetime | None = None) -> pd.DataFrame:
    unit = "mois" if monthly else "jour"
    period = day.replace(day=1) if monthly else day
    if through is not None:
        end = next_month(period) if monthly else day + timedelta(days=1)
        return query(
            energy_query(unit, "jour >= ? AND jour < ? AND instant <= ?"), period, end, through
        ).set_index("code")
    return query(f"SELECT * FROM bilan_{unit} WHERE periode = ? ORDER BY code", period).set_index(
        "code"
    )


def indicators(values: pd.DataFrame) -> pd.DataFrame:
    """Calculer la production et le ratio après avoir additionné les mesures de base."""
    demand = values["consommation"]
    return values.assign(
        production=values[list(SOURCES)].sum(axis=1, skipna=False),
        ratio_solaire=100 * values["solaire"] / demand.where(demand > 0),
    )


def national_day(data: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Série en MW et bilan en MWh sur les 12 régions, créneau par créneau."""
    power = (
        data.groupby(["instant", "horaire"], sort=True)[list(MEASURES)]
        .sum(min_count=len(CODES))
        .reset_index()
    )
    energy = power[list(MEASURES)].sum(min_count=len(power)) * 0.5
    return indicators(power), indicators(energy.to_frame().T).iloc[0]


def monthly_energy(years: list[int], code: str | None, today: date) -> pd.DataFrame:
    """Bilans des mois révolus, pour une région ou pour la France continentale."""
    rows = query(
        """SELECT * FROM bilan_mois
           WHERE year(periode) IN (SELECT unnest(?)) AND periode < ?
             AND (? IS NULL OR code = ?)""",
        years,
        today.replace(day=1),
        code,
        code,
    )
    columns = [f"{name}_mwh" for name in MEASURES]
    required = 1 if code else len(CODES)
    energy = rows.groupby("periode")[columns].sum(min_count=required)
    energy.columns = list(MEASURES)
    return indicators(energy)


@dataclass(frozen=True)
class PartialMonth:
    value: float
    observed: int
    expected: int


def partial_months(
    monthly: pd.DataFrame, code: str | None, indicator: str, month: int | None = None
) -> dict[tuple[int, int], PartialMonth]:
    """Cumul observé pour le tracé si un mois terminé manque d'au plus une heure."""
    gaps = monthly.index[monthly[indicator].isna()]
    if month:
        gaps = gaps[gaps.month == month]
    if gaps.empty:
        return {}

    required = 1 if code else len(CODES)
    columns = ", ".join(
        f"CASE WHEN count({m}) = {required} THEN sum({m}) END AS {m}" for m in MEASURES
    )
    slots = query(
        f"""SELECT date_trunc('month', jour)::DATE AS periode, instant, {columns}
            FROM demi_heures WHERE date_trunc('month', jour) IN (SELECT unnest(?))
                AND (? IS NULL OR code = ?)
            GROUP BY periode, instant""",
        gaps.date.tolist(),
        code,
        code,
    )
    # Toutes les composantes d'un ratio ou d'une production doivent couvrir les mêmes instants.
    fields = {"production": list(SOURCES), "ratio_solaire": ["solaire", "consommation"]}
    valid = slots.dropna(subset=fields.get(indicator, [indicator])).groupby("periode")
    expected = slots.groupby("periode").size()
    observed = valid.size()
    energy = valid[list(MEASURES)].sum(min_count=1) * 0.5
    result = {}
    for period, value in indicators(energy)[indicator].dropna().items():
        count, total = int(observed[period]), int(expected[period])
        if 1 <= total - count <= 2:
            result[period.year, period.month] = PartialMonth(value, count, total)
    return result


def compare_years(
    monthly: pd.DataFrame, years: list[int], indicator: str, month: int | None = None
) -> tuple[pd.DataFrame, pd.Series, list[int]]:
    """Aligner les profils mensuels et calculer un cumul sur une même sélection de mois."""
    dates = monthly.index
    profiles = monthly.assign(annee=dates.year, mois=dates.month).pivot(
        index="annee", columns="mois", values=indicator
    )
    profiles = profiles.reindex(index=years, columns=range(1, 13))
    if month is not None:
        return profiles, profiles[month], [month]

    common = profiles.dropna(axis="columns").columns.tolist()
    if not common:
        return profiles, pd.Series(index=years, dtype=float), []
    selected = monthly.loc[dates.month.isin(common), list(MEASURES)]
    sums = selected.groupby(selected.index.year).sum(min_count=len(common))
    return profiles, indicators(sums)[indicator].reindex(years), common
