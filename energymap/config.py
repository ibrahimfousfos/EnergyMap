import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(os.environ.get("ENERGYMAP_DATA_DIR", "data"))
RAW = DATA / "raw"
DB = DATA / "energymap.duckdb"
TIMEZONE = "Europe/Paris"
CODES = ("11", "24", "27", "28", "32", "44", "52", "53", "75", "76", "84", "93")
SOURCES = {
    "nucleaire": "Nucléaire",
    "hydraulique": "Hydraulique",
    "eolien": "Éolien",
    "solaire": "Solaire",
    "thermique": "Thermique",
    "bioenergies": "Bioénergies",
}
MEASURES = ("consommation", *SOURCES)
REQUIRED = {
    "code_insee_region",
    "libelle_region",
    "nature",
    "date",
    "heure",
    "date_heure",
    *MEASURES,
}


def paris_today() -> date:
    return datetime.now(ZoneInfo(TIMEZONE)).date()


def next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)
