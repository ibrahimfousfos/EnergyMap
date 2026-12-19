"""Météo horaire des chefs-lieux. Le cache reste indépendant de la base RTE."""

import json
import logging
import math
import time
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
import requests
from filelock import FileLock

from energymap.config import DATA, TIMEZONE, next_month

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
FORECAST = "https://api.open-meteo.com/v1/forecast"
REFRESH = 30 * 60

# Code INSEE de la région -> chef-lieu, latitude, longitude (WGS84).
CITIES = {
    "11": ("Paris", 48.8566, 2.3522),
    "24": ("Orléans", 47.9029, 1.9093),
    "27": ("Dijon", 47.3220, 5.0415),
    "28": ("Rouen", 49.4432, 1.0993),
    "32": ("Lille", 50.6292, 3.0573),
    "44": ("Strasbourg", 48.5734, 7.7521),
    "52": ("Nantes", 47.2184, -1.5536),
    "53": ("Rennes", 48.1173, -1.6778),
    "75": ("Bordeaux", 44.8378, -0.5792),
    "76": ("Toulouse", 43.6047, 1.4442),
    "84": ("Lyon", 45.7640, 4.8357),
    "93": ("Marseille", 43.2965, 5.3698),
}


@dataclass(frozen=True)
class Metric:
    name: str
    unit: str
    power: str


METRICS = {
    "temperature_2m": Metric("Température", "°C", "consommation"),
    "wind_speed_10m": Metric("Vent", "km/h", "eolien"),
    "shortwave_radiation": Metric("Rayonnement solaire", "W/m²", "solaire"),
    "precipitation": Metric("Précipitations", "mm", "consommation"),
}


@dataclass
class WeatherPeriod:
    hourly: pd.DataFrame
    archive: bool
    fetched: float
    stale: bool = False

    def elapsed(self, now: datetime) -> "WeatherPeriod":
        """Les cumuls de pluie et de rayonnement ne sont acquis qu'en fin d'heure."""
        past = self.hourly.instant + timedelta(hours=1) <= now
        return replace(self, hourly=self.hourly.loc[past])


def download(day: date, archive: bool, end: date) -> list:
    # La veille UTC couvre le début de la première journée à Paris.
    params = {
        "latitude": ",".join(str(city[1]) for city in CITIES.values()),
        "longitude": ",".join(str(city[2]) for city in CITIES.values()),
        "start_date": (day - timedelta(days=1)).isoformat(),
        "end_date": end.isoformat(),
        "hourly": ",".join(METRICS),
        "timezone": "GMT",
        "timeformat": "unixtime",
    }
    if archive:
        params["models"] = "era5"
    response = requests.get(ARCHIVE if archive else FORECAST, params=params, timeout=(3, 6))
    response.raise_for_status()
    return response.json()


def parse(day: date, payload: list, end: date | None = None) -> pd.DataFrame:
    """Construire les heures locales sans confondre les deux 02 h d'automne."""
    hours = pd.date_range(
        day, (end or day) + timedelta(days=1), inclusive="left", freq="h", tz=TIMEZONE
    )
    labels = hours.strftime("%H:%M")
    repeated = hours.tz_localize(None).duplicated(keep=False)
    labels = labels.where(~repeated, hours.strftime("%H:%M UTC%z").str[:-2])
    if not isinstance(payload, list) or len(payload) != len(CITIES):
        raise ValueError("Nombre de villes inattendu.")
    tables = []
    for (code, (_, lat, lon)), item in zip(CITIES.items(), payload, strict=True):
        # L'API renvoie le centre de la maille du modèle, proche de la ville demandée.
        if abs(item["latitude"] - lat) > 0.4 or abs(item["longitude"] - lon) > 0.4:
            raise ValueError(f"Localisation incohérente pour {code}.")
        raw = item["hourly"]
        if not isinstance(raw["time"], list):
            raise ValueError("Horodatages météo absents.")
        utc = pd.to_datetime(raw["time"], unit="s", utc=True)
        if not utc.is_unique or not utc.is_monotonic_increasing:
            raise ValueError("Horodatages météo invalides.")
        table = pd.DataFrame(
            {"instant": hours, "horaire": labels, "code": code, "jour": hours.date}
        )
        for key, metric in METRICS.items():
            if item["hourly_units"][key] != metric.unit:
                raise ValueError(f"Unité inattendue pour {key}.")
            if not isinstance(raw[key], list) or len(raw[key]) != len(utc):
                raise ValueError(f"Série horaire invalide pour {key}.")
            values = pd.Series(raw[key], index=utc, dtype=float)
            # La pluie cumulée et le rayonnement moyen sont fournis en FIN d'heure.
            ends = key in ("precipitation", "shortwave_radiation")
            if not values.dropna().map(math.isfinite).all():
                raise ValueError(f"Valeur non finie pour {key}.")
            table[key] = values.reindex(hours.shift(1) if ends else hours).to_numpy()
        tables.append(table)
    hourly = pd.concat(tables, ignore_index=True)
    if hourly[list(METRICS)].isna().all().all():
        raise ValueError("Aucune donnée météo pour cette période.")
    return hourly


def _period(day: date, end: date, archive: bool, folder: Path) -> WeatherPeriod | None:
    """Conserver le dernier export valide des 12 villes en cas de panne."""
    path = folder / (f"{day}.json" if day == end else f"{day}_{end}.json")
    saved = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with FileLock(str(path.with_suffix(".lock")), timeout=8):
            if path.exists():
                try:
                    old = json.loads(path.read_text(encoding="utf-8"))
                    fetched = float(old["fetched"])
                    if not math.isfinite(fetched) or not 0 < fetched <= time.time():
                        raise ValueError("Date de téléchargement météo invalide.")
                    saved = WeatherPeriod(parse(day, old["data"], end), old["archive"], fetched)
                    if saved.archive == archive and (
                        archive or time.time() - saved.fetched < REFRESH
                    ):
                        return saved
                except (KeyError, TypeError, ValueError, OverflowError):
                    logging.warning("Cache météo invalide pour le %s.", day)
            payload = download(day, archive, end)
            new = WeatherPeriod(parse(day, payload, end), archive, time.time())
            doc = {"archive": archive, "fetched": new.fetched, "data": payload}
            staging = path.with_suffix(".tmp")
            staging.write_text(json.dumps(doc), encoding="utf-8")
            staging.replace(path)
            return new
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as error:
        logging.warning("Météo indisponible pour le %s (%s).", day, error)
        if saved is not None:
            saved.stale = True
        return saved


def weather_day(day: date, today: date, folder: Path = DATA / "weather") -> WeatherPeriod | None:
    return _period(day, day, (today - day).days >= 7, folder)


def weather_month(
    month: date, today: date, folder: Path = DATA / "weather"
) -> list[WeatherPeriod | None]:
    """Grouper le mois en deux requêtes au maximum, sans chevauchement de modèles."""
    start = month.replace(day=1)
    stop = min(next_month(start), today + timedelta(days=1))
    recent = today - timedelta(days=6)
    batches = []
    if start < min(stop, recent):
        batches.append(_period(start, min(stop, recent) - timedelta(days=1), True, folder))
    if max(start, recent) < stop:
        batches.append(_period(max(start, recent), stop - timedelta(days=1), False, folder))
    return batches


def hourly_power(data: pd.DataFrame, field: str) -> pd.Series:
    """Une puissance horaire exige deux demi-heures RTE valides de la même région."""
    hour = data["instant"].dt.tz_convert("UTC").dt.floor("h")
    return data.groupby(hour)[field].sum(min_count=2) / 2
