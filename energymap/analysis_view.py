"""Vues interactives des profils de consommation, corrélations et taux de couverture."""

import time
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from energymap.analysis import correlate, heatmap_grid
from energymap.config import CODES
from energymap.map_view import INDICATORS
from energymap.views import card, number, signed
from energymap.weather import CITIES, METRICS, REFRESH, weather_month

WEEKDAYS = ("Lun.", "Mar.", "Mer.", "Jeu.", "Ven.", "Sam.", "Dim.")
SCALE = ["#e0f6ee", "#99e0cd", "#45c5b4", "#0b918c", "#145f79", "#153351"]
BALANCE_SCALE = ["#a52b49", "#de646a", "#f7b7ad", "#edf1f3", "#94dfcf", "#18a18c", "#006359"]


def chart(fig, height, margin):
    fig.update_layout(
        height=height,
        margin=margin,
        separators=", ",
        font=dict(family="Arial, sans-serif", size=12, color="#526873"),
        hoverlabel=dict(bgcolor="white", font_size=13),
        paper_bgcolor="white",
        plot_bgcolor="white",
        showlegend=False,
    )
    fig.update_xaxes(fixedrange=True, automargin=True, zeroline=False)
    fig.update_yaxes(fixedrange=True, automargin=True, zeroline=False)
    st.plotly_chart(
        fig,
        theme=None,
        width="stretch",
        config={"displayModeBar": False, "scrollZoom": False, "responsive": True},
    )


def heatmap_view(hours, month, territory, balance=False):
    field = "solde" if balance else "consommation"
    values = hours[field].dropna()
    if values.empty:
        st.info("Aucune heure complète pour cet indicateur et ce territoire.")
        return
    peak = hours.loc[values.idxmin() if balance else values.idxmax()]
    grid, repeated = heatmap_grid(hours, field)
    low, high = values.min(), values.max()
    scale = SCALE
    if balance:
        scale = BALANCE_SCALE
        high = max(abs(low), abs(high), 1)
        low = -high
    with st.container(border=True, key="heat_panel"):
        st.html(f"""<div class="analysis-title">
          <h3>{escape(territory)} · MW</h3>
          <div class="heat-scale">{number(low, 1)}<i style="background:linear-gradient(90deg,{",".join(scale)})"></i>{number(high, 1)}</div>
        </div>""")
        # Une case par heure parisienne. Le dimanche d'automne, deux demi-cases
        # partagent la colonne 02 h et conservent chacune leur propre décalage.
        fig = go.Figure()
        common = dict(
            colorscale=scale,
            zmin=low,
            zmax=max(high, low + 0.01),
            showscale=False,
            xgap=2,
            ygap=2,
            hoverongaps=False,
            hovertemplate="%{text}<br><b>%{z:,.1f} MW</b><extra></extra>",
        )
        labels, text = [], []
        for day in grid.index:
            current = month.replace(day=int(day))
            label = f"{WEEKDAYS[current.weekday()]} {day:02d}"
            labels.append(label)
            text.append([f"{label}/{month:%m} · {h:02d}:00" for h in range(24)])
        fig.add_heatmap(z=grid.to_numpy(), x=list(range(24)), y=grid.index, text=text, **common)
        if not repeated.empty:
            day, hour = repeated.iloc[0][["jour", "heure"]]
            fig.add_heatmap(
                z=[repeated[field].tolist()],
                x=[hour - 0.25, hour + 0.25],
                y=[day - 0.5, day + 0.5],
                text=[[ts.strftime("%d/%m · %H:%M UTC%z")[:-2] for ts in repeated.debut]],
                **common,
            )
        fig.update_xaxes(
            side="top",
            range=[-0.5, 23.5],
            showgrid=False,
            tickvals=list(range(0, 24, 2)),
            ticktext=[f"{h:02d}h" for h in range(0, 24, 2)],
            tickangle=0,
            ticklabelstandoff=6,
        )
        fig.update_yaxes(
            range=[grid.index[-1] + 0.5, grid.index[0] - 0.5],
            showgrid=False,
            tickvals=grid.index,
            ticktext=labels,
            ticklabelstandoff=6,
        )
        chart(fig, max(110, 50 + len(grid) * 19), dict(l=55, r=4, t=30, b=2))
        st.html(f"""<div class="heat-info">
            <span>{"Solde horaire minimal" if balance else "Pointe horaire"} <b>{number(peak[field], 1)} MW</b> le {peak.debut:%d/%m à %H:%M}</span>
            <span><b>{len(values)} / {len(hours)}</b> heures complètes</span>
        </div>""")
        note = "Chaque case représente la puissance moyenne sur une heure. Une case blanche indique une heure absente ou incomplète."
        if balance:
            note = (
                "Solde horaire moyen (production − consommation). Rouge en déficit, vert en excédent, gris près de zéro. "
                "Deux demi-heures de signes opposés peuvent se compenser. Les cases blanches sont indisponibles."
            )
        if not repeated.empty:
            note += " Le jour du passage à l’heure d’hiver, 02 h est dédoublée de gauche à droite (UTC+02 puis UTC+01)."
        st.caption(note)


def correlation_view(hours, month, code, region):
    with st.spinner("Chargement de la météo du mois…"):
        batches = weather_month(month, st.session_state.today)
    available = [batch for batch in batches if batch is not None]
    if len(available) < len(batches) or any(b.stale for b in available):
        st.session_state.weather_next = time.time() + 300
        st.warning(
            "Météo incomplète ou non actualisée. Seules les heures disponibles sont utilisées."
        )
    if not available:
        return
    recent = [b.fetched + REFRESH for b in available if not b.archive and not b.stale]
    if recent:
        st.session_state.weather_next = min(
            *recent, st.session_state.get("weather_next", float("inf"))
        )
    weather = pd.concat([b.hourly for b in available], ignore_index=True)
    pairs = hours.merge(
        weather[weather.code.eq(code)],
        how="left",
        left_on="debut",
        right_on="instant",
        validate="one_to_one",
    )
    stats = {key: correlate(pairs, key, metric.power) for key, metric in METRICS.items()}
    names = {
        "temperature_2m": "Température et consommation",
        "wind_speed_10m": "Vent et éolien",
        "shortwave_radiation": "Rayonnement et solaire",
        "precipitation": "Précipitations et consommation",
    }
    labels = {
        key: f"{names[key]}  \n**r = {signed(result.r) if result.r is not None else '—'}**"
        for key, result in stats.items()
    }
    city = CITIES[code][0]
    with st.container(border=True, key="correlation_panel"):
        st.html(f"""<div class="analysis-title">
            <h3>Corrélation de Pearson</h3><span>{escape(region)} · Météo à {city}</span>
        </div>""")
        with st.container(key="pair_metric"):
            field = st.radio(
                "Variables à comparer",
                list(METRICS),
                format_func=labels.get,
                index=list(METRICS).index(st.session_state.weather_field),
                horizontal=True,
                width="stretch",
                label_visibility="collapsed",
            )
        st.session_state.weather_field = field
        metric, result = METRICS[field], stats[field]
        valid = result.points
        if valid.empty:
            st.info("Aucune heure complète en commun entre la météo et cette série électrique.")
            return
        x, y = valid[field], valid[metric.power]
        fig = go.Figure()
        dates = valid.debut.dt.strftime("%d/%m/%Y · %H:%M UTC%z").str[:-2]
        fig.add_scatter(
            x=x,
            y=y,
            mode="markers",
            marker=dict(size=7, color="#068579", opacity=0.46),
            customdata=dates,
            hovertemplate=(
                "%{customdata}<br>%{x:,.2f} "
                + metric.unit
                + " · <b>%{y:,.1f} MW</b><extra></extra>"
            ),
        )
        if result.r is not None:
            ends = [x.min(), x.max()]
            fig.add_scatter(
                x=ends,
                y=[result.intercept + result.slope * value for value in ends],
                mode="lines",
                line=dict(width=2.8, color="#dc7936"),
                hoverinfo="skip",
            )
        fig.update_xaxes(title_text=f"{metric.name} ({metric.unit})", gridcolor="#e8eff1")
        fig.update_yaxes(
            title_text=f"{INDICATORS[metric.power]} (MW)",
            gridcolor="#e8eff1",
            separatethousands=True,
        )
        chart(fig, 345, dict(l=60, r=12, t=8, b=46))
        trend = "<span>Tendance linéaire</span>" if result.r is not None else ""
        st.html(f"""<div class="pair-key"><span>Heures communes · {len(valid)} / {len(hours)}</span>
                {trend}</div>""")
        if result.r is None:
            st.info(
                "Coefficient indisponible. Il faut trois paires au minimum et deux séries non constantes."
            )
        models = " et ".join("ERA5" if b.archive else "modèles récents" for b in available)
        st.caption(
            "Le coefficient r varie de −1 à +1. Son signe indique le sens de la relation linéaire. "
            "Un cycle journalier commun peut expliquer une corrélation élevée sans établir de causalité. "
            f"[Open-Meteo](https://open-meteo.com/) · {models} · RTE."
        )


def autonomy_view(totals, regions):
    if totals.empty or not totals.communs.iloc[0]:
        st.info("Aucune demi-heure complète en commun pour les 12 régions sur cette période.")
        return
    count, expected = totals.communs.iloc[0], totals.attendus.iloc[0]
    if count < expected:
        st.warning(
            f"Bilan partiel sur {number(count)} demi-heures communes sur {number(expected)}. "
            "Les créneaux incomplets sont retirés pour les 12 régions."
        )
    demand = totals.consommation_mwh.sum()
    balance = totals.solde_mwh.sum() / 1000
    rate = 100 * totals.production_mwh.sum() / demand if demand > 0 else None
    with st.container(key="coverage_metrics"):
        a, b, c = st.columns(3)
        with a:
            card("Couverture des 12 régions", number(rate, 1), "%")
        with b:
            card("Solde de production", signed(balance), "GWh")
        with c:
            card(
                "Régions à 100 % ou plus", str(int(totals.taux.ge(100).sum())), f"sur {len(CODES)}"
            )
    with st.container(border=True, key="coverage_panel"):
        st.html(f"""<div class="analysis-title">
            <h3>Production et consommation</h3>
            <span>{number(count)} demi-heures communes</span></div>""")
        limit = max(120, totals.taux.max())
        rows = []
        for item in totals.itertuples():
            rate = item.taux
            width = max(0, 100 * rate / limit) if pd.notna(rate) else 0
            cls = "surplus" if rate >= 100 else "deficit"
            rows.append(f"""<tr class="{cls}">
                <th scope="row">{escape(regions[item.code])}</th>
                <td><div class="coverage-rate">
                  <div class="coverage-track"><i style="width:{width}%"></i></div>
                  <b>{number(rate, 1)}{" %" if pd.notna(rate) else ""}</b></div></td>
                <td data-label="Production · GWh">{number(item.production_mwh / 1000, 2)}</td>
                <td data-label="Consommation · GWh">{number(item.consommation_mwh / 1000, 2)}</td>
                <td data-label="Solde · GWh">{signed(item.solde_mwh / 1000)}</td>
                <td data-label="Temps couvert">{number(item.part_temps, 1)} %</td></tr>""")
        st.html(f"""<div class="scroll"><table class="coverage" style="--target:{10000 / limit}%">
            <thead><tr><th>Région</th><th>Couverture</th><th>Production<br>GWh</th>
            <th>Consommation<br>GWh</th><th>Solde<br>GWh</th><th>Temps<br>couvert</th>
            </tr></thead><tbody>{"".join(rows)}</tbody></table></div>""")
        st.caption(
            "Le trait indique 100 %. La couverture divise la production totale par la consommation. "
            "Le temps couvert est la part des demi-heures où la production atteint la demande. "
            "Le solde soustrait la consommation à la production. Il ne mesure pas les échanges physiques."
        )
