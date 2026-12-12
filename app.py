"""Point d'entrée Streamlit d'EnergyMap."""

from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from energymap.calendar_fr import select_day
from energymap.config import DB, next_month, paris_today
from energymap.map_view import INDICATORS, display_map
from energymap.queries import query, series, summary
from energymap.sync import STATUS, get_status
from energymap.views import compare, number, region_view

PAGES = ("Carte de France", "Fiche région", "Comparateur")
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
DAYS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
ASSETS = Path(__file__).parent / "energymap" / "assets"
SOURCE = "https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-cons-def/"
LIVE = "https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/"
GEO = "https://www.data.gouv.fr/datasets/contours-administratifs"


def header(q):
    with st.container(key="header"):
        brand, navigation, years = st.columns([1.1, 2.55, 1], vertical_alignment="center")
        with brand:
            st.html('<div class="brand">EnergyMap</div>')
        with navigation:
            page = st.radio(
                "Navigation",
                PAGES,
                horizontal=True,
                label_visibility="collapsed",
                key="nav",
                width="stretch",
            )
        with years:
            st.html(f'<div class="vintage"><i></i>{q.debut.year} – {q.fin.year}</div>')
    return page


def date_label(day):
    return f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]} {day.year}"


def month_label(day):
    return f"{MONTHS[day.month - 1].capitalize()} {day.year}"


def heading(title, subtitle):
    st.html(f'<div class="intro"><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>')


def cutoff(day, q, monthly=False):
    """Le cumul du jour/mois en cours s'arrête à la dernière demi-heure reçue."""
    today = st.session_state.today
    period = day.replace(day=1) if monthly else day
    if period == (today.replace(day=1) if monthly else today):
        return q.dernier.to_pydatetime()
    return None


def source_note(data, through):
    names = data["nature"].dropna().unique()
    if not len(names):
        return
    source = " et ".join(sorted(names)).replace("Données temps réel", "Données provisoires RTE")
    if through:
        end = pd.Timestamp(through) + pd.Timedelta(minutes=30)
        st.caption(
            f"{source} · Mesures disponibles jusqu’au {end:%d/%m/%Y à %H:%M} (heure de Paris)."
        )
    else:
        st.caption(source)


def daily_page(page, regions, q):
    is_map = page == PAGES[0]
    with st.container(key="filters"):
        title_col, date_col, filter_col = st.columns([2.3, 1, 1.35], vertical_alignment="bottom")
        with date_col:
            day = select_day()
        with filter_col:
            if is_map:
                indicator = st.selectbox(
                    "Indicateur", list(INDICATORS), format_func=INDICATORS.get, key="indicator"
                )
            else:
                code = st.selectbox(
                    "Région",
                    list(regions),
                    format_func=regions.get,
                    index=list(regions).index(st.session_state.region),
                )
                st.session_state.region = code
        with title_col:
            heading(
                "Électricité par région" if is_map else regions[code],
                f"{date_label(day)}   ·   Heure de Paris",
            )

    through = cutoff(day, q)
    data = series(day, None if is_map else code, through)
    if data.empty or not data["present"].any():
        st.info(
            f"Aucun relevé exploitable pour le {day:%d/%m/%Y}. "
            f"Dernière demi-heure disponible le {q.dernier:%d/%m/%Y à %H:%M}."
        )
        return
    if day == q.dernier.date() and day < st.session_state.today:
        st.info(
            f"En attente des relevés du {st.session_state.today:%d/%m/%Y}. "
            f"Derniers relevés disponibles le {day:%d/%m/%Y}."
        )
    source_note(data, through)
    if not data["complet"].all():
        st.warning(
            "Série incomplète. Les mesures manquantes et les totaux concernés sont indiqués par un tiret."
        )
    if is_map:
        # Au dernier jour disponible, ouvrir la carte sur la dernière observation de l'indicateur.
        latest = day == q.dernier.date()
        if latest:
            observed = data.loc[data[indicator].notna(), "instant"]
            if not observed.empty:
                data = data[data["instant"] <= observed.max()]
        display_map(data, indicator, DB.stat().st_mtime_ns, latest=latest)
    else:
        region_view(data, summary(day, through=through).loc[code], partial=through is not None)


def compare_page(regions, q):
    with st.container(key="filters"):
        title, period, calendar = st.columns([2.3, 1, 1.35], vertical_alignment="bottom")
        with period:
            monthly = st.selectbox("Période", ["Journée", "Mois"]) == "Mois"
        with calendar:
            if monthly:
                first_month = st.session_state.first_day.replace(day=1)
                months = []
                while first_month <= st.session_state.today:
                    months.append(first_month)
                    first_month = next_month(first_month)
                day = st.selectbox(
                    "Mois",
                    months,
                    index=months.index(st.session_state.day.replace(day=1)),
                    format_func=month_label,
                    key="month",
                )
            else:
                day = select_day()
        with title:
            heading("Comparateur", month_label(day) if monthly else date_label(day))

    a, b = st.columns(2)
    with a:
        first = st.selectbox(
            "Première région",
            list(regions),
            format_func=regions.get,
            index=list(regions).index(st.session_state.region),
            key="first",
        )
    with b:
        others = [code for code in regions if code != first]
        second = st.selectbox(
            "Deuxième région",
            others,
            format_func=regions.get,
            index=others.index("84") if "84" in others else 0,
            key="second",
        )
    through = cutoff(day, q, monthly)
    totals = summary(day, monthly, through)
    if totals.empty or not totals["recus"].any():
        st.info("Aucune donnée publiée pour cette période.")
        return
    start = day.replace(day=1) if monthly else day
    stop = next_month(day) if monthly else day + timedelta(days=1)
    kinds = query(
        "SELECT DISTINCT nature FROM demi_heures WHERE present AND jour >= ? AND jour < ?",
        start,
        stop,
    )
    source_note(kinds, through)
    compare(totals.loc[[first, second]], [regions[first], regions[second]])


def footer(q, status):
    st.html(f"""
        <footer class="sources">
          <span>RTE · éCO₂mix <a href="{SOURCE}" target="_blank" rel="noopener">Archives ↗</a>
          <a href="{LIVE}" target="_blank" rel="noopener">Temps réel ↗</a>
          <span class="sep">/</span><a href="{GEO}" target="_blank" rel="noopener">Contours Etalab ↗</a></span>
          <span>{q.debut:%d/%m/%Y} – {q.fin:%d/%m/%Y} &nbsp; · &nbsp; {q.regions} régions
          &nbsp; · &nbsp; {number(q.releves)} relevés chargés</span>
        </footer>""")
    with st.expander("Qualité des données et méthode"):
        st.write(
            f"{number(q.releves - q.provisoires)} demi-heures régionales issues des archives, "
            f"{number(q.provisoires)} issues du flux provisoire. "
            f"{number(q.ecartes)} lignes ont été isolées pour incohérence d’heure locale. "
            f"{number(q.absents)} créneaux sont absents jusqu’au dernier relevé et "
            f"{number(q.partiels)} relevés contiennent une mesure manquante."
        )
        if pd.notna(q.dernier_quart):
            st.write(f"Dernier quart d’heure RTE renseigné le {q.dernier_quart:%d/%m/%Y à %H:%M}.")
        if status.get("succes"):
            st.write(
                f"Dernière synchronisation réussie le {datetime.fromisoformat(status['succes']):%d/%m/%Y à %H:%M}."
            )
        st.write(
            "Les archives priment en cas de recouvrement. Deux quarts d’heure consécutifs "
            "donnent une puissance moyenne sur 30 minutes. Chaque indicateur requiert deux "
            "valeurs renseignées. Les heures répétées en automne portent leur décalage UTC."
        )
        st.write(
            "L’énergie est la puissance moyenne (MW) multipliée par 0,5 h. Le ratio solaire "
            "est le total solaire divisé par la consommation de la même période, en pourcentage."
        )


@st.fragment(run_every="60s")
def check_updates():
    version = (
        DB.stat().st_mtime_ns,
        STATUS.stat().st_mtime_ns if STATUS.exists() else 0,
        paris_today(),
    )
    if st.session_state.get("snapshot", version) != version:
        st.session_state.snapshot = version
        st.rerun()
    st.session_state.snapshot = version


def main():
    st.set_page_config(
        page_title="EnergyMap · Électricité régionale", page_icon="⚡", layout="wide"
    )
    st.html(ASSETS / "style.css")
    if not DB.is_file():
        st.error("Base absente. Lancez l’application avec docker compose up --build.")
        st.stop()
    check_updates()
    q = query("SELECT * FROM qualite").iloc[0]
    regions = dict(
        query("SELECT code, nom FROM regions ORDER BY nom").itertuples(index=False, name=None)
    )
    status = get_status()
    st.session_state.first_day = q.debut.date()
    st.session_state.today = paris_today()
    latest = q.dernier.date()
    if "day" not in st.session_state or st.session_state.day == st.session_state.get(
        "previous_latest"
    ):
        st.session_state.day = latest
    st.session_state.previous_latest = latest
    st.session_state.setdefault("region", "11")
    if "open_region" in st.session_state:
        selected = st.session_state.pop("open_region")
        if selected in regions:
            st.session_state.nav = PAGES[1]
            st.session_state.region = selected
    page = header(q)
    if status.get("erreurs"):
        st.warning(
            "Synchronisation incomplète. Affichage des dernières données disponibles. "
            + " ".join(status["erreurs"])
        )
    if page == PAGES[2]:
        compare_page(regions, q)
    else:
        daily_page(page, regions, q)
    footer(q, status)


if __name__ == "__main__":
    main()
