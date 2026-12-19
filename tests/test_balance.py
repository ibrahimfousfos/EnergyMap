"""Invariants des diagnostics et recoupements indépendants avec le CSV de RTE."""

import csv
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from energymap.analysis import hourly_series
from energymap.balance import (
    comparable_periods,
    dashboard_metrics,
    histogram,
    longest_deficit,
    observations,
    recurring_deficit,
    regional_totals,
)
from energymap.balance_view import change, diagnosis, when
from energymap.config import CODES, DB, RAW, SOURCES, TIMEZONE
from energymap.map_view import frames
from energymap.queries import series
from energymap.views import daily_means

CSV = RAW / "eco2mix-2025.csv"
real = pytest.mark.skipif(not (CSV.is_file() and DB.is_file()), reason="Ingestion requise.")


def sample(net, start="2025-06-18", code="32"):
    times = pd.date_range(start, periods=len(net), freq="30min", tz=TIMEZONE)
    return pd.DataFrame(
        {
            "code": code,
            "instant": times,
            "jour": times.tz_localize(None).normalize(),
            "heure": times.strftime("%H:%M"),
            "horaire": times.strftime("%H:%M"),
            "consommation": 100.0,
            **{key: 0.0 for key in SOURCES},
            "solaire": [100.0 + x if x is not None else float("nan") for x in net],
        }
    )


def test_deficit_integrated_before_netting_and_missing_breaks_run():
    slots = observations(sample([-10, -20, None, -40, 0, 100]), national=False)
    totals = regional_totals(slots).iloc[0]
    assert (totals.attendus, totals.communs, totals.couverts) == (6, 5, 2)
    assert totals.deficit_mwh == 35
    assert totals.excedent_mwh == 50
    assert totals.solde_mwh == 15
    assert totals.deficit_max_mw == 40
    assert totals.heures_deficit == 1.5
    assert totals.taux == 106
    assert totals.part_temps == 40
    assert pd.isna(slots.deficit.iloc[2])
    episode = longest_deficit(slots)
    assert episode.hours == 1 and episode.end.hour == 1
    title, detail = diagnosis(slots, totals, False)
    assert "Excédent net" in title and "3 demi-heures sur 5" in detail
    assert "40,0 MW" in detail and "01:30" in detail


def test_incomplete_region_removed_only_from_common_panel():
    data = pd.concat([sample([10, -10], code=code) for code in CODES], ignore_index=True)
    data.loc[0, "eolien"] = None
    local = observations(data[data.code == "32"], national=False)
    assert regional_totals(local).communs.item() == 2
    national = observations(data, national=True)
    assert regional_totals(national).communs.eq(1).all()
    assert dashboard_metrics(national) == {
        "couverture": 90,
        "production": 0.54,
        "consommation": 0.6,
        "renouvelable": 100,
        "regions": 12,
    }
    assert dashboard_metrics(observations(data.iloc[2:], national=True)) == {}


def test_missing_or_zero_denominators_and_balanced_slots():
    absent = observations(sample([None, None]), national=False)
    row = regional_totals(absent).iloc[0]
    assert not row.communs and pd.isna(row.deficit_mwh) and pd.isna(row.heures_deficit)
    zero = observations(sample([-100]).assign(consommation=0.0), national=False)
    totals = regional_totals(zero).iloc[0]
    assert pd.isna(totals.taux) and totals.part_temps == 100
    assert pd.isna(dashboard_metrics(zero)["renouvelable"])
    assert change("consommation", {"consommation": 1}, {"consommation": 0}) == "—"
    assert longest_deficit(zero) is None
    title, detail = diagnosis(zero, totals, False)
    assert "s’équilibrent" in title and "chaque demi-heure" in detail


def test_map_sums_only_regional_shortfalls_and_preserves_gaps():
    data = pd.concat([sample([30, None]), sample([-20, -40], code="11")], ignore_index=True)
    first, last = frames(data, "deficit")
    assert first["values"] == {"32": 0.0, "11": 20.0}
    assert first["total"] == 20.0
    assert last["values"] == {"32": None, "11": 40.0}
    assert last["total"] is None


@pytest.mark.parametrize(
    "net", [[0, 0], [None], [1], [-25, -25], [-100, -50, -0.5, 0, 0.5, 50, 100, None]]
)
def test_histogram_conserves_each_sign_and_separates_exact_zeros(net):
    values = pd.Series(net, dtype=float)
    bins, step, zeros = histogram(values)
    assert step > 0 and zeros == values.eq(0).sum()
    assert bins.effectif.sum() + zeros == values.count()
    assert bins.loc[bins.borne < 0, "effectif"].sum() == values.lt(0).sum()
    assert bins.loc[bins.borne >= 0, "effectif"].sum() == values.gt(0).sum()
    for row in bins.itertuples():
        assert (
            row.effectif
            == (values.between(row.borne, row.borne + step, inclusive="left") & values.ne(0)).sum()
        )


def test_pair_same_elapsed_slots_and_drop_ambiguous_clock_labels():
    current = observations(sample([10, -20, None]), national=False)
    previous = observations(sample([0, 0, 100, 100], "2025-06-17"), national=False)
    now, ref, count = comparable_periods(current, previous, False)
    assert count == 2 and now["couverture"] == 95 and ref["couverture"] == 100
    assert change("production", now, ref) == "-5,00 %"
    assert comparable_periods(current, previous, True) == ({}, {}, 0)
    autumn = observations(sample([-1] * 50, "2025-10-26"), national=False)
    normal = observations(sample([1] * 48, "2025-10-25"), national=False)
    assert comparable_periods(autumn, normal, False)[2] == 46
    assert longest_deficit(autumn).hours == 25
    assert when(autumn.instant.iloc[4], False) == "02:00 UTC+02"
    assert when(autumn.instant.iloc[6], False) == "02:00 UTC+01"
    assert recurring_deficit(autumn) is None
    spring = observations(sample([-1] * 46, "2025-03-30"), national=False)
    assert longest_deficit(spring).hours == 23
    assert comparable_periods(spring, normal, False)[2] == 46


@real
def test_observed_case_study_against_raw_csv():
    day = date(2025, 6, 18)
    with CSV.open(encoding="utf-8-sig", newline="") as stream:
        rows = [r for r in csv.DictReader(stream, delimiter=";") if r["date"] == day.isoformat()]
    raw = [
        sum(float(r[s]) for s in SOURCES) - float(r["consommation"])
        for r in rows
        if r["code_insee_region"] == "32"
    ]
    slots = observations(series(day), national=True)
    kpis = dashboard_metrics(slots)
    assert len(rows) == 576 and kpis["regions"] == 6
    assert kpis["consommation"] == pytest.approx(1109.333)
    assert kpis["production"] == pytest.approx(1403.89)
    assert kpis["couverture"] == pytest.approx(100 * 1403.89 / 1109.333)
    renewable = sum(float(r[s]) for r in rows for s in ("hydraulique", "eolien", "solaire")) * 0.5
    assert kpis["renouvelable"] == pytest.approx(100 * renewable / 1_403_890)
    local = slots[slots.code == "32"]
    summary = regional_totals(local).iloc[0]
    assert summary.deficit_mwh == -0.5 * sum(x for x in raw if x < 0) == 3248.5
    assert summary.excedent_mwh == 0.5 * sum(x for x in raw if x > 0) == 3975.5
    assert summary.solde_mwh == 727
    assert summary.heures_deficit == 11 and summary.deficit_max_mw == -min(raw) == 661
    event = longest_deficit(local)
    assert event.hours == 9.5
    assert (when(event.start, False), when(event.end, False)) == ("07:00", "16:30")
    assert histogram(local.solde)[0].effectif.tolist() == [2, 6, 5, 9, 12, 6, 5, 3]


@real
def test_monthly_recurrence_hourly_net_and_partial_days():
    month = date(2025, 6, 1)
    end = datetime(2026, 1, 1, tzinfo=ZoneInfo(TIMEZONE))
    slots = observations(series(month, "32", monthly=True), national=False)
    assert recurring_deficit(slots) == ("13:00", 23, 30)
    assert slots.horaire.nunique() == len(slots) == 1440
    hourly = hourly_series(month, "32", end)
    assert hourly.solde.sum() == slots.solde.sum() * 0.5
    assert hourly.loc[hourly.debut.eq("2025-06-18 13:00:00+02:00"), "solde"].item() == -579
    october = series(date(2025, 10, 1), "32", monthly=True)
    assert october.horaire.nunique() == len(october) == 1490
    means = daily_means(october)
    assert len(means) == 31 and means.consommation.count() == 30
    assert pd.isna(means.loc[means.horaire == "26/10", "consommation"].item())
