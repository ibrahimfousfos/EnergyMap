"""Plan de téléchargement à partir des périodes réellement présentes dans ODRÉ."""

import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from energymap.config import CODES
from energymap.probe import check_schema


def plan(directory: Path, source: str):
    meta = json.loads((directory / f"{source}.json").read_text(encoding="utf-8-sig"))
    info = meta["metas"]["default"]
    groups = json.loads((directory / f"{source}-periodes.json").read_text(encoding="utf-8-sig"))
    periods = defaultdict(list)
    if len(groups["results"]) != groups["total_count"]:
        raise ValueError(f"Catalogue {source} incomplet.")
    for row in groups["results"]:
        periods[row["periode"]].append(row)
    if not periods and source == "archive":
        raise ValueError("Le catalogue historique ne contient aucune période.")
    for period, rows in sorted(periods.items()):
        start = date.fromisoformat(period + ("-01-01" if source == "archive" else "-01"))
        stop = (
            date(start.year + 1, 1, 1)
            if source == "archive" or start.month == 12
            else date(start.year, start.month + 1, 1)
        )
        name = ("eco2mix-" if source == "archive" else "direct-") + period
        identity = sorted((r["nature"], r["n"], r["debut"], r["fin"]) for r in rows)
        # Les années définitives sont réutilisables. Le dernier mois provisoire
        # suit l'horodatage de traitement du producteur, même à nombre de lignes égal.
        mutable = (source == "direct" and period == max(periods)) or (
            source == "archive" and any("définitiv" not in r["nature"].lower() for r in rows)
        )
        revision = info["data_processed"] if mutable else ""
        version = hashlib.sha256(repr((identity, revision)).encode()).hexdigest()
        print(name, start, stop, sum(r["n"] for r in rows), version, sep="\t")


def region_counts(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.reader(file, delimiter=";")
        header = next(reader, [])
        check_schema(header)
        key = header.index("code_insee_region")
        return Counter(row[key] for row in reader)


def row_count(path: Path, previous: Path | None = None):
    """Pendant la réindexation RTE, même un export conforme au catalogue peut perdre une région."""
    counts = region_counts(path)
    if set(counts) != set(CODES):
        raise ValueError(f"{path.name} ne couvre pas les 12 régions attendues.")
    if previous and previous.is_file():
        lost = region_counts(previous) - counts
        if lost:
            raise ValueError(f"{path.name} perd des relevés pour les régions {', '.join(lost)}.")
    return counts.total()


def full_archive(path: Path, start: date, stop: date):
    """Contrôle indépendant lors de la réindexation nocturne du catalogue RTE."""
    days = defaultdict(int)
    with path.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file, delimiter=";"):
            code, day, hour = row["code_insee_region"], row["date"], row["heure"]
            if code not in CODES or not start.isoformat() <= day < stop.isoformat():
                return False
            h, m = map(int, hour.split(":"))
            if not (0 <= h < 24 and m in (0, 30)):
                return False
            bit = 1 << (2 * h + m // 30)
            if days[code, day] & bit:
                return False
            days[code, day] |= bit
    return len(days) == len(CODES) * (stop - start).days and all(
        mask == (1 << 48) - 1 for mask in days.values()
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(newline="\n")
    if sys.argv[1] == "plan":
        plan(Path(sys.argv[2]), sys.argv[3])
    elif sys.argv[1] == "cached-full":
        start, stop = map(date.fromisoformat, sys.argv[3:5])
        expected = len(CODES) * 48 * (stop - start).days
        if int(sys.argv[5]) >= expected or not full_archive(Path(sys.argv[2]), start, stop):
            raise SystemExit(1)
        print(expected)
    elif sys.argv[1] == "full":
        if not full_archive(
            Path(sys.argv[2]), date.fromisoformat(sys.argv[3]), date.fromisoformat(sys.argv[4])
        ):
            raise SystemExit(1)
    else:
        print(row_count(Path(sys.argv[2]), Path(sys.argv[3]) if len(sys.argv) > 3 else None))
