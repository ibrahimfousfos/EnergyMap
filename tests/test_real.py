"""Vérifications indépendantes à partir du CSV et de la base du premier démarrage."""

import csv
from datetime import date, datetime, timedelta

import duckdb
import pytest

from energymap.config import DB, MEASURES, RAW
from energymap.queries import compare_years, monthly_energy, national_day, partial_months, series

CSV = RAW / "eco2mix-2025.csv"
pytestmark = pytest.mark.skipif(
    not (DB.is_file() and CSV.is_file()), reason="Lancer l'ingestion au préalable."
)


def test_annual_coverage():
    with duckdb.connect(str(DB), read_only=True) as con:
        assert con.execute("""
            SELECT count(DISTINCT code), sum(recus), sum(attendus-recus),
                   sum(recus-complets), count(*) FROM bilan_jour WHERE year(periode)=2025
        """).fetchone() == (12, 210_216, 24, 0, 365 * 12)
        assert con.execute("""
            SELECT count(*) FROM ecarts_horaires WHERE fichier='eco2mix-2025.csv'
        """).fetchone() == (24,)
        assert con.execute(
            "SELECT count(*) FROM bilan_mois WHERE year(periode)=2025"
        ).fetchone() == (144,)


def test_history_and_unique_hours():
    with duckdb.connect(str(DB), read_only=True) as con:
        start, end, rows, live = con.execute(
            "SELECT debut, fin, releves, provisoires FROM qualite"
        ).fetchone()
        assert start <= date(2013, 1, 1) and end > date(2025, 12, 31)
        assert 0 < live < rows
        assert con.execute("""
            SELECT count(*), count(DISTINCT (code, instant)), count(DISTINCT code) FROM releves
        """).fetchone() == (rows, rows, 12)
        assert con.execute(
            "SELECT lignes FROM imports WHERE fichier='eco2mix-2025.csv'"
        ).fetchone() == (210_240,)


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
            SELECT heure, decalage, count(*) FROM demi_heures WHERE NOT present AND year(jour)=2025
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


def test_live_half_hour_against_two_rte_quarters():
    with duckdb.connect(str(DB), read_only=True) as con:
        filename, instant, consumption, solar = con.execute("""
            SELECT fichier, instant, consommation, solaire FROM mesures_sources
            WHERE source='direct' AND code='11' AND consommation > 0 AND solaire IS NOT NULL
            ORDER BY instant DESC LIMIT 1
        """).fetchone()
    with (RAW / filename).open(encoding="utf-8-sig", newline="") as file:
        quarters = [
            row
            for row in csv.DictReader(file, delimiter=";")
            if row["code_insee_region"] == "11"
            and datetime.fromisoformat(row["date_heure"])
            in (instant, instant + timedelta(minutes=15))
        ]
    assert len(quarters) == 2
    expected_consumption, expected_solar = [
        0.25 * sum(float(row[field]) for row in quarters) for field in ("consommation", "solaire")
    ]
    assert consumption * 0.5 == pytest.approx(expected_consumption)
    assert solar * 0.5 == pytest.approx(expected_solar)


def test_national_day_against_regional_csv():
    with CSV.open(encoding="utf-8-sig", newline="") as file:
        rows = [r for r in csv.DictReader(file, delimiter=";") if r["date"] == "2025-06-18"]
    assert len(rows) == 12 * 48
    expected = {key: sum(float(r[key]) for r in rows) * 0.5 for key in MEASURES}
    power, energy = national_day(series(date(2025, 6, 18)))
    assert len(power) == 48
    assert energy[list(MEASURES)].tolist() == pytest.approx(list(expected.values()))
    assert energy.production == pytest.approx(sum(expected.values()) - expected["consommation"])
    assert energy.ratio_solaire == pytest.approx(
        100 * expected["solaire"] / expected["consommation"]
    )
    assert power.loc[power.consommation.idxmax(), "horaire"] == "13:00"


def test_national_dst_missing_hours():
    power, energy = national_day(series(date(2025, 10, 26)))
    assert len(power) == 50
    assert power.loc[power.consommation.isna(), "horaire"].tolist() == [
        "02:00 UTC+02",
        "02:30 UTC+02",
    ]
    assert energy.isna().all()


@pytest.mark.parametrize("code", ["11", None])
def test_same_month_across_years(code):
    years = [2024, 2025]
    monthly = monthly_energy(years, code, date(2025, 7, 10))
    profiles, values, common = compare_years(monthly, years, "consommation")
    assert common == list(range(1, 7))
    assert values[2025] == pytest.approx(profiles.loc[2025, common].sum())
    assert profiles.loc[2025, 7:].isna().all()
    _, june, _ = compare_years(monthly, years, "consommation", 6)
    assert june[2025] == (4_596_869 if code else 31_636_151)
    assert june[2024] == (4_360_964.5 if code else 30_619_502)


@pytest.mark.parametrize("code", ["11", None])
def test_october_observations_are_separate_from_complete_totals(code):
    years = [2024, 2025]
    monthly = monthly_energy(years, code, date(2026, 1, 1))
    partials = partial_months(monthly, code, "consommation")
    assert set(partials) == {(2024, 10), (2025, 10)}
    october = partials[2025, 10]
    assert (october.observed, october.expected) == (1488, 1490)
    assert october.value == (5_259_370 if code else 34_977_503.5)
    profiles, values, common = compare_years(monthly, years, "consommation")
    assert 10 not in common and len(common) == 11
    assert values[2025] == pytest.approx(profiles.loc[2025, common].sum())
    assert not partial_months(monthly, code, "consommation", 6)
