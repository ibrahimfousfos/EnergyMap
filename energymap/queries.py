"""Requêtes en lecture seule sur les tables préparées."""

from datetime import date, datetime, timedelta

import duckdb
import pandas as pd

from energymap.config import DB, TIMEZONE, next_month
from energymap.transform import energy_query


def query(sql: str, *args) -> pd.DataFrame:
    with duckdb.connect(str(DB), read_only=True) as con:
        con.execute(f"SET TimeZone = '{TIMEZONE}'")
        return con.execute(sql, args).df()


def series(day: date, code: str | None = None, through: datetime | None = None) -> pd.DataFrame:
    frame = query(
        """SELECT * FROM demi_heures
           WHERE jour = ? AND (? IS NULL OR code = ?)
           AND (? IS NULL OR instant <= ?) ORDER BY instant, code""",
        day,
        code,
        code,
        through,
        through,
    )
    # Un seul libellé par instant, même en présence des deux 02:00 d'automne.
    hours = frame[["instant", "heure", "decalage"]].drop_duplicates("instant")
    repeated = hours["heure"].duplicated(keep=False)
    labels = hours["heure"].where(~repeated, hours["heure"] + " UTC" + hours["decalage"])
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
