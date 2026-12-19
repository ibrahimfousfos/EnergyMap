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
YEAR_COLORS = (*REGION_COLORS, "#df833a", "#7853aa", "#bd4860", "#359cb7", "#96802c")
YEAR_INDICATORS = {
    "consommation": "Consommation",
    "production": "Production totale",
    **SOURCES,
    "ratio_solaire": "Solaire / consommation",
}
MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)
MONTH_SHORT = (
    "Janv.",
    "Févr.",
    "Mars",
    "Avr.",
    "Mai",
    "Juin",
    "Juil.",
    "Août",
    "Sept.",
    "Oct.",
    "Nov.",
    "Déc.",
)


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


def plot(fig, height=315, tickformat=",.0f", rangemode="tozero"):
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
            rangemode=rangemode,
            separatethousands=True,
            zeroline=False,
            ticklabelstandoff=4,
            automargin=True,
            tickformat=tickformat,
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
    if not ticks:
        ticks = data.horaire.iloc[:: max(1, len(data) // 5)].tolist()
    fig.update_xaxes(
        type="category", tickmode="array", tickvals=ticks, ticktext=ticks, fixedrange=True
    )
    fig.update_yaxes(fixedrange=True)


def mix_chart(totals):
    production = totals.production
    amounts = totals[list(SOURCES)].sort_values(ascending=False)
    if pd.notna(production) and production > 0 and amounts.min() >= 0:
        shares = amounts / production * 100
        main = amounts.index[0]
        fig = go.Figure(
            go.Pie(
                labels=[SOURCES[key] for key in amounts.index],
                values=amounts / 1000,
                marker=dict(
                    colors=[COLORS[key] for key in amounts.index],
                    line=dict(color="white", width=1.5),
                ),
                hole=0.73,
                sort=False,
                direction="clockwise",
                textinfo="none",
                hovertemplate="%{label} · %{value:,.2f} GWh<extra></extra>",
            )
        )
        fig.add_annotation(
            text=f"<b>{number(shares[main], 1)} %</b><br>{SOURCES[main]}",
            font=dict(size=15, color="#123947"),
            showarrow=False,
        )
        fig.update_layout(
            height=174,
            margin=dict(t=2, b=2, l=0, r=0),
            showlegend=False,
            paper_bgcolor="white",
            separators=", ",
        )
        st.plotly_chart(fig, theme=None, width="stretch", config={"displayModeBar": False})
    else:
        shares = pd.Series(index=amounts.index, dtype=float)
        st.caption("Parts indisponibles pour ce mix de production.")
    rows = []
    for key, amount in amounts.items():
        rows.append(f"""<tr>
            <th scope="row"><i style="background:{COLORS[key]}"></i>{SOURCES[key]}</th>
            <td>{number(amount / 1000, 2)}</td><td>{number(shares[key], 1)}</td></tr>""")
    st.html(f"""<table class="mix"><thead><tr>
        <th>Filière</th><th>GWh</th><th>Part (%)</th>
        </tr></thead><tbody>{"".join(rows)}</tbody></table>""")


def daily_means(data):
    """Conserver les lacunes par indicateur, même quand la moyenne est journalière."""
    columns = [key for key in (*MEASURES, "production") if key in data]
    groups = data.groupby(data.instant.dt.strftime("%d/%m"))[columns]
    means = groups.mean().where(groups.count().eq(groups.size(), axis=0))
    return means.rename_axis("horaire").reset_index()


def national_view(data, totals, partial=False, monthly=False):
    demand = data["consommation"]
    peak = data.loc[demand.idxmax()] if demand.notna().all() else None
    if monthly:
        data = daily_means(data)
    if pd.isna(totals.production) or pd.isna(totals.consommation):
        st.caption("Bilan national par série. Un tiret indique un total incomplet.")
        with st.container(key="national_metrics"):
            consumption, supply = st.columns(2)
            with consumption:
                card("Consommation", number(totals.consommation / 1000, 2), "GWh")
            with supply:
                card("Production totale", number(totals.production / 1000, 2), "GWh")
    left, right = st.columns([1.55, 1])
    with left, st.container(border=True, key="national_power"):
        st.subheader(
            "Puissance moyenne par jour · MW" if monthly else "Puissance par demi-heure · MW"
        )
        fig = go.Figure()
        for field, name, color in zip(
            ("consommation", "production"),
            ("Consommation", "Production"),
            REGION_COLORS,
            strict=True,
        ):
            fig.add_scatter(
                name=name,
                x=data.horaire,
                y=data[field],
                mode="lines" if len(data) > 1 else "markers",
                line=dict(width=3, color=color),
                marker=dict(size=8),
                hovertemplate="%{y:,.1f} MW<extra></extra>",
                connectgaps=False,
            )
        if peak is not None and not monthly:
            fig.add_scatter(
                x=[peak.horaire],
                y=[peak.consommation],
                mode="markers",
                marker=dict(size=12, color=REGION_COLORS[0], line=dict(color="white", width=2)),
                showlegend=False,
                hoverinfo="skip",
            )
        _time_axis(fig, data)
        plot(fig, height=385, rangemode="normal")
        maximum = f"{number(peak.consommation, 1)} MW · {peak.horaire}" if peak is not None else "—"
        solar = number(totals.ratio_solaire, 2)
        st.caption(
            f"{'Pointe observée' if partial else 'Pointe de consommation'} · {maximum}  "
            f" |  Solaire / consommation · {solar}{' %' if solar != '—' else ''}"
        )
    with right, st.container(border=True, key="national_mix"):
        st.subheader("Mix de production")
        mix_chart(totals)


def region_view(data, totals, partial=False, monthly=False):
    complete = data["consommation"].notna().all()
    peak = data.loc[data["consommation"].idxmax()] if complete else None
    production = totals[[m + "_mwh" for m in SOURCES]].sum(skipna=False)
    if monthly:
        data = daily_means(data)
    if totals.complets < totals.attendus:
        st.caption("Un tiret indique une série incomplète sur la période ou un ratio indisponible.")
    cells = st.columns(4)
    with cells[0]:
        card("Consommation", number(totals.consommation_mwh, 1), "MWh")
    with cells[1]:
        card(
            "Pointe observée" if partial else "Pointe de consommation",
            number(peak.consommation, int(peak.consommation % 1 != 0)) if complete else "—",
            "MW",
            peak.horaire if complete else "",
        )
    with cells[2]:
        card("Production totale", number(production, 1), "MWh")
    with cells[3]:
        card("Solaire / consommation", number(totals.ratio_solaire, 2), "%")

    left, right = st.columns(2)
    with left, st.container(border=True, key="chart_demand"):
        st.subheader("Consommation moyenne par jour · MW" if monthly else "Consommation · MW")
        fig = go.Figure(
            go.Scatter(
                x=data["horaire"],
                y=data["consommation"],
                mode="lines" if len(data) > 1 else "markers",
                name="Consommation",
                line=dict(width=3, color="#0b837c"),
                fill="tozeroy",
                fillcolor="rgba(39,178,154,.10)",
                hovertemplate="%{y:,.1f} MW<extra></extra>",
                showlegend=False,
            )
        )
        if complete and not monthly:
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
        if monthly:
            st.caption(
                "Moyennes journalières sur les créneaux écoulés. La pointe est mesurée par demi-heure."
            )
        elif complete:
            st.caption("Le point indique la première demi-heure où la consommation est maximale.")
        else:
            st.caption("Pointe indisponible car la courbe de consommation est incomplète.")
    with right, st.container(border=True, key="chart_sources"):
        st.subheader(
            "Production moyenne par jour · MW" if monthly else "Production par filière · MW"
        )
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


def signed(value):
    return ("+" if value > 0 else "") + number(value, 2)


def year_table(values, colors, ratio, partials):
    first = values.index[0]
    reference = values.iloc[0]
    unit = "%" if ratio else "MWh"
    difference = "points" if ratio else "MWh"
    headers = f"<th>Année</th><th>Valeur ({unit})</th>"
    if partials:
        headers += "<th>Couverture</th>"
    show_gaps = pd.notna(reference) and values.count() > 1
    if show_gaps:
        headers += f"<th>Écart avec {first} ({difference})</th>"
        if not ratio:
            headers += "<th>Variation (%)</th>"
    rows = []
    for year, value in values.items():
        observed = partials.get(year)
        cells = f"<td>{number(observed.value if observed else value, 2)}</td>"
        if partials:
            coverage = "100 %" if pd.notna(value) else "—"
            if observed:
                coverage = f"{number(100 * observed.observed / observed.expected, 2)} %"
            cells += f"<td>{coverage}</td>"
        if show_gaps:
            delta = value - reference if year != first else float("nan")
            cells += f"<td>{signed(delta)}</td>"
            if not ratio:
                percent = 100 * delta / reference if reference > 0 else float("nan")
                cells += f"<td>{signed(percent)}</td>"
        rows.append(
            f'<tr><th scope="row"><i style="background:{colors[year]}"></i>{year}</th>{cells}</tr>'
        )
    st.html(f"""<div class="scroll"><table class="year_table">
        <thead><tr>{headers}</tr></thead>
        <tbody>{"".join(rows)}</tbody></table></div>""")


def yearly_view(profiles, values, months, month, indicator, partials):
    ratio = indicator == "ratio_solaire"
    label = YEAR_INDICATORS[indicator]
    colors = {year: YEAR_COLORS[i % len(YEAR_COLORS)] for i, year in enumerate(values.index)}
    unit, scale = ("%", 1) if ratio else ("GWh", 1000)
    displayed = profiles.copy()
    notes = pd.DataFrame("", index=profiles.index, columns=profiles.columns)
    for (year, m), part in partials.items():
        displayed.at[year, m] = part.value
        notes.at[year, m] = f" · {number(part.observed)}/{number(part.expected)} demi-heures"
    hover = "%{y:,.2f} " + unit + "%{customdata}<extra></extra>"
    if month:
        label = f"{label} en {MONTHS[month - 1]}"
    with st.container(border=True, key="chart_years"):
        if partials and not month:
            st.html(f"""<div class="profile-heading">
                <h3>{escape(label)} · {unit}</h3>
                <span>Mois partiel · au plus 1 h manquante</span>
            </div>""")
        else:
            st.subheader(f"{label} · {unit}")
        if (month and displayed[month].isna().all()) or displayed.isna().all().all():
            st.info("Données insuffisantes pour cet indicateur sur la période choisie.")
            return
        fig = go.Figure()
        if month:
            fig.add_bar(
                x=[str(year) for year in values.index],
                y=displayed[month] / scale,
                customdata=notes[month],
                marker_color=list(colors.values()),
                width=0.46,
                hovertemplate=hover,
            )
        else:
            for i, (year, row) in enumerate(displayed.iterrows()):
                partial = notes.loc[year].ne("")
                fig.add_scatter(
                    x=MONTH_SHORT,
                    y=row / scale,
                    name=str(year),
                    mode="lines+markers",
                    line=dict(
                        color=colors[year],
                        width=2.6,
                        dash="solid" if i < len(YEAR_COLORS) else "dash",
                    ),
                    marker=dict(
                        opacity=1,
                        size=[9 if flag else 5 for flag in partial],
                        color=["white" if flag else colors[year] for flag in partial],
                        line=dict(color=colors[year], width=2),
                    ),
                    connectgaps=False,
                    customdata=notes.loc[year],
                    hovertemplate=hover,
                )
        fig.update_xaxes(type="category", fixedrange=True)
        fig.update_yaxes(fixedrange=True)
        plot(
            fig,
            height=280,
            tickformat=",.2f" if ratio else ",.0f",
            rangemode="tozero" if month else "normal",
        )
        if partials and month:
            st.caption(
                "Les valeurs partielles couvrent les demi-heures mesurées et sont exclues des écarts."
            )
        if not months:
            st.info(
                "Aucun mois complet commun à toutes les années. Choisissez un mois ou d’autres années."
            )
            return
        if not month:
            included = ", ".join(MONTHS[m - 1] for m in months)
            if len(months) == 1:
                st.caption(f"Bilan sur le seul mois complet en commun ({included}).")
            else:
                st.caption(f"Bilan sur {len(months)} mois complets en commun ({included}).")
        year_table(values, colors, ratio, {y: p for (y, m), p in partials.items() if m == month})
