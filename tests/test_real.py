"""Vérifications indépendantes à partir du CSV et de la base du premier démarrage."""

import csv
from datetime import date

import duckdb
import pytest

from energymap.config import DB, MEASURES, RAW

CSV = RAW / "eco2mix-2025.csv"
pytestmark = pytest.mark.skipif(
    not (DB.is_file() and CSV.is_file()), reason="Lancer l'ingestion 2025 au préalable."
)


def test_annual_coverage():
    with duckdb.connect(str(DB), read_only=True) as con:
        regions, rows, excluded, missing, partial = con.execute(
            "SELECT regions, releves, ecartes, absents, partiels FROM qualite"
        ).fetchone()
        assert regions == 12
        assert rows + excluded == 210_240
        assert rows + missing == 210_240
        assert partial == 0
        assert con.execute("SELECT count(DISTINCT (code, instant)) FROM releves").fetchone() == (
            rows,
        )
        assert con.execute("SELECT count(*) FROM bilan_jour").fetchone() == (365 * 12,)
        assert con.execute("SELECT count(*) FROM bilan_mois").fetchone() == (12 * 12,)


def test_clock_changes_in_export():
    with duckdb.connect(str(DB), read_only=True) as con:
        assert con.execute("""
            SELECT periode, min(attendus), min(recus), count(*)
            FROM bilan_jour WHERE periode IN ('2025-03-30', '2025-10-26')
            GROUP BY periode ORDER BY periode
        """).fetchall() == [
            (date(2025, 3, 30), 46, 46, 12),
            (date(2025, 10, 26), 50, 48, 12),
        ]
        assert con.execute("""
            SELECT heure, decalage, count(*) FROM demi_heures WHERE NOT present
            GROUP BY heure, decalage ORDER BY heure
        """).fetchall() == [("02:00", "+02", 12), ("02:30", "+02", 12)]


def test_totals_against_csv():
    with CSV.open(encoding="utf-8-sig", newline="") as file:
        june = [
            row
            for row in csv.DictReader(file, delimiter=";")
            if row["code_insee_region"] == "11" and row["date"].startswith("2025-06-")
        ]
    with duckdb.connect(str(DB), read_only=True) as con:
        for period, day in [("jour", "2025-06-18"), ("mois", "2025-06-01")]:
            rows = [r for r in june if period == "mois" or r["date"] == day]
            assert len(rows) == (48 if period == "jour" else 1440)
            energy = {m: 0.5 * sum(float(r[m]) for r in rows) for m in MEASURES}
            fields = ", ".join(f"{m}_mwh" for m in MEASURES)
            *actual, ratio = con.execute(
                f"SELECT {fields}, ratio_solaire FROM bilan_{period} WHERE code='11' AND periode=?",
                [day],
            ).fetchone()
            assert actual == pytest.approx(list(energy.values()))
            assert ratio == pytest.approx(100 * energy["solaire"] / energy["consommation"])
