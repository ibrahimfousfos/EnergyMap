"""Point d'entrée Streamlit d'EnergyMap."""

from datetime import date
from html import escape
from pathlib import Path

import streamlit as st

from energymap.calendar_fr import select_day
from energymap.config import DB
from energymap.map_view import INDICATORS, display_map
from energymap.queries import query, series, summary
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
GEO = "https://www.data.gouv.fr/datasets/contours-administratifs"


def header():
    with st.container(key="header"):
        brand, navigation, year = st.columns([1.1, 2.55, 1], vertical_alignment="center")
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
        with year:
            st.html('<div class="vintage"><i></i>Données 2025</div>')
    return page


def date_label(day):
    return f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]} {day.year}"


def heading(title, subtitle):
    st.html(f'<div class="intro"><h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>')


def warn_missing(data):
    if not data["complet"].all():
        st.warning(
            "Données incomplètes. Les créneaux manquants restent vides et les totaux "
            "concernés sont indisponibles. Les heures répétées portent leur décalage UTC."
        )


def daily_page(page, regions):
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
            title = "Électricité par région" if is_map else regions[code]
            heading(title, f"{date_label(day)}   ·   Heure de Paris")
    data = series(day, None if is_map else code)
    warn_missing(data)
    if is_map:
        display_map(data, indicator, DB.stat().st_mtime_ns)
    else:
        region_view(data, summary(day).loc[code])


def compare_page(regions):
    with st.container(key="filters"):
        title, period, calendar = st.columns([2.3, 1, 1.35], vertical_alignment="bottom")
        with period:
            mode = st.selectbox("Période", ["Journée", "Mois"])
        monthly = mode == "Mois"
        with calendar:
            if monthly:
                month = st.selectbox(
                    "Mois de 2025",
                    range(1, 13),
                    index=st.session_state.day.month - 1,
                    format_func=lambda n: MONTHS[n - 1].capitalize(),
                )
                day = date(2025, month, 1)
            else:
                day = select_day()
        with title:
            heading(
                "Comparateur",
                MONTHS[day.month - 1].capitalize() + " 2025" if monthly else date_label(day),
            )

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
    compare(summary(day, monthly).loc[[first, second]], [regions[first], regions[second]])


def footer():
    q = query("SELECT * FROM qualite").iloc[0]
    st.html(f"""
        <footer class="sources">
          <span>Source <a href="{SOURCE}" target="_blank" rel="noopener">RTE · éCO₂mix ↗</a>
          <span class="sep">/</span> <a href="{GEO}" target="_blank" rel="noopener">Contours Etalab ↗</a></span>
          <span>{q.debut:%d/%m/%Y} – {q.fin:%d/%m/%Y} &nbsp; · &nbsp; {q.regions} régions
          &nbsp; · &nbsp; {number(q.releves)} relevés chargés</span>
        </footer>""")
    with st.expander("Qualité des données et méthode"):
        st.write(
            f"Sur {number(q.releves + q.ecartes)} lignes RTE, {number(q.ecartes)} sont isolées "
            f"pour incohérence horaire. Le calendrier de Paris compte {number(q.absents)} "
            f"créneaux absents et {number(q.partiels)} relevés partiels."
        )
        st.write(
            "Le 30 mars dure 23 h. Les lignes étiquetées 02 h et 02 h 30 sont isolées si elles "
            "doublonnent 03 h et 03 h 30. Le 26 octobre dure 25 h. Les deux occurrences de 02 h "
            "sont distinguées par leur décalage UTC et les valeurs absentes ne sont pas estimées."
        )
        st.write(
            "Chaque demi-heure apporte la puissance moyenne (MW) multipliée par 0,5 h. "
            "Le ratio solaire est le total solaire divisé par la consommation sur la même période, "
            "en pourcentage. Un tiret indique une valeur indisponible. La carte conserve la même "
            "échelle pendant toute la journée. Sélectionnez une région pour ouvrir sa fiche."
        )


def main():
    st.set_page_config(
        page_title="EnergyMap · Électricité régionale", page_icon="⚡", layout="wide"
    )
    st.html(ASSETS / "style.css")
    if not DB.is_file():
        st.error("Base absente. Exécutez « bash scripts/start.sh ingest » avant de relancer.")
        st.stop()
    regions = dict(
        query("SELECT code, nom FROM regions ORDER BY nom").itertuples(index=False, name=None)
    )
    st.session_state.setdefault("day", date(2025, 6, 18))
    st.session_state.setdefault("region", "11")
    if "open_region" in st.session_state:
        selected = st.session_state.pop("open_region")
        if selected in regions:
            st.session_state.nav = PAGES[1]
            st.session_state.region = selected
    page = header()
    if page == PAGES[2]:
        compare_page(regions)
    else:
        daily_page(page, regions)
    footer()


if __name__ == "__main__":
    main()
