"""Lecture des écarts entre production locale et consommation, sans extrapolation."""

from datetime import timedelta
from html import escape

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from energymap.analysis_view import chart
from energymap.balance import (
    comparable_periods,
    dashboard_metrics,
    histogram,
    longest_deficit,
    observations,
    recurring_deficit,
    regional_totals,
)
from energymap.queries import series
from energymap.views import number, signed

RED = "#ce5960"
GREEN = "#119784"


def duration(hours):
    return f"{number(hours, int(hours % 1 != 0))} h"


def change(key, current, previous):
    if not previous or pd.isna(previous[key]) or pd.isna(current[key]):
        return "—"
    delta = current[key] - previous[key]
    if key in ("production", "consommation"):
        return f"{signed(100 * delta / previous[key])} %" if previous[key] > 0 else "—"
    if key == "regions":
        return f"{delta:+d}" if delta else "Stable"
    return f"{signed(delta)} pt"


def dashboard_cards(slots, day, monthly):
    values = dashboard_metrics(slots)
    prior = (day.replace(day=1) if monthly else day) - timedelta(days=1)
    previous = observations(series(prior, monthly=monthly), national=True)
    current, reference, pairs = comparable_periods(slots, previous, monthly)
    labels = {
        "couverture": ("Couverture nationale", "%", 1),
        "consommation": ("Consommation", "GWh", 2),
        "production": ("Production", "GWh", 2),
        "renouvelable": ("Part renouvelable¹", "%", 1),
        "regions": ("Régions déficitaires", "sur 12", 0),
    }
    cells = []
    for key, (label, unit, decimals) in labels.items():
        value = number(values[key], decimals)
        delta = change(key, current, reference)
        cells.append(f"""<div><span>{label}</span>
            <b>{value} <small>{unit if value != "—" else ""}</small></b>
            <span class="delta">{delta}</span></div>""")
    period = "le mois précédent" if monthly else "la veille"
    if pairs:
        basis = f"Écarts avec {period} sur {number(pairs)} demi-heures"
        basis += (
            " aux mêmes jours du mois et aux mêmes heures." if monthly else " aux mêmes heures."
        )
    else:
        basis = f"Comparaison avec {period} indisponible."
    st.html(f"""<section class="dashboard-cards">{"".join(cells)}</section>
        <div class="dashboard-key">{basis} ¹ Hydraulique, éolien et solaire dans la production.</div>""")


def balance_table(totals, regions):
    """Barres horizontales de même échelle autour d'un zéro commun aux douze régions."""
    ranked = totals.sort_values(["solde_mwh", "code"])
    limit = max(1, ranked.solde_mwh.abs().max())
    body = []
    for row in ranked.itertuples():
        side = "loss" if row.solde_mwh < 0 else "gain"
        width = 50 * abs(row.solde_mwh) / limit
        body.append(f"""<tr class="{side}">
            <th scope="row">{escape(regions[row.code])}</th>
            <td><div class="net-track"><i style="width:{width}%"></i></div></td>
            <td>{signed(row.solde_mwh / 1000)}</td>
            <td>{number(row.deficit_mwh / 1000, 2)}</td>
            <td>{duration(row.heures_deficit)}</td></tr>""")
    st.html(f"""<div class="analysis-title">
        <h3>Équilibres régionaux</h3>
        <div class="balance-key"><span>Déficit net</span><span>Excédent net</span></div>
        </div><table class="balances">
        <thead><tr><th>Région</th><th colspan="2">Solde · GWh</th>
        <th>Déficit cumulé · GWh</th><th>En déficit</th></tr></thead>
        <tbody>{"".join(body)}</tbody></table>""")


def highlights(totals, regions):
    """Distinguer le déficit en volume et les créneaux masqués par le solde de période."""
    peak = totals.sort_values(["deficit_mwh", "code"], ascending=[False, True]).iloc[0]
    net = totals.solde_mwh.sum() / 1000
    deficit = totals.deficit_mwh.sum() / 1000
    focus = peak.code
    items = [
        (
            "Solde national",
            f"<b>{signed(net)} GWh</b> sur la période. Les déficits locaux cumulés atteignent "
            f"<b>{number(deficit, 2)} GWh</b> avant compensation entre régions.",
        )
    ]
    if deficit > 0:
        items.append(
            (
                "Déficit cumulé le plus élevé",
                f"<b>{escape(regions[peak.code])}</b> · {number(peak.deficit_mwh / 1000, 2)} GWh, "
                f"soit <b>{number(100 * peak.deficit_mwh / 1000 / deficit, 1)} %</b> des déficits locaux.",
            )
        )
    else:
        items.append(
            ("Demande couverte", "Chaque région a couvert sa demande à chaque demi-heure observée.")
        )
    mixed = totals[(totals.solde_mwh >= 0) & (totals.heures_deficit > 0)]
    if not mixed.empty:
        case = mixed.sort_values(["heures_deficit", "deficit_mwh"], ascending=False).iloc[0]
        focus = case.code
        items.append(
            (
                "Ce que masque le solde",
                f"<b>{escape(regions[focus])}</b> · {signed(case.solde_mwh / 1000)} GWh sur la période, "
                f"avec <b>{duration(case.heures_deficit)}</b> de production inférieure à la demande.",
            )
        )
    elif deficit > 0:
        continuous = int(totals.couverts.eq(0).sum())
        items.append(
            (
                "Persistance du déficit",
                f"Régions en déficit à chaque demi-heure observée <b>· {continuous} sur 12</b>.",
            )
        )
    content = "".join(f"<div><span>{title}</span><p>{body}</p></div>" for title, body in items)
    st.html(f'<h3>Points d’attention</h3><div class="highlights">{content}</div>')
    return focus


def dashboard(data, regions, day, monthly, open_diagnostic):
    slots = observations(data, national=True)
    totals = regional_totals(slots)
    count, expected = totals.communs.iloc[0], totals.attendus.iloc[0]
    if not count:
        st.info(
            "Aucune demi-heure avec consommation et six filières complètes dans les 12 régions. "
            "Les indicateurs nationaux d’équilibre sont indisponibles. "
            "La fiche région permet d’étudier les territoires renseignés."
        )
        return
    if count < expected:
        st.warning(
            f"Bilan partiel sur {number(count)} des {number(expected)} demi-heures attendues. "
            "Les créneaux incomplets sont retirés pour les 12 régions."
        )
    dashboard_cards(slots, day, monthly)
    left, right = st.columns([1.85, 1])
    with left, st.container(border=True, key="balance_table"):
        balance_table(totals, regions)
    with right, st.container(border=True, key="highlights"):
        focus = highlights(totals, regions)
        code = st.selectbox(
            "Région à examiner",
            list(regions),
            format_func=regions.get,
            index=list(regions).index(focus),
            key=f"focus_{day}_{monthly}",
        )
        st.button(
            "Ouvrir le diagnostic",
            icon=":material/arrow_forward:",
            type="primary",
            on_click=open_diagnostic,
            args=(code, monthly),
            width="stretch",
        )
    st.caption(
        f"{number(count)} demi-heures communes. Solde = production − consommation. "
        "Une région est déficitaire si son solde total est négatif. "
        "Le déficit cumulé additionne uniquement les manques de production locale, demi-heure par demi-heure."
    )


def when(instant, monthly):
    label = instant.strftime("%d/%m à %H:%M" if monthly else "%H:%M")
    if (
        instant.hour == 2
        and instant.replace(fold=0).utcoffset() != instant.replace(fold=1).utcoffset()
    ):
        label += instant.strftime(" UTC%z")[:-2]
    return label


def diagnosis(slots, totals, monthly):
    """Règles de lecture déterministes sur les seules mesures valides."""
    balance = totals.solde_mwh
    if balance == 0:
        headline = "Production et consommation s’équilibrent sur la période"
    else:
        sign = "Excédent" if balance > 0 else "Déficit"
        headline = f"{sign} net de {number(abs(balance), 2)} MWh"
    below = int(totals.communs - totals.couverts)
    if not below:
        detail = "La production locale couvre la demande à chaque demi-heure observée."
    elif not totals.couverts:
        detail = (
            "La production locale reste inférieure à la demande sur tous les créneaux observés."
        )
    else:
        detail = (
            "La production locale est inférieure à la demande pendant "
            f"<b>{number(below)} demi-heure{'s' if below > 1 else ''} sur {number(totals.communs)}</b> "
            f"({number(100 - totals.part_temps, 1)} % du temps observé)."
        )
    if below:
        peak = slots.loc[slots.deficit.idxmax()]
        moment = ("le " if monthly else "à ") + when(peak.instant, monthly)
        detail += f" Le déficit maximal atteint <b>{number(peak.deficit, 1)} MW</b> {moment}."
        run = longest_deficit(slots)
        start = when(run.start, monthly)
        end = when(run.end, monthly) if monthly or run.end.hour or run.end.minute else "24:00"
        detail += f" L’épisode le plus long dure <b>{duration(run.hours)}</b> ({start} – {end})."
        if monthly and (recurrence := recurring_deficit(slots)):
            hour, count, observed = recurrence
            detail += (
                f" À <b>{hour}</b>, un déficit apparaît {count} jours sur {observed} observés."
            )
    return headline, detail


def timeline(slots, monthly):
    fig = go.Figure()
    if monthly:
        daily = slots.groupby("jour")[["deficit", "excedent"]].sum(min_count=1) * 0.5
        labels = daily.index.strftime("%d/%m")
        for key, factor, color in [("deficit", -1, RED), ("excedent", 1, GREEN)]:
            fig.add_bar(
                x=labels,
                y=factor * daily[key],
                marker_color=color,
                hovertemplate="%{x} · %{y:,.2f} MWh<extra></extra>",
            )
        fig.update_layout(barmode="relative")
        ticks = labels[:: max(1, len(labels) // 5)]
    else:
        colors = [RED if value < 0 else GREEN for value in slots.solde]
        fig.add_bar(
            x=slots.horaire,
            y=slots.solde,
            marker_color=colors,
            hovertemplate="%{x} · %{y:,.1f} MW<extra></extra>",
        )
        step = 4 if len(slots) > 24 else 2 if len(slots) > 12 else 1
        ticks = [
            label for label in slots.horaire if label.endswith(":00") and int(label[:2]) % step == 0
        ]
    fig.update_xaxes(type="category", tickvals=ticks, tickangle=0)
    fig.update_yaxes(gridcolor="#e6eef1", tickformat=",.0f", separatethousands=True)
    fig.add_hline(y=0, line_color="#547180", line_width=1)
    chart(fig, 245, dict(l=42, r=8, t=10, b=24))


def distribution(slots):
    bins, step, zeros = histogram(slots.solde)
    if bins.empty:
        st.info("Tous les créneaux observés sont à l’équilibre exact (0 MW).")
        return
    labels = []
    for low in bins.borne:
        left = "<" if low == 0 else "≤"
        labels.append(f"{number(low, 1)} {left} solde < {number(low + step, 1)} MW")
    fig = go.Figure(
        go.Bar(
            x=bins.borne + step / 2,
            y=bins.effectif,
            width=step * 0.94,
            marker_color=[RED if x < 0 else GREEN for x in bins.borne],
            text=bins.effectif,
            textposition="outside",
            textfont_color="#254c59",
            cliponaxis=False,
            customdata=labels,
            hovertemplate="%{customdata}<br>%{y} demi-heures<extra></extra>",
        )
    )
    fig.update_xaxes(
        tickformat=",.1f" if step % 1 else ",.0f",
        separatethousands=True,
        tick0=0,
        dtick=step * (2 if bins.borne.max() - bins.borne.min() >= 5 * step else 1),
    )
    fig.update_yaxes(
        gridcolor="#e6eef1", tickformat="d", dtick=1 if bins.effectif.max() < 5 else None
    )
    if bins.borne.min() < 0 <= bins.borne.max():
        fig.add_vline(x=0, line_color="#547180", line_width=1)
    chart(fig, 245, dict(l=28, r=10, t=20, b=24))
    st.caption(
        f"Nombre de demi-heures par tranche de {number(step, int(step % 1 != 0))} MW. "
        f"Équilibre exact (0 MW) compté à part · {number(zeros)}."
    )


def diagnostic_view(data, monthly):
    slots = observations(data, national=False)
    totals = regional_totals(slots).iloc[0]
    if not totals.communs:
        st.info(
            "Diagnostic indisponible. Aucune demi-heure ne réunit la consommation et les six filières de la région."
        )
        return
    if totals.communs < totals.attendus:
        st.warning(
            f"Diagnostic partiel sur {number(totals.communs)} des {number(totals.attendus)} demi-heures attendues. "
            "Les créneaux incomplets sont exclus des calculs d’équilibre."
        )
    title, detail = diagnosis(slots, totals, monthly)
    cells = [
        ("Couverture", number(totals.taux, 1), "%"),
        ("Déficit cumulé", number(totals.deficit_mwh, 2), "MWh"),
        ("Excédent cumulé", number(totals.excedent_mwh, 2), "MWh"),
        ("Temps en déficit", duration(totals.heures_deficit), ""),
    ]
    metrics = "".join(
        f"<div><span>{name}</span><b>{value} <small>{unit if value != '—' else ''}</small></b></div>"
        for name, value, unit in cells
    )
    st.html(f"""<section class="diagnosis">
        <div class="analysis-title"><h3>Diagnostic automatique</h3>
        <span>{number(totals.communs)} demi-heures observées</span></div>
        <h2>{title}</h2><p>{detail}</p>
        <div class="diagnosis-metrics">{metrics}</div></section>""")
    left, right = st.columns(2)
    with left, st.container(border=True, key="timeline"):
        st.subheader(
            "Déficit et excédent par jour · MWh" if monthly else "Solde par demi-heure · MW"
        )
        timeline(slots, monthly)
        st.html('<div class="balance-key"><span>Déficit</span><span>Excédent</span></div>')
    with right, st.container(border=True, key="histogram"):
        st.subheader("Histogramme des équilibres · MW")
        distribution(slots)
    st.caption(
        "Solde = production locale − consommation. Le déficit additionne les écarts négatifs en valeur absolue, "
        "l’excédent les écarts positifs. Ces écarts ne mesurent ni les échanges physiques ni les coupures."
    )
