"""Météo vérifiée sans connexion au réseau ni dépendance au jour d'exécution."""

from datetime import date, timedelta

import pandas as pd
import pytest

from energymap import weather
from energymap.config import CODES
from energymap.map_view import frames
from energymap.weather import CITIES, METRICS, hourly_power, parse, weather_day

DAY = date(2025, 6, 18)
TEMP = "temperature_2m"


def example(day):
    start = pd.Timestamp(day - timedelta(days=1), tz="UTC")
    timestamps = [int(start.timestamp()) + 3600 * i for i in range(48)]
    return [
        {
            "latitude": lat,
            "longitude": lon,
            "hourly_units": {key: m.unit for key, m in METRICS.items()},
            "hourly": {
                "time": timestamps,
                TEMP: [i - 30 + n for i in range(48)],
                "wind_speed_10m": list(range(48)),
                "shortwave_radiation": list(range(48)),
                "precipitation": list(range(48)),
            },
        }
        for n, (_, lat, lon) in enumerate(CITIES.values())
    ]


@pytest.mark.parametrize(
    "day, count, two",
    [
        (DAY, 24, ["02:00"]),
        (date(2025, 3, 30), 23, []),
        (date(2025, 10, 26), 25, ["02:00 UTC+02", "02:00 UTC+01"]),
    ],
)
def test_local_hours(day, count, two):
    hourly = parse(day, example(day))
    assert set(hourly.code) == set(CODES)
    assert len(hourly) == 12 * count
    assert not hourly.duplicated(["code", "instant"]).any()
    assert hourly.instant.dt.date.eq(day).all()
    paris = hourly[hourly.code == "11"]
    assert paris.horaire[paris.horaire.str.startswith("02:")].tolist() == two


def test_hour_ending_values_and_map_mean():
    raw = example(DAY)
    raw[3]["hourly"][TEMP][23] = None
    hourly = parse(DAY, raw)
    midnight = hourly.iloc[0]
    assert midnight.horaire == "00:00"
    assert midnight.wind_speed_10m == 22
    assert midnight.shortwave_radiation == 23
    assert midnight.precipitation == 23
    assert hourly.iloc[23].shortwave_radiation == 46
    pictures = frames(hourly, TEMP)
    assert pictures[0]["values"]["11"] == -8
    assert pictures[0]["total"] == pytest.approx(-2.5)
    assert pictures[1]["values"]["28"] is None
    assert pictures[1]["total"] is None


def test_only_elapsed_weather_hours_and_both_autumn_offsets():
    day = date(2025, 10, 26)
    batch = weather.WeatherPeriod(parse(day, example(day)), False, 0)
    assert batch.elapsed(pd.Timestamp("2025-10-26T00:59:00+02:00")).hourly.empty
    early = batch.elapsed(pd.Timestamp("2025-10-26T02:35:00+01:00"))
    assert early.hourly.horaire.unique().tolist() == ["00:00", "01:00", "02:00 UTC+02"]
    late = batch.elapsed(pd.Timestamp("2025-10-26T03:00:00+01:00"))
    assert late.hourly.horaire.unique().tolist()[-1] == "02:00 UTC+01"
    assert len(late.hourly) == 4 * len(CODES) and len(batch.hourly) == 25 * len(CODES)


def test_hourly_power_requires_both_half_hours_even_in_autumn():
    data = pd.DataFrame(
        {
            "instant": pd.date_range("2025-10-26", periods=7, freq="30min", tz="UTC").tz_convert(
                "Europe/Paris"
            ),
            "solaire": [100, 200, 300, 500, None, 100, 600],
        }
    )
    power = hourly_power(data, "solaire")
    assert power.iloc[:2].tolist() == [150, 400]
    assert power.iloc[2:].isna().all()


def test_validation():
    raw = example(DAY)
    with pytest.raises(ValueError, match="villes"):
        parse(DAY, raw[:-1])
    with pytest.raises(ValueError, match="Localisation"):
        parse(DAY, raw[::-1])
    raw[0]["hourly_units"][TEMP] = "°F"
    with pytest.raises(ValueError, match="Unité"):
        parse(DAY, raw)


def test_cache_promotion_and_failure(tmp_path, monkeypatch):
    calls = []

    def fake_download(day, archive, end):
        calls.append(archive)
        return example(day)

    monkeypatch.setattr(weather, "download", fake_download)
    clock = [1000]
    monkeypatch.setattr(weather.time, "time", lambda: clock[0])
    assert not weather_day(DAY, DAY, tmp_path).archive
    assert not weather_day(DAY, DAY, tmp_path).stale
    assert calls == [False]
    clock[0] += weather.REFRESH
    assert weather_day(DAY, DAY, tmp_path).fetched == clock[0]
    assert calls == [False, False]

    def unavailable(day, archive, end):
        raise TimeoutError("hors ligne")

    monkeypatch.setattr(weather, "download", unavailable)
    clock[0] += weather.REFRESH
    saved = weather_day(DAY, DAY, tmp_path)
    assert saved.stale and not saved.archive
    assert weather_day(DAY - timedelta(days=1), DAY, tmp_path) is None
    monkeypatch.setattr(weather, "download", fake_download)
    assert weather_day(DAY, DAY + timedelta(days=7), tmp_path).archive
    clock[0] += 86400
    assert weather_day(DAY, DAY + timedelta(days=8), tmp_path).archive
    assert calls == [False, False, True]
