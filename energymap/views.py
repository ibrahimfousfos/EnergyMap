"""Graphiques Plotly et tableaux de comparaison."""

from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from energymap.config import MEASURES, SOURCES

COLORS = {
    "nucleaire": "#274e78",
    "hydraulique": "#508dde",
    "eolien": "#18a995",
    "solaire": "#efb343",
    "thermique": "#dd765a",
    "bioenergies": "#8cbc59",
}
REGION_COLORS = ("#0a877d", "#4161a1")


def number(value, decimals=0):
    if pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")


def card(label, value, unit, note=""):
    st.html(f"""
        <div class="metric">
          <div>{escape(label)}</div>
          <strong>{escape(value)}</strong> <span>{escape(unit) if value != "—" else ""}</span>
          <small>{escape(note)}</small>
        </div>
    """)


def plot(fig, height=315):
    fig.update_layout(
        height=height,
        margin=dict(l=48, r=14, t=12, b=8),
        plot_bgcolor="white",
        paper_bgcolor="white",
        hovermode="x unified",
        font=dict(family="Arial, sans-serif", size=12, color="#526873"),
        separators=", ",
        hoverlabel=dict(bgcolor="white", font_size=13),
        legend=dict(orientation="h", y=1.04, yanchor="bottom", x=0, font_size=12),
        yaxis=dict(
            gridcolor="#e6eef1",
            rangemode="tozero",
            separatethousands=True,
            zeroline=False,
            ticklabelstandoff=4,
            automargin=True,
            tickformat=",.0f",
        ),
        xaxis=dict(showgrid=False, automargin=True, ticklabelstandoff=6),
    )
    st.plotly_chart(
        fig,
        theme=None,
        width="stretch",
        config={"displayModeBar": False, "scrollZoom": False, "responsive": True},
    )


def _time_axis(fig, data):
    ticks = [h for h in data["horaire"] if h.endswith(":00") and int(h[:2]) % 4 == 0]
    fig.update_xaxes(
        type="category", tickmode="array", tickvals=ticks, ticktext=ticks, fixedrange=True
    )
    fig.update_yaxes(fixedrange=True)


def region_view(data, totals, partial=False):
    complete = data["consommation"].notna().all()
    peak = data.loc[data["consommation"].idxmax()] if complete else None
    production = totals[[m + "_mwh" for m in SOURCES]].sum(skipna=False)
    cells = st.columns(4)
    with cells[0]:
        card("Consommation", number(totals.consommation_mwh, 1), "MWh")
    with cells[1]:
        card(
            "Pointe observée" if partial else "Pointe de consommation",
            number(peak.consommation, int(peak.consommation % 1 != 0)) if complete else "—",
            "MW",
            f"à {peak.horaire}" if complete else "",
        )
    with cells[2]:
        card("Production totale", number(production, 1), "MWh")
    with cells[3]:
        card("Solaire / consommation", number(totals.ratio_solaire, 2), "%")

    left, right = st.columns(2)
    with left, st.container(border=True, key="chart_demand"):
        st.subheader("Consommation · MW")
        fig = go.Figure(
            go.Scatter(
                x=data["horaire"],
                y=data["consommation"],
                mode="lines",
                name="Consommation",
                line=dict(width=3, color="#0b837c"),
                fill="tozeroy",
                fillcolor="rgba(39,178,154,.10)",
                hovertemplate="%{y:,.1f} MW<extra></extra>",
                showlegend=False,
            )
        )
        if complete:
            fig.add_scatter(
                x=[peak.horaire],
                y=[peak.consommation],
                mode="markers",
                showlegend=False,
                marker=dict(color="#0b837c", line=dict(width=2, color="white"), size=11),
                hoverinfo="skip",
            )
        _time_axis(fig, data)
        plot(fig)
        if complete:
            st.caption("Le point indique la première demi-heure où la consommation est maximale.")
        else:
            st.caption("Pointe indisponible car la courbe de consommation est incomplète.")
    with right, st.container(border=True, key="chart_sources"):
        st.subheader("Production par filière · MW")
        fig = go.Figure()
        for key, name in SOURCES.items():
            fig.add_bar(
                name=name,
                x=data["horaire"],
                y=data[key],
                marker_color=COLORS[key],
                hovertemplate="%{y:,.1f} MW<extra></extra>",
            )
        fig.update_layout(barmode="stack", bargap=0.07)
        _time_axis(fig, data)
        plot(fig, height=354)
    if pd.isna(totals.ratio_solaire):
        st.info(
            "Ratio solaire indisponible. La consommation est nulle ou une mesure nécessaire manque."
        )


def compare(totals, names):
    if (totals.complets < totals.attendus).any():
        details = " · ".join(
            f"{name} — {row.complets}/{row.attendus} relevés complets"
            for name, row in zip(names, totals.itertuples(), strict=True)
        )
        st.warning(f"Données incomplètes. {details}. Les bilans concernés sont indisponibles.")
    with st.container(border=True, key="chart_compare"):
        fig = go.Figure()
        labels = ["Consommation", *SOURCES.values()]
        columns = [m + "_mwh" for m in MEASURES]
        for i, name in enumerate(names):
            fig.add_bar(
                x=labels,
                y=totals.iloc[i][columns].tolist(),
                name=name,
                marker_color=REGION_COLORS[i],
                hovertemplate="%{y:,.1f} MWh<extra></extra>",
            )
        st.subheader("Consommation et production par filière · MWh")
        if totals[columns].notna().any().any():
            fig.update_layout(barmode="group", bargap=0.32, bargroupgap=0.08)
            plot(fig, height=310)

        def row(label, values, suffix, decimals):
            cells = "".join(
                f"<td>{number(v, decimals)}{suffix if pd.notna(v) else ''}</td>" for v in values
            )
            return f"<tr><th scope='row'>{label}</th>{cells}</tr>"

        rows = row("Consommation", totals.consommation_mwh, " MWh", 1)
        production = totals[columns[1:]].sum(axis=1, skipna=False)
        rows += row("Production totale", production, " MWh", 1)
        for m, name in SOURCES.items():
            rows += row(name, totals[m + "_mwh"], " MWh", 1)
        rows += row("Solaire / consommation", totals.ratio_solaire, " %", 2)
        st.html(f"""
            <div class="scroll"><table class="comparison">
              <thead><tr><th>Indicateur</th><th>{escape(names[0])}</th><th>{escape(names[1])}</th></tr></thead>
              <tbody>{rows}</tbody>
            </table></div>""")
        if totals.ratio_solaire.isna().any():
            st.caption(
                "— Valeur indisponible en cas de données incomplètes ou de division par zéro."
            )
