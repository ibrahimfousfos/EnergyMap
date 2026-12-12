"""Synchronisation au lancement et tant que le serveur fonctionne."""

import json
import os
import subprocess
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from filelock import FileLock

from energymap.config import DATA, DB, RAW, TIMEZONE
from energymap.ingest import build, existing

STATUS = DATA / "synchronisation.json"
INTERVAL = 30 * 60
PARIS = ZoneInfo(TIMEZONE)


def get_status():
    if STATUS.exists():
        return json.loads(STATUS.read_text(encoding="utf-8"))
    return {}


def synchronize(force=False):
    DATA.mkdir(parents=True, exist_ok=True)
    with FileLock(str(DATA / ".sync.lock"), timeout=1800):
        status = get_status()
        now = datetime.now(PARIS)
        stamp = now.isoformat(timespec="seconds")
        day = now.date().isoformat()
        _, ready = existing(DB)
        successful, errors = [], []
        for source in ("archive", "direct"):
            if source == "archive" and ready and not force and status.get("jour_archive") == day:
                continue
            args = [os.getenv("ENERGYMAP_BASH", "bash"), "scripts/extract.sh", source]
            try:
                subprocess.run(args + (["--force"] if force else []), check=True)
                successful.append(source)
            except (OSError, subprocess.CalledProcessError):
                errors.append(f"Échec du téléchargement de la source {source}.")
                if not ready and (RAW / f"catalogue-{source}.tsv").exists():
                    successful.append(source)
        try:
            build(sources=successful, force=force, today=now.date())
        except Exception as exc:
            if not ready:
                raise
            errors.append(f"La mise à jour des données a échoué ({exc}).")
        else:
            if "archive" in successful and not any("archive" in e for e in errors):
                status["jour_archive"] = day
        finished = datetime.now(PARIS)
        if not errors:
            status["succes"] = finished.isoformat(timespec="seconds")
        # Ajouter 1 800 secondes réelles, même lors d'un changement d'heure à Paris.
        following = datetime.fromtimestamp(finished.timestamp() + INTERVAL, PARIS)
        status.update(tentative=stamp, erreurs=errors, prochaine=following.isoformat())
        staging = STATUS.with_suffix(".tmp")
        staging.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
        staging.replace(STATUS)
        if errors:
            print(" ".join(errors), file=sys.stderr, flush=True)
            print("Les données validées restent accessibles.", file=sys.stderr)
        return not errors


def watch():
    while True:
        try:
            # Une commande manuelle peut avoir repoussé l'échéance pendant le sommeil.
            following = get_status().get("prochaine")
            if following:
                delay = datetime.fromisoformat(following).timestamp() - time.time()
                if delay > 0:
                    time.sleep(delay)
                    continue
            synchronize()
        except Exception as exc:
            print(f"Synchronisation différée : {exc}", file=sys.stderr, flush=True)
            time.sleep(INTERVAL)


if __name__ == "__main__":
    if "watch" in sys.argv:
        watch()
    elif not synchronize(force="--force" in sys.argv) and "--force" in sys.argv:
        raise SystemExit(1)
