"""Carte vectorielle locale. Chaque image utilise la même échelle journalière."""

import json
import math
from pathlib import Path

import pandas as pd
import streamlit as st

from energymap.atlas import BLUE, COVERAGE_SCALE, DEFICIT_SCALE, POWER_SCALE, RED
from energymap.balance import observations
from energymap.config import SOURCES
from energymap.queries import query
from energymap.weather import CITIES, METRICS

ASSETS = Path(__file__).parent / "assets"
INDICATORS = {
    "consommation": "Consommation",
    "solaire": "Solaire",
    "eolien": "Éolien",
    "ratio_solaire": "Solaire / consommation",
    "couverture": "Autonomie électrique",
    "deficit": "Déficit local",
    **SOURCES,
}
SCALES = {
    "couverture": COVERAGE_SCALE,
    "deficit": DEFICIT_SCALE,
    "temperature_2m": [BLUE, "#669fce", "#c5e0f6", "#f7e1d3", "#df8873", RED],
    "shortwave_radiation": ["#fff4d8", "#fbd576", "#f4a037", "#dc6227", RED],
}
# Points d'ancrage des valeurs à l'intérieur des contours (longitude, latitude).
ANCHORS = {
    "11": (2.55, 48.72),
    "24": (1.65, 47.48),
    "27": (4.92, 47.15),
    "28": (0.02, 49.11),
    "32": (2.84, 49.98),
    "44": (5.78, 48.80),
    "52": (-0.86, 47.42),
    "53": (-2.88, 48.15),
    "75": (0.16, 45.33),
    "76": (2.05, 43.81),
    "84": (4.88, 45.56),
    "93": (6.14, 43.96),
}

map_component = st.components.v2.component(
    "energy_map",
    html=(ASSETS / "map.html").read_text(encoding="utf-8"),
    css=(ASSETS / "map.css").read_text(encoding="utf-8"),
    js=(ASSETS / "map.js").read_text(encoding="utf-8"),
)


def project(lon: float, lat: float) -> tuple[float, float]:
    """Projection azimutale équivalente de Lambert, centrée sur la métropole."""
    phi, phi0, delta = map(math.radians, (lat, 46.5, lon - 2.5))
    a = math.sin(phi0) * math.sin(phi) + math.cos(phi0) * math.cos(phi) * math.cos(delta)
    k = 6371 * math.sqrt(2 / (1 + a))
    return (
        round(k * math.cos(phi) * math.sin(delta), 1),
        round(
            k * (math.sin(phi0) * math.cos(phi) * math.cos(delta) - math.cos(phi0) * math.sin(phi)),
            1,
        ),
    )


@st.cache_data(show_spinner=False)
def shapes(version: int) -> list[dict]:
    shapes = []
    for code, name, geo in query("SELECT * FROM regions ORDER BY code").itertuples(index=False):
        geometry = json.loads(geo)
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        paths = []
        for polygon in polygons:
            for ring in polygon:
                coords = (project(*point) for point in ring)
                paths.append("M" + " ".join(f"{x},{y}" for x, y in coords) + "Z")
        shapes.append(
            dict(code=code, name=name, path="".join(paths), anchor=project(*ANCHORS[code]))
        )
    return shapes


def frames(data: pd.DataFrame, indicator: str) -> list[dict]:
    if indicator == "deficit":
        data = observations(data, national=False)
    elif indicator == "couverture":
        production = data[list(SOURCES)].sum(axis=1, skipna=False)
        demand = data.consommation.where(data.consommation > 0)
        data = data.assign(production=production, couverture=100 * production / demand)
    result = []
    for _, group in data.groupby("instant", sort=False):
        values = {
            code: None if pd.isna(value) else float(value)
            for code, value in zip(group["code"], group[indicator], strict=True)
        }
        total = None
        if indicator in ("ratio_solaire", "couverture"):
            consumption = group["consommation"].sum()
            numerator = "solaire" if indicator == "ratio_solaire" else "production"
            if group[["consommation", numerator]].notna().all().all() and consumption > 0:
                total = float(100 * group[numerator].sum() / consumption)
        elif None not in values.values():
            total = sum(values.values())
            if indicator in METRICS:
                total = total / len(CITIES) if len(values) == len(CITIES) else None
        result.append(dict(hour=group["horaire"].iloc[0], values=values, total=total))
    return result


def _open_region():
    st.session_state.open_region = st.session_state["map"]["region"]


def display_map(data: pd.DataFrame, indicator: str, version: int, latest=False):
    metric = METRICS.get(indicator)
    payload = {
        "regions": shapes(version),
        "frames": frames(data, indicator),
        "day": data["jour"].iloc[0].strftime("%d/%m/%Y"),
        "title": metric.name if metric else INDICATORS[indicator],
        "unit": metric.unit
        if metric
        else "%"
        if indicator in ("ratio_solaire", "couverture")
        else "MW",
        "cities": {code: city[0] for code, city in CITIES.items()} if metric else None,
        "coverage": indicator == "couverture",
        "deficit": indicator == "deficit",
        "colors": SCALES.get(indicator, POWER_SCALE),
        "latest": latest,
    }
    map_component(data=payload, key="map", on_region_change=_open_region)
