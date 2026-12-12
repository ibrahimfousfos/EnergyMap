"""Tests hors réseau avec de petits exports dont on connaît les résultats."""

import csv
from datetime import datetime, timedelta

import duckdb
import pytest

from energymap.config import MEASURES, REQUIRED
from energymap.load import load_measures
from energymap.probe import check_schema
from energymap.transform import energy_query, quality, transform


@pytest.fixture
def con():
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE regions AS SELECT '11' AS code")
        yield connection


def sample(timestamp, **changes):
    instant = datetime.fromisoformat(timestamp)
    row = {
        "code_insee_region": "11",
        "libelle_region": "Île-de-France",
        "nature": "Données définitives",
        "date": instant.date().isoformat(),
        "heure": instant.strftime("%H:%M"),
        "date_heure": instant.isoformat(),
        **dict.fromkeys(MEASURES, "0"),
    }
    return row | changes


def csv_file(tmp_path, rows, name="export.csv"):
    path = tmp_path / name
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=sorted(REQUIRED), delimiter=";")
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_schema():
    with pytest.raises(ValueError, match="solaire"):
        check_schema(REQUIRED - {"solaire"})


def test_duplicate(con, tmp_path):
    row = sample("2025-01-01T00:00+01:00")
    with pytest.raises(ValueError, match="Doublon"):
        load_measures(con, csv_file(tmp_path, [row, row]))


@pytest.mark.parametrize("invalid", ["inconnu", "NaN", "inf"])
def test_invalid_power(con, tmp_path, invalid):
    row = sample("2025-01-01T00:00+01:00", eolien=invalid)
    with pytest.raises(duckdb.Error, match="invalide pour eolien"):
        load_measures(con, csv_file(tmp_path, [row]))


def test_no_implicit_timezone(con, tmp_path):
    with pytest.raises(ValueError, match="décalage UTC"):
        load_measures(con, csv_file(tmp_path, [sample("2025-01-01T00:00")]))


def test_weighted_ratio_missing_numeric_and_zero(con, tmp_path):
    start = datetime.fromisoformat("2025-01-01T00:00+01:00")
    rows = [
        sample((start + timedelta(minutes=30 * i)).isoformat(), consommation="0")
        for i in range(3 * 48)
    ]
    rows[0].update(consommation="100", solaire="10", eolien="20")
    rows[1].update(consommation="300", solaire="90", eolien="15")
    rows[48].update(consommation="100", solaire="")
    load_measures(con, csv_file(tmp_path, rows))
    transform(con)
    quality(con)
    indicators = con.execute("""
        SELECT consommation_mwh, solaire_mwh, eolien_mwh, ratio_solaire, complets
        FROM bilan_jour ORDER BY periode LIMIT 4
    """).fetchall()
    # 100 × (10+90)/(100+300) = 25 %, la moyenne des ratios donnerait 20 %.
    assert indicators == [
        (200, 50, 17.5, 25, 48),
        (50, None, 0, None, 47),
        (0, 0, 0, None, 48),
        (None, None, None, None, 0),
    ]
    assert con.execute("SELECT partiels FROM qualite").fetchone() == (1,)
    assert con.execute("SELECT ratio_solaire FROM bilan_mois LIMIT 1").fetchone() == (None,)


def test_dst_distinguishes_instants_and_quarantines_invalid_labels(con, tmp_path):
    rows = [
        sample("2025-03-30T03:30+02:00", heure="02:30", consommation="110"),
        sample("2025-03-30T03:30+02:00", consommation="100"),
        sample("2025-10-26T02:00+02:00", consommation="99"),
        sample("2025-10-26T02:00+01:00", consommation="101"),
    ]
    load_measures(con, csv_file(tmp_path, rows))
    transform(con)
    assert con.execute("SELECT consommation FROM ecarts_horaires").fetchone() == (110,)
    assert con.execute("SELECT consommation FROM releves ORDER BY instant").fetchall() == [
        (100,),
        (99,),
        (101,),
    ]
    assert con.execute("""
        SELECT attendus, recus FROM bilan_jour
        WHERE periode IN ('2025-03-30', '2025-10-26') ORDER BY periode
    """).fetchall() == [(46, 1), (50, 2)]
    assert con.execute("""
        SELECT heure, decalage FROM demi_heures WHERE jour='2025-10-26' AND present ORDER BY instant
    """).fetchall() == [("02:00", "+02"), ("02:00", "+01")]


def test_unexpected_clock_conflict_fails(con, tmp_path):
    invalid = sample("2025-06-24T03:00+02:00", heure="02:00")
    with pytest.raises(ValueError, match="Incohérence"):
        load_measures(con, csv_file(tmp_path, [invalid]))


def test_archival_missing_markers(con, tmp_path):
    row = sample("2013-01-01T00:00+01:00", eolien="ND", bioenergies="-")
    load_measures(con, csv_file(tmp_path, [row]))
    assert con.execute("SELECT eolien, bioenergies, solaire FROM releves").fetchone() == (
        None,
        None,
        0,
    )


def test_quarters_and_archive_priority(con, tmp_path):
    rows = [
        sample(f"2025-10-26T02:{minute}{offset}", consommation=str(power), solaire=solar)
        for offset, minute, power, solar in [
            ("+02:00", "00", 100, "0"),
            ("+02:00", "15", 150, "10"),
            ("+01:00", "00", 200, ""),
            ("+01:00", "15", 202, "10"),
            ("+01:00", "30", 120, "15"),
        ]
    ]
    blanks = dict.fromkeys(MEASURES, "")
    rows += [sample(f"2025-10-26T03:{minute}+01:00", **blanks) for minute in ("00", "15")]
    live = csv_file(tmp_path, rows, "direct-2025-10.csv")
    load_measures(con, live, "direct")
    load_measures(con, live, "direct")
    assert con.execute("""
        SELECT consommation, solaire FROM releves ORDER BY instant
    """).fetchall() == [(125, 5), (201, None)]
    load_measures(con, csv_file(tmp_path, [sample("2025-10-26T02:00+02:00", consommation="124")]))
    assert con.execute("""
        SELECT source, consommation FROM releves ORDER BY instant
    """).fetchall() == [("archive", 124), ("direct", 201)]


def test_current_period_counts_only_elapsed_half_hours(con, tmp_path):
    rows = [
        sample(f"2025-01-01T00:{minute}+01:00", consommation=demand, solaire=solar)
        for minute, demand, solar in [
            ("00", "80", "10"),
            ("15", "120", "30"),
            ("30", "200", "0"),
            ("45", "200", "0"),
        ]
    ]
    load_measures(con, csv_file(tmp_path, rows), "direct")
    transform(con)
    for period in ("jour", "mois"):
        statement = energy_query(period, "instant <= ?")
        result = con.execute(
            f"SELECT attendus, recus, consommation_mwh, solaire_mwh, ratio_solaire FROM ({statement})",
            [datetime.fromisoformat("2025-01-01T00:30+01:00")],
        ).fetchone()
        assert result[:4] == (2, 2, 150, 10)
        assert result[4] == pytest.approx(100 * 10 / 150)
