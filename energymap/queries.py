"""Requêtes en lecture seule sur les tables préparées."""

from datetime import date

import duckdb
import pandas as pd

from energymap.config import DB, TIMEZONE


def query(sql: str, *args) -> pd.DataFrame:
    with duckdb.connect(str(DB), read_only=True) as con:
        con.execute(f"SET TimeZone = '{TIMEZONE}'")
        return con.execute(sql, args).df()


def series(day: date, code: str | None = None) -> pd.DataFrame:
    frame = query(
        """SELECT * FROM demi_heures
           WHERE jour = ? AND (? IS NULL OR code = ?) ORDER BY instant, code""",
        day,
        code,
        code,
    )
    # Un seul libellé par instant, même en présence des deux 02:00 d'automne.
    hours = frame[["instant", "heure", "decalage"]].drop_duplicates("instant")
    repeated = hours["heure"].duplicated(keep=False)
    labels = hours["heure"].where(~repeated, hours["heure"] + " UTC" + hours["decalage"])
    frame["horaire"] = frame["instant"].map(dict(zip(hours["instant"], labels, strict=True)))
    return frame


def summary(day: date, monthly: bool = False) -> pd.DataFrame:
    table = "bilan_mois" if monthly else "bilan_jour"
    period = day.replace(day=1) if monthly else day
    return query(f"SELECT * FROM {table} WHERE periode = ? ORDER BY code", period).set_index("code")
