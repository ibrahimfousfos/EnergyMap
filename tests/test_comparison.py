"""Vérifier que les comparaisons portent sur les mêmes mois et les mêmes régions."""

import pandas as pd
import pytest

from energymap import queries
from energymap.config import CODES, MEASURES
from energymap.queries import compare_years, indicators, national_day


def test_common_months_depend_on_indicator_and_ratio_is_weighted():
    years = [2024, 2025]
    dates = pd.to_datetime(["2024-01", "2024-02", "2024-03", "2025-01", "2025-02", "2025-03"])
    data = pd.DataFrame(0.0, index=dates, columns=MEASURES)
    data["consommation"] = [100, 300, 120, 200, 200, 90]
    data["solaire"] = [10, 90, 60, 10, 20, None]
    monthly = indicators(data)
    _, consumption, months = compare_years(monthly, years, "consommation")
    assert months == [1, 2, 3]
    assert consumption.to_dict() == {2024: 520, 2025: 490}
    _, ratios, months = compare_years(monthly, years, "ratio_solaire")
    assert months == [1, 2]
    assert ratios.to_dict() == {2024: 25, 2025: 7.5}
    _, march, _ = compare_years(monthly, years, "ratio_solaire", 3)
    assert march[2024] == 50 and pd.isna(march[2025])
    _, missing, months = compare_years(monthly, [2024, 2026], "solaire")
    assert missing.isna().all() and months == []


def test_one_missing_region_disables_only_affected_series():
    frame = pd.DataFrame(1.0, index=CODES, columns=MEASURES)
    frame["instant"] = pd.Timestamp("2025-01-01T10:00+01:00")
    frame["horaire"] = "10:00"
    frame.loc["11", "eolien"] = None
    frame.loc["11", "consommation"] = 13
    power, totals = national_day(frame)
    assert pd.isna(power.production.iloc[0]) and pd.isna(totals.eolien)
    assert totals.consommation == pytest.approx(12)
    assert totals.ratio_solaire == pytest.approx(50)


def test_partial_ratio_uses_matching_times_and_limits_missing_hours(monkeypatch):
    period = pd.Timestamp("2025-10-01")
    monthly = pd.DataFrame({"ratio_solaire": [None]}, index=[period])
    slots = pd.DataFrame(0.0, index=range(4), columns=MEASURES)
    slots["periode"] = period
    slots["consommation"] = [100, 300, 400, None]
    slots["solaire"] = [10, 90, None, 50]
    monkeypatch.setattr(queries, "query", lambda *args: slots)
    partial = queries.partial_months(monthly, "11", "ratio_solaire")[2025, 10]
    assert partial.value == 25
    slots.loc[1, "solaire"] = None
    assert not queries.partial_months(monthly, "11", "ratio_solaire")
