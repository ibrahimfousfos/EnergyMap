"""Import incrémental. Une base entière et cohérente est publiée par renommage."""

import csv
import shutil
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from energymap.config import DB, RAW, TIMEZONE, next_month, paris_today
from energymap.load import load_measures, load_regions, setup
from energymap.transform import quality, transform


@dataclass(frozen=True)
class Partition:
    path: Path
    source: str
    start: date
    stop: date
    version: str


def partitions(raw, sources):
    result = []
    for source in sources:
        manifest = raw / f"catalogue-{source}.tsv"
        with manifest.open(encoding="utf-8", newline="") as file:
            for name, start, stop, _, version in csv.reader(file, delimiter="\t"):
                path = raw / f"{name}.csv"
                marker = path.with_suffix(".csv.version")
                if not path.is_file() or marker.read_text().strip() != version:
                    raise ValueError(f"{path.name} ne correspond pas au catalogue validé.")
                result.append(
                    Partition(
                        path, source, date.fromisoformat(start), date.fromisoformat(stop), version
                    )
                )
    return result


def existing(db: Path):
    if db.is_file():
        with duckdb.connect(str(db), read_only=True) as con:
            tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
            if {"imports", "qualite", "mesures_sources"} <= tables:
                versions = dict(con.execute("SELECT fichier, version FROM imports").fetchall())
                end = con.execute("SELECT fin_calendrier FROM qualite").fetchone()[0]
                return versions, end + timedelta(days=1)
    return {}, None


def merged_ranges(ranges):
    merged = []
    for start, stop in sorted(ranges):
        if start >= stop:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], stop))
        else:
            merged.append((start, stop))
    return merged


def build(raw=RAW, db=DB, sources=("archive", "direct"), force=False, today=None):
    today = today or paris_today()
    desired_end = next_month(today)
    versions, previous_end = existing(db)
    files = partitions(raw, sources)
    changed = [p for p in files if force or versions.get(p.path.name) != p.version]
    if not previous_end and not any(p.source == "archive" for p in changed):
        raise ValueError("Le premier chargement nécessite les archives régionales.")
    if not changed and previous_end >= desired_end:
        print("Base à jour, les partitions chargées sont réutilisées.")
        return
    with TemporaryDirectory(dir=db.parent) as tmp:
        staged = Path(tmp) / db.name
        if previous_end:
            shutil.copyfile(db, staged)
        with duckdb.connect(str(staged)) as con:
            con.execute(f"SET TimeZone = '{TIMEZONE}'")
            con.execute("SET threads=4")
            if not previous_end:
                load_regions(con, raw / "regions-2025.geojson")
            setup(con)
            for part in changed:
                print(f"Chargement de {part.path.name}…", flush=True)
                rows, last = load_measures(con, part.path, part.source, [part.start, part.stop])
                con.execute(
                    "INSERT OR REPLACE INTO imports VALUES (?, ?, ?, ?)",
                    [part.path.name, part.version, rows, last],
                )
            if not previous_end:
                first = con.execute("SELECT min(instant)::DATE FROM releves").fetchone()[0]
                ranges = [(first.replace(day=1), desired_end)]
            else:
                ranges = [(p.start, min(p.stop, desired_end)) for p in changed]
                ranges.append((previous_end, desired_end))
            for start, stop in merged_ranges(ranges):
                transform(con, start, stop)
            quality(con)
            first, last, regions, rows, provisional = con.execute("""
                SELECT debut, fin, regions, releves, provisoires FROM qualite
            """).fetchone()
        staged.replace(db)
    print(
        f"{first} → {last} • {regions} régions • {rows} demi-heures régionales, "
        f"dont {provisional} provisoires."
    )


if __name__ == "__main__":
    build()
