"""Valide le contrat d'export sur une seule journée avant l'extraction annuelle."""

import csv
import sys
from collections import Counter
from pathlib import Path

from energymap.config import CODES, REQUIRED


def check_schema(columns):
    missing = REQUIRED.difference(columns)
    if missing:
        raise ValueError(f"Colonnes éCO₂mix absentes : {', '.join(sorted(missing))}")


def probe(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as sample:
        reader = csv.DictReader(sample, delimiter=";")
        check_schema(reader.fieldnames or [])
        rows = list(reader)
    counts = Counter(row["code_insee_region"] for row in rows)
    if counts != Counter(dict.fromkeys(CODES, 48)) or any(
        row["date"] != "2025-01-01" for row in rows
    ):
        raise ValueError("Filtre du 01/01/2025 invalide. Attendu : 12 régions × 48 relevés.")
    print(f"Schéma et filtre du 01/01/2025 vérifiés • {len(rows)} relevés.")


if __name__ == "__main__":
    probe(Path(sys.argv[1]))
