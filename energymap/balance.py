"""Équilibres observés au pas de 30 minutes, avant toute compensation dans le temps."""

from dataclasses import dataclass
from datetime import timedelta
from math import ceil, floor, log10

import pandas as pd

from energymap.config import CODES, MEASURES
from energymap.queries import indicators


def observations(data: pd.DataFrame, *, national: bool) -> pd.DataFrame:
    """Garder la grille complète pour distinguer un trou d'une demi-heure à l'équilibre."""
    slots = indicators(data)
    valid = slots.production.notna() & slots.consommation.notna()
    if national:
        valid = valid.groupby(slots.instant).transform("sum").eq(len(CODES))
    slots.loc[~valid, [*MEASURES, "production", "ratio_solaire"]] = float("nan")
    slots["solde"] = slots.production - slots.consommation
    slots["deficit"] = (-slots.solde).clip(lower=0)
    slots["excedent"] = slots.solde.clip(lower=0)
    return slots


def regional_totals(slots: pd.DataFrame) -> pd.DataFrame:
    """Compter les créneaux par signe et intégrer séparément les deux sens en MWh."""
    groups = slots.assign(couvert=slots.solde.ge(0)).groupby("code")
    energy = (
        groups[["production", "consommation", "solde", "deficit", "excedent"]].sum(min_count=1)
        * 0.5
    )
    totals = energy.add_suffix("_mwh")
    totals["attendus"] = groups.size()
    totals["communs"] = groups.solde.count()
    totals["couverts"] = groups.couvert.sum()
    totals["heures_deficit"] = (totals.communs - totals.couverts).where(totals.communs > 0) * 0.5
    totals["deficit_max_mw"] = groups.deficit.max()
    totals["taux"] = (
        100 * totals.production_mwh / totals.consommation_mwh.where(totals.consommation_mwh > 0)
    )
    totals["part_temps"] = 100 * totals.couverts / totals.communs.where(totals.communs > 0)
    return totals.reset_index().sort_values(["taux", "code"], ascending=[False, True])


def dashboard_metrics(slots: pd.DataFrame) -> dict[str, float]:
    """Indicateurs nationaux sur les mêmes demi-heures dans les douze régions."""
    rows = slots.dropna(subset=["solde"])
    if rows.empty:
        return {}
    demand, supply = rows.consommation.sum(), rows.production.sum()
    renewable = rows[["hydraulique", "eolien", "solaire"]].sum().sum()
    return {
        "couverture": 100 * supply / demand if demand > 0 else float("nan"),
        "consommation": demand * 0.5 / 1000,
        "production": supply * 0.5 / 1000,
        "renouvelable": 100 * renewable / supply if supply > 0 else float("nan"),
        "regions": int(rows.groupby("code").solde.sum().lt(0).sum()),
    }


def comparable_periods(
    current: pd.DataFrame, previous: pd.DataFrame, monthly: bool
) -> tuple[dict[str, float], dict[str, float], int]:
    """Même heure locale et même numéro de jour du mois, sans heure ambiguë."""

    def align(slots):
        labels = slots.instant.dt.strftime("%d %H:%M" if monthly else "%H:%M")
        # Retirer les deux occurrences de l'heure double avant d'écarter les lacunes.
        repeat = slots.assign(label=labels).duplicated(["code", "label"], keep=False)
        valid = slots.solde.notna() & ~repeat
        return slots.loc[valid].set_index(labels[valid])

    left, right = align(current), align(previous)
    common = left.index.intersection(right.index)
    return dashboard_metrics(left.loc[common]), dashboard_metrics(right.loc[common]), len(common)


@dataclass(frozen=True)
class Episode:
    start: pd.Timestamp
    end: pd.Timestamp
    hours: float


def longest_deficit(slots: pd.DataFrame) -> Episode | None:
    """Premier épisode de durée maximale. Un trou ou un solde nul interrompt la série."""
    negative = slots.loc[slots.solde < 0, "instant"].sort_values()
    if negative.empty:
        return None
    step = timedelta(minutes=30)
    runs = negative.groupby(negative.diff().ne(step).cumsum()).agg(["min", "max", "size"])
    run = runs.loc[runs["size"].idxmax()]
    return Episode(run["min"], run["max"] + step, run["size"] * 0.5)


def recurring_deficit(slots: pd.DataFrame) -> tuple[str, int, int] | None:
    """Demi-heure locale en déficit sur le plus de jours, départagée par le cumul."""
    valid = slots.dropna(subset=["solde"])
    # En automne, compter au plus une fois un même jour pour une heure locale.
    daily = valid.groupby(["heure", "jour"]).deficit.sum().reset_index()
    by_hour = daily.assign(negative=daily.deficit.gt(0)).groupby("heure")
    table = by_hour.agg(
        jours=("negative", "sum"), total=("negative", "size"), mwh=("deficit", "sum")
    )
    ranked = table.sort_values(["jours", "mwh"], ascending=False)
    if ranked.empty or ranked.jours.iloc[0] < 2:
        return None
    return ranked.index[0], int(ranked.jours.iloc[0]), int(ranked.total.iloc[0])


def histogram(values: pd.Series) -> tuple[pd.DataFrame, float, int]:
    """Classes [borne, borne + pas[ alignées sur zéro. Isoler les équilibres exacts."""
    clean = values.dropna()
    zeros = int(clean.eq(0).sum())
    nonzero = clean[clean.ne(0)]
    if nonzero.empty:
        return pd.DataFrame(columns=["borne", "effectif"]), 1.0, zeros
    target = max(0.5, (nonzero.max() - nonzero.min()) / 12)
    base = 10 ** floor(log10(target))
    step = next(m * base for m in (1, 2, 5, 10) if m * base >= target)
    # Les mesures RTE sont des multiples de 0,5 MW, y compris les paires de quarts d'heure.
    step = ceil(step * 2) / 2
    bins = (nonzero // step) * step
    counts = bins.value_counts().sort_index()
    return counts.rename_axis("borne").reset_index(name="effectif"), step, zeros
