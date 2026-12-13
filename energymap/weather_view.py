"""Carte horaire et comparaison des courbes météo et électriques par région."""

from datetime import datetime

import plotly.graph_objects as go
import streamlit as st

from energymap.config import DB
from energymap.map_view import INDICATORS, display_map
from energymap.sync import PARIS
from energymap.views import _time_axis, number, plot
from energymap.weather import CITIES, METRICS, hourly_power

DETAILS = {
    "temperature_2m": "Température à 2 m",
    "wind_speed_10m": "Vent à 10 m",
    "shortwave_radiation": "Rayonnement moyen sur l’heure",
    "precipitation": "Cumul sur l’heure",
}


def _remember_field(key):
    st.session_state.weather_field = st.session_state[key]


def choose_weather_field():
    st.session_state.map_metric = st.session_state.weather_field
    st.selectbox(
        "Indicateur météo",
        list(METRICS),
        format_func=lambda key: METRICS[key].name,
        key="map_metric",
        on_change=_remember_field,
        args=("map_metric",),
    )


def source(weather):
    if weather.archive:
        mode = "Réanalyse ERA5"
    elif weather.hourly.jour.iloc[0] == st.session_state.today:
        mode = "Modèles horaires · prévisions incluses"
    else:
        mode = "Modèles horaires"
    return f'{mode} · <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo ↗</a>'


def weather_map(weather, field, day):
    hourly = weather.hourly
    st.html(f"""<div class="weather-meta">
        <span>12 chefs-lieux · {DETAILS[field]}</span>
        <span>{source(weather)}</span></div>""")
    if hourly[field].isna().all():
        st.info("Cet indicateur météo est indisponible pour la journée sélectionnée.")
        return
    initial = None
    if day == st.session_state.today:
        now = datetime.now(PARIS)
        initial = max(0, int((hourly.instant.drop_duplicates() <= now).sum()) - 1)
    display_map(hourly, field, DB.stat().st_mtime_ns, initial=initial)


def summary_label(field, values):
    if values.isna().any():
        return "Données partielles" if values.notna().any() else "Indisponible"
    if field == "temperature_2m":
        return f"{number(values.min(), 1)} à {number(values.max(), 1)} °C"
    if field == "wind_speed_10m":
        return f"{number(values.max(), 1)} km/h max."
    if field == "shortwave_radiation":
        return f"{number(values.sum() / 1000, 2)} kWh/m²"
    return f"{number(values.sum(), 2)} mm"


def weather_chart(city, hourly, power, field):
    metric = METRICS[field]
    has_power = bool(power.notna().any())
    fig = go.Figure()
    rain = field == "precipitation"
    color = "#386fc1" if rain or field == "wind_speed_10m" else "#cc6728"
    values = dict(
        name=f"{metric.name} à {city} · {metric.unit}",
        x=hourly.horaire,
        y=hourly[field],
        yaxis="y2",
        hovertemplate=("%{y:,.2f} " if rain else "%{y:,.1f} ") + metric.unit + "<extra></extra>",
    )
    if rain:
        fig.add_bar(**values, marker_color=color, opacity=0.75)
    else:
        fig.add_scatter(
            **values,
            mode="lines+markers",
            line=dict(width=2.5, color=color),
            marker=dict(size=5),
            connectgaps=False,
        )
    if has_power:
        fig.add_scatter(
            name=f"{INDICATORS[metric.power]} · MW",
            x=hourly.horaire,
            y=power,
            mode="lines+markers",
            line=dict(width=3, color="#087e75"),
            marker=dict(size=5),
            hovertemplate="%{y:,.1f} MW<extra></extra>",
            connectgaps=False,
        )
    fig.update_layout(
        yaxis=dict(tickfont_color="#08766c", visible=has_power),
        yaxis2=dict(
            overlaying="y",
            side="right",
            tickfont_color=color,
            showgrid=False,
            fixedrange=True,
            automargin=True,
            zeroline=False,
            ticklabelstandoff=4,
            rangemode="normal" if field == "temperature_2m" else "tozero",
        ),
        showlegend=True,
    )
    _time_axis(fig, hourly)
    plot(fig, height=315)


def region_weather(weather, code, data):
    city = CITIES[code][0]
    hourly = weather.hourly.loc[weather.hourly.code.eq(code)]
    with st.container(border=True, key="weather_panel"):
        st.html(f"""<div class="weather-meta">
            <h3>Météo à {city}</h3><span>{source(weather)}</span>
            </div>""")
        summaries = {
            key: f"{metric.name}  \n**{summary_label(key, hourly[key])}**"
            for key, metric in METRICS.items()
        }
        # Les intitulés varient avec les cumuls. Recréer les boutons pour chaque
        # ville et chaque date en conservant la sélection indépendamment du libellé.
        key = f"weather_{code}_{weather.fetched}"
        field = st.session_state.weather_field
        with st.container(key="region_metric"):
            st.radio(
                "Indicateur météo",
                list(METRICS),
                format_func=summaries.get,
                index=list(METRICS).index(field),
                key=key,
                on_change=_remember_field,
                args=(key,),
                width="stretch",
                horizontal=True,
                label_visibility="collapsed",
            )
        if hourly[field].isna().all():
            st.info("Cet indicateur météo est indisponible pour cette ville.")
            return
        power = hourly_power(data, METRICS[field].power).reindex(hourly.instant)
        weather_chart(city, hourly, power, field)
        note = f"{DETAILS[field]} au chef-lieu de la région."
        if power.notna().any():
            note += " Chaque point électrique est la moyenne des deux demi-heures de la région."
        else:
            note += " Aucune heure complète disponible pour la puissance régionale."
        st.caption(note)
