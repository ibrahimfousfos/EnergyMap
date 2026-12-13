"""Vérifications numériques des analyses avec et sans base RTE."""

import csv
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from energymap import weather
from energymap.analysis import autonomy, correlate, heatmap_grid, hourly_series
from energymap.config import DB, RAW, SOURCES, TIMEZONE
from energymap.map_view import frames

CSV = RAW / "eco2mix-2025.csv"
real = pytest.mark.skipif(not (DB.is_file() and CSV.is_file()), reason="Ingestion requise.")
END = datetime(2026, 1, 1, tzinfo=ZoneInfo(TIMEZONE))


def test_pearson_complete_pairs_only():
    pairs = pd.DataFrame(
        {
            "debut": [0, 1, 2, 3, 4],
            "wind": [1, 2, None, 3, 70],
            "power": [7, 5, 400, 3, None],
        }
    )
    result = correlate(pairs, "wind", "power")
    assert result.points.debut.tolist() == [0, 1, 3]
    assert result.r == pytest.approx(-1)
    assert result.slope == pytest.approx(-2)
    assert result.intercept == pytest.approx(9)
    assert correlate(pairs.iloc[:2], "wind", "power").r is None
    assert correlate(pairs.assign(wind=0), "wind", "power").r is None
    assert correlate(pairs.assign(power=0), "wind", "power").r is None


def test_coverage_map_uses_total_demand():
    data = pd.DataFrame(
        {
            "instant": [1, 1],
            "horaire": ["00:00", "00:00"],
            "code": ["11", "27"],
            "consommation": [50, 150],
            **{name: [0.0, 0.0] for name in SOURCES},
        }
    )
    data["solaire"] = [100.0, 75.0]
    row = frames(data, "couverture")[0]
    assert row["values"] == {"11": 200, "27": 50}
    assert row["total"] == pytest.approx(87.5)
    data.loc[0, "consommation"] = 0
    assert frames(data, "couverture")[0]["values"]["11"] is None
    data.loc[1, "eolien"] = None
    assert frames(data, "couverture")[0]["total"] is None


def test_monthly_weather_batches_and_cache(tmp_path, monkeypatch):
    calls = []

    def fake_download(day, archive, end):
        calls.append((day, end, archive))
        timestamps = pd.date_range(
            day - timedelta(days=1), end + timedelta(days=1), freq="h", tz="UTC", inclusive="left"
        )
        times = [int(ts.timestamp()) for ts in timestamps]
        return [
            {
                "latitude": lat,
                "longitude": lon,
                "hourly_units": {k: m.unit for k, m in weather.METRICS.items()},
                "hourly": {"time": times, **{k: [1] * len(times) for k in weather.METRICS}},
            }
            for name, lat, lon in weather.CITIES.values()
        ]

    monkeypatch.setattr(weather, "download", fake_download)
    today = date(2025, 11, 3)
    month = date(2025, 10, 1)
    parts = weather.weather_month(month, today, tmp_path)
    assert calls == [
        (month, date(2025, 10, 27), True),
        (date(2025, 10, 28), date(2025, 10, 31), False),
    ]
    hourly = pd.concat([part.hourly for part in parts])
    assert len(hourly) == 745 * 12
    assert not hourly.duplicated(["instant", "code"]).any()
    assert not hourly[list(weather.METRICS)].isna().any().any()
    assert hourly.horaire.str.contains("UTC").sum() == 24
    weather.weather_month(month, today, tmp_path)
    assert len(calls) == 2


@real
@pytest.mark.parametrize("month, expected, valid", [(3, 743, 743), (6, 720, 720), (10, 745, 744)])
def test_heatmap_dst_and_national_totals(month, expected, valid):
    hourly = hourly_series(date(2025, month, 1), None, END)
    assert len(hourly) == expected
    assert hourly.consommation.count() == valid
    grid, repeated = heatmap_grid(hourly)
    assert grid.count().sum() + repeated.consommation.count() == valid
    if month == 3:
        assert pd.isna(grid.loc[30, 2])
    if month == 6:
        assert grid.shape == (30, 24)
        assert grid.sum().sum() == pytest.approx(31_636_151)
    if month == 10:
        assert repeated.debut.dt.strftime("%H %z").tolist() == ["02 +0200", "02 +0100"]
        assert repeated.consommation.isna().tolist() == [True, False]


@real
def test_hourly_cutoff_ignores_unfinished_hour():
    month = date(2025, 6, 1)
    through = datetime(2025, 6, 1, 1, 0, tzinfo=ZoneInfo(TIMEZONE))
    assert len(hourly_series(month, "11", through)) == 1
    assert len(hourly_series(month, "11", through.replace(minute=30))) == 2
    assert autonomy(month, True, through).communs.eq(3).all()


@real
def test_daily_autonomy_from_raw_export():
    day = date(2025, 6, 18)
    with CSV.open(encoding="utf-8-sig", newline="") as file:
        rows = [
            r
            for r in csv.DictReader(file, delimiter=";")
            if r["date"] == day.isoformat() and r["code_insee_region"] == "32"
        ]
    assert len(rows) == 48
    demand = [float(r["consommation"]) for r in rows]
    production = [sum(float(r[name]) for name in SOURCES) for r in rows]
    covered = sum(p >= d for p, d in zip(production, demand, strict=True))
    stats = autonomy(day, False, END).set_index("code").loc["32"]
    assert stats.production_mwh == sum(production) * 0.5
    assert stats.solde_mwh == (sum(production) - sum(demand)) * 0.5
    assert stats.taux == pytest.approx(100 * sum(production) / sum(demand))
    assert stats.part_temps == pytest.approx(100 * covered / 48)
    assert stats.taux > 100 and covered == 26
    october = autonomy(date(2025, 10, 26), True, END)
    assert october.attendus.eq(1490).all() and october.communs.eq(1488).all()
