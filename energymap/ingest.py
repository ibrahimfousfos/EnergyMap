"""Reconstruit la base sans écraser la dernière version en cas d'échec."""

from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from energymap.config import DB, RAW
from energymap.load import load
from energymap.transform import transform


def build(raw: Path = RAW, db: Path = DB):
    with TemporaryDirectory(dir=db.parent) as tmp:
        staging = Path(tmp) / db.name
        with duckdb.connect(str(staging)) as con:
            load(con, raw)
            transform(con)
            start, end, regions, rows, excluded, missing, partial = con.execute(
                "SELECT * FROM qualite"
            ).fetchone()
        staging.replace(db)
    print(f"{start} → {end} • {regions} régions • {rows + excluded} lignes source")
    print(f"{rows} relevés uniques • {excluded} isolés • {missing} absents • {partial} partiels")


if __name__ == "__main__":
    build()
