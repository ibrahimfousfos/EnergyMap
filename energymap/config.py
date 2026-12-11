import os
from pathlib import Path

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
REQUIRED = {"code_insee_region", "libelle_region", "date", "heure", "date_heure", *MEASURES}
