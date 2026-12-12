"""Une nouvelle version du provisoire ne doit pas invalider le dernier instantané lisible."""

import csv
import json
from datetime import date, datetime
from subprocess import CalledProcessError

import duckdb
import pytest

from energymap import ingest, sync
from energymap.catalog import row_count
from energymap.config import CODES, MEASURES, REQUIRED, paris_today


def export(raw, source, quarters, version):
    name = "eco2mix-2025" if source == "archive" else "direct-2025-01"
    path = raw / f"{name}.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=sorted(REQUIRED), delimiter=";")
        writer.writeheader()
        for hour, power in quarters:
            writer.writerow(
                {
                    **dict.fromkeys(MEASURES, "0"),
                    "code_insee_region": "11",
                    "libelle_region": "Île-de-France",
                    "nature": "Données temps réel" if source == "direct" else "Données définitives",
                    "date": "2025-01-01",
                    "heure": hour,
                    "date_heure": f"2025-01-01T{hour}:00+01:00",
                    "consommation": power,
                }
            )
    (raw / f"{name}.csv.version").write_text(version)
    (raw / f"catalogue-{source}.tsv").write_text(
        f"{name}\t2025-01-01\t2025-02-01\t{len(quarters)}\t{version}\n"
    )


def test_incremental_refresh_and_rollback(tmp_path):
    geometry = {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [0, 1], [0, 0]]]}
    features = [{"properties": {"code": code, "nom": code}, "geometry": geometry} for code in CODES]
    (tmp_path / "regions-2025.geojson").write_text(json.dumps({"features": features}))
    db = tmp_path / "test.duckdb"
    today = date(2025, 1, 1)

    export(tmp_path, "archive", [("00:00", "200")], "archive1")
    export(tmp_path, "direct", [("00:30", "60"), ("00:45", "80")], "direct1")
    ingest.build(tmp_path, db, today=today)
    original = db.stat().st_mtime_ns
    ingest.build(tmp_path, db, today=today)
    assert db.stat().st_mtime_ns == original

    export(tmp_path, "direct", [("00:30", "100"), ("00:45", "120")], "direct2")
    ingest.build(tmp_path, db, sources=["direct"], today=today)
    updated = db.stat().st_mtime_ns
    with duckdb.connect(str(db), read_only=True) as con:
        assert con.execute("SELECT consommation FROM releves ORDER BY instant").fetchall() == [
            (200,),
            (110,),
        ]

    export(tmp_path, "direct", [("00:30", "erreur"), ("00:45", "120")], "direct3")
    with pytest.raises(duckdb.Error, match="invalide"):
        ingest.build(tmp_path, db, sources=["direct"], today=today)
    assert db.stat().st_mtime_ns == updated
    versions, _ = ingest.existing(db)
    assert versions == {"eco2mix-2025.csv": "archive1", "direct-2025-01.csv": "direct2"}


def test_sync_offline_reports_stale_snapshot(tmp_path, monkeypatch):
    stamp = "2025-01-01T00:00:00+01:00"
    status = tmp_path / "synchronisation.json"
    status.write_text(json.dumps({"jour_archive": paris_today().isoformat(), "succes": stamp}))
    monkeypatch.setattr(sync, "DATA", tmp_path)
    monkeypatch.setattr(sync, "STATUS", status)
    monkeypatch.setattr(sync, "existing", lambda db: ({}, paris_today()))
    loaded = []
    monkeypatch.setattr(sync, "build", lambda **args: loaded.append(args["sources"]))

    def outage(args, check):
        assert args[-1] == "direct"
        raise CalledProcessError(22, args)

    monkeypatch.setattr(sync.subprocess, "run", outage)
    assert not sync.synchronize()
    assert loaded == [[]]
    assert sync.get_status()["succes"] == stamp
    assert "direct" in sync.get_status()["erreurs"][0]
    assert datetime.fromisoformat(sync.get_status()["prochaine"]).timestamp() > sync.time.time()


def test_next_check_follows_completion_across_dst(tmp_path, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2025, 3, 30, 1, 45, tzinfo=tz)

    monkeypatch.setattr(sync, "datetime", Clock)
    monkeypatch.setattr(sync, "DATA", tmp_path)
    monkeypatch.setattr(sync, "STATUS", tmp_path / "synchronisation.json")
    monkeypatch.setattr(sync, "existing", lambda db: ({}, paris_today()))
    monkeypatch.setattr(sync.subprocess, "run", lambda args, check: None)
    monkeypatch.setattr(sync, "build", lambda **args: None)
    assert sync.synchronize()
    assert sync.get_status()["succes"] == "2025-03-30T01:45:00+01:00"
    assert sync.get_status()["prochaine"] == "2025-03-30T03:15:00+02:00"


def test_reindexing_must_not_remove_a_region_from_cached_month(tmp_path):
    def write_export(name, codes):
        path = tmp_path / name
        with path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=sorted(REQUIRED), delimiter=";")
            writer.writeheader()
            writer.writerows({"code_insee_region": code} for code in codes)
        return path

    original = write_export("cache.csv", CODES * 2)
    missing = write_export("region_absente.csv", CODES[:-1] * 2)
    extended = write_export("export_suivant.csv", CODES * 2 + (CODES[0],))
    with pytest.raises(ValueError, match="12 régions"):
        row_count(missing, original)
    with pytest.raises(ValueError, match="perd des relevés"):
        row_count(original, extended)
    assert row_count(extended, original) == 25
