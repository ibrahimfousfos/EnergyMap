"""Point d'entrée Streamlit d'EnergyMap."""

import time
from base64 import b64encode
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

from energymap.analysis import autonomy, hourly_series
from energymap.analysis_view import autonomy_view, correlation_view, heatmap_view
from energymap.balance_view import dashboard, diagnostic_view
from energymap.calendar_fr import select_day
from energymap.config import DB, next_month, paris_today
from energymap.map_view import INDICATORS, display_map
from energymap.queries import (
    compare_years,
    monthly_energy,
    national_day,
    partial_months,
    query,
    series,
    summary,
)
from energymap.sync import PARIS, get_status
from energymap.views import (
    MONTHS,
    YEAR_INDICATORS,
    compare,
    national_view,
    number,
    region_view,
    yearly_view,
)
from energymap.weather import REFRESH, weather_day
from energymap.weather_view import choose_weather_field, region_weather, weather_map

MAP, NATIONAL, REGION, COMPARE = "Carte de France", "Tableau de bord", "Fiche région", "Comparateur"
ANALYSIS = "Analyses"
DAYS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
ASSETS = Path(__file__).parent / "energymap" / "assets"
MARK = (ASSETS / "mark.svg").read_text(encoding="utf-8")
MARK_URL = "data:image/svg+xml;base64," + b64encode(MARK.encode()).decode()
SOURCE = "https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-cons-def/"
LIVE = "https://odre.opendatasoft.com/explore/dataset/eco2mix-regional-tr/"
GEO = "https://www.data.gouv.fr/datasets/contours-administratifs"


def header(q):
    with st.container(key="header"):
        brand, navigation, years = st.columns([1.1, 4, 1.1], vertical_alignment="center")
        with brand:
            st.html(f'<div class="brand"><img src="{MARK_URL}" alt="">EnergyMap</div>')
        with navigation:
            page = st.radio(
                "Navigation",
                (NATIONAL, MAP, REGION, COMPARE, ANALYSIS),
                horizontal=True,
                label_visibility="collapsed",
                key="nav",
                width="stretch",
            )
        with years:
            st.html(f'<div class="vintage">Données {q.debut.year} – {q.fin.year}</div>')
    return page


def date_label(day):
    return f"{DAYS[day.weekday()]} {day.day} {MONTHS[day.month - 1]} {day.year}"


def month_label(day):
    return f"{MONTHS[day.month - 1].capitalize()} {day.year}"


def _update_analysis_day():
    """Conserver le jour choisi si possible lors du passage au bilan quotidien."""
    month = st.session_state.analysis_month
    requested = month + timedelta(days=st.session_state.day.day - 1)
    st.session_state.day = min(
        requested, next_month(month) - timedelta(days=1), st.session_state.today
    )


def select_month(key, on_change=None):
    month = st.session_state.first_day.replace(day=1)
    months = []
    while month <= st.session_state.today:
        months.append(month)
        month = next_month(month)
    return st.selectbox(
        "Mois",
        months,
        index=months.index(st.session_state.day.replace(day=1)),
        format_func=month_label,
        key=key,
        on_change=on_change,
    )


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
        end = pd.Timestamp(through) + timedelta(minutes=30)
        st.caption(
            f"{source} · Mesures disponibles jusqu’au {end:%d/%m/%Y à %H:%M} (heure de Paris)."
        )
    else:
        st.caption(source)


def show_weather(day, code=None, data=None):
    with st.spinner("Chargement de la météo…"):
        weather = weather_day(day, st.session_state.today)
    if weather is None or weather.stale:
        st.session_state.weather_next = time.time() + 300
        if weather is None:
            st.info(
                "Météo indisponible pour cette date. Les données électriques restent accessibles."
            )
            return
        fetched = datetime.fromtimestamp(weather.fetched, PARIS)
        st.warning(f"Météo non actualisée. Dernier téléchargement le {fetched:%d/%m à %H:%M}.")
    elif not weather.archive:
        st.session_state.weather_next = weather.fetched + REFRESH
    if day == st.session_state.today:
        now = datetime.now(PARIS)
        weather = weather.elapsed(now)
        next_hour = (int(now.timestamp()) // 3600 + 1) * 3600
        st.session_state.weather_next = min(
            st.session_state.get("weather_next", next_hour), next_hour
        )
        if weather.hourly.empty:
            st.info("La météo du jour sera visible après la première heure complète.")
            return
    if code is None:
        weather_map(weather, st.session_state.weather_field, day)
    else:
        region_weather(weather, code, data)


def open_diagnostic(code, monthly):
    st.session_state.nav = REGION
    st.session_state.region = code
    st.session_state.period = "Mois" if monthly else "Journée"
    st.session_state.weather_first = False
    st.session_state.scroll_to_top = True


def territory_page(page, regions, q):
    code = None
    weather_mode = False
    monthly = False
    with st.container(key="filters"):
        widths = {NATIONAL: [3, 0.9, 1.2], REGION: [2.1, 1.4, 0.9, 1.15], MAP: [1.75, 1.2, 1, 1.3]}
        columns = st.columns(widths[page], vertical_alignment="bottom")
        if page != MAP:
            with columns[-2]:
                monthly = st.selectbox("Période", ["Journée", "Mois"], key="period") == "Mois"
        with columns[2 if page == MAP else -1]:
            day = select_month("analysis_month", _update_analysis_day) if monthly else select_day()
        title = "Tableau de bord" if page == NATIONAL else "Électricité par région"
        if page == MAP:
            with columns[1]:
                mode = st.radio(
                    "Vue de la carte",
                    ["Électricité", "Météo"],
                    index=int(st.session_state.get("weather_first", False)),
                    key="map_mode",
                    width="stretch",
                    horizontal=True,
                    label_visibility="collapsed",
                )
                weather_mode = mode == "Météo"
                st.session_state.weather_first = weather_mode
            with columns[-1]:
                if weather_mode:
                    title = "Météo par région"
                    choose_weather_field()
                else:
                    indicator = st.selectbox(
                        "Indicateur", list(INDICATORS), format_func=INDICATORS.get, key="indicator"
                    )
        elif page == REGION:
            with columns[1]:
                code = st.selectbox(
                    "Région",
                    list(regions),
                    format_func=regions.get,
                    index=list(regions).index(st.session_state.region),
                )
                st.session_state.region = code
                title = regions[code]
        with columns[0]:
            area = "France continentale · 12 régions" if page == NATIONAL else "Heure de Paris"
            label = month_label(day) if monthly else date_label(day)
            heading(title, f"{label} · {area}")

    if weather_mode:
        show_weather(day)
        return
    through = cutoff(day, q, monthly)
    data = series(day, code, through, monthly=monthly)
    if data.empty or not data["present"].any():
        st.info(
            f"Aucun relevé exploitable pour le {day:%d/%m/%Y}. "
            f"Dernière demi-heure disponible le {q.dernier:%d/%m/%Y à %H:%M}."
        )
        if page == REGION and not monthly:
            show_weather(day, code, data)
        return
    if not monthly and day == q.dernier.date() and day < st.session_state.today:
        st.info(
            f"En attente des relevés du {st.session_state.today:%d/%m/%Y}. "
            f"Derniers relevés disponibles le {day:%d/%m/%Y}."
        )
    source_note(data, through)
    if page == MAP and not data["complet"].all():
        st.warning(
            "Série incomplète. Les mesures manquantes et les totaux concernés sont indiqués par un tiret."
        )
    if page == MAP:
        if indicator == "couverture":
            st.caption(
                "Production des six filières divisée par la consommation de la demi-heure. À 100 %, elles sont égales."
            )
        elif indicator == "deficit":
            st.caption(
                "Déficit local en MW · consommation au-delà de la production régionale, zéro si la demande est couverte. "
                "Le total additionne ces déficits sans déduire les excédents des autres régions."
            )
        # Au dernier jour disponible, ouvrir la carte sur la dernière observation de l'indicateur.
        latest = day == q.dernier.date()
        if latest:
            valid = (
                data.complet if indicator in ("couverture", "deficit") else data[indicator].notna()
            )
            observed = data.loc[valid, "instant"]
            if not observed.empty:
                data = data[data["instant"] <= observed.max()]
        display_map(data, indicator, DB.stat().st_mtime_ns, latest=latest)
    elif page == NATIONAL:
        dashboard(data, regions, day, monthly, open_diagnostic)
        power, energy = national_day(data)
        national_view(power, energy, partial=through is not None, monthly=monthly)
    else:
        # Conserver le contexte quand on ouvre la fiche depuis la carte météo.
        weather_first = not monthly and st.session_state.get("weather_first", False)
        if weather_first:
            show_weather(day, code, data)
        diagnostic_view(data, monthly)
        region_view(
            data,
            summary(day, monthly, through).loc[code],
            partial=through is not None,
            monthly=monthly,
        )
        if not monthly and not weather_first:
            show_weather(day, code, data)


def compare_page(regions, q):
    with st.container(key="compare_header"):
        title, controls = st.columns([1, 1.1], vertical_alignment="center")
        with controls:
            mode = st.radio(
                "Comparer",
                ["Régions", "Années"],
                horizontal=True,
                key="mode",
                width="stretch",
                label_visibility="collapsed",
            )
        with title:
            heading(
                "Comparateur",
                "Deux régions sur la même période"
                if mode == "Régions"
                else "Un territoire sur plusieurs années",
            )
    if mode == "Années":
        compare_by_year(regions, q)
    else:
        compare_regions(regions, q)


def compare_regions(regions, q):
    a, b, period, calendar = st.columns([1.25, 1.25, 0.8, 1.1])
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
    with period:
        monthly = st.selectbox("Période", ["Journée", "Mois"]) == "Mois"
    with calendar:
        day = select_month("month") if monthly else select_day()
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


def compare_by_year(regions, q):
    last_closed = st.session_state.today.replace(day=1) - timedelta(days=1)
    available = list(range(q.debut.year, min(q.fin.year, last_closed.year) + 1))
    territories = {"fr": "France continentale", **regions}
    area, metric, period, selection = st.columns([1.15, 1.1, 1, 1.35])
    with area:
        code = st.selectbox("Territoire", list(territories), format_func=territories.get)
    with metric:
        indicator = st.selectbox(
            "Indicateur",
            list(YEAR_INDICATORS),
            format_func=YEAR_INDICATORS.get,
            key="year_indicator",
        )
    with period:
        month = st.selectbox(
            "Période",
            range(13),
            format_func=lambda m: MONTHS[m - 1].capitalize() if m else "Profil mensuel",
            key="year_month",
        )
    with selection:
        years = sorted(
            st.multiselect("Années à comparer", available, default=available[-3:], key="years")
        )
    if len(years) < 2:
        st.info("Sélectionnez au moins deux années pour les comparer.")
        return
    region = None if code == "fr" else code
    monthly = monthly_energy(years, region, st.session_state.today)
    profiles, values, months = compare_years(monthly, years, indicator, month or None)
    partials = partial_months(monthly, region, indicator, month)
    yearly_view(profiles, values, months, month, indicator, partials)


def analysis_page(regions, q):
    titles = {
        "Heatmap": "Consommation horaire",
        "Corrélations": "Météo et électricité",
        "Autonomie": "Autonomie électrique",
    }
    with st.container(key="analysis_filters"):
        title, tabs = st.columns([1, 1.15], vertical_alignment="center")
        with tabs:
            mode = st.radio(
                "Analyse",
                list(titles),
                horizontal=True,
                label_visibility="collapsed",
                key="analysis_mode",
                width="stretch",
            )
        controls = st.columns([1.3, 1, 1] if mode == "Heatmap" else 2)
        left, right = controls[0], controls[-1]
        if mode == "Heatmap":
            with controls[1]:
                balance = (
                    st.selectbox(
                        "Indicateur", ["Consommation", "Solde électrique"], key="heat_metric"
                    )
                    == "Solde électrique"
                )
                if balance:
                    titles[mode] = "Solde horaire"
        with left:
            monthly = True
            if mode == "Autonomie":
                monthly = (
                    st.selectbox("Période", ["Mois", "Journée"], key="coverage_period") == "Mois"
                )
            else:
                options = {"fr": "France continentale", **regions} if mode == "Heatmap" else regions
                code = st.selectbox(
                    "Territoire" if mode == "Heatmap" else "Région",
                    list(options),
                    format_func=options.get,
                    index=list(options).index(st.session_state.region),
                )
                if code != "fr":
                    st.session_state.region = code
        with right:
            day = select_month("analysis_month", _update_analysis_day) if monthly else select_day()
        with title:
            period = month_label(day) if monthly else date_label(day)
            heading(titles[mode], f"{period} · Heure de Paris")
    latest = q.dernier.to_pydatetime()
    if mode == "Autonomie":
        autonomy_view(autonomy(day, monthly, latest), regions)
        return
    hours = hourly_series(day, None if code == "fr" else code, latest)
    if hours.empty:
        st.info("Aucune heure RTE complète n’est encore disponible pour ce mois.")
    elif mode == "Heatmap":
        heatmap_view(hours, day, options[code], balance)
    else:
        correlation_view(hours, day, code, regions[code])


def footer(q):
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
        st.write(
            "Les archives priment en cas de recouvrement. Deux quarts d’heure consécutifs "
            "donnent une puissance moyenne sur 30 minutes. Chaque indicateur requiert deux "
            "valeurs renseignées. Les heures répétées en automne portent leur décalage UTC."
        )
        st.write(
            "L’énergie est la puissance moyenne (MW) multipliée par 0,5 h. Le ratio solaire "
            "est le total solaire divisé par la consommation de la même période, en pourcentage."
        )
        st.write(
            "Le diagnostic compare les six filières à la consommation par demi-heure. "
            "Le tableau de bord retient les créneaux complets des 12 régions, la fiche ceux de la seule région. "
            "La part renouvelable inclut ici l’hydraulique, le solaire et l’éolien. "
            "Les bioénergies restent dans le total produit, hors de ce sous-ensemble. "
            "Les variations excluent les heures ambiguës et les créneaux sans équivalent."
        )


@st.fragment(run_every="60s")
def freshness(latest, version, today):
    # Actualiser la barre seule si le contrôle de RTE n'a pas modifié les données.
    if (
        DB.stat().st_mtime_ns != version
        or paris_today() != today
        or time.time() >= st.session_state.get("weather_next", float("inf"))
    ):
        st.rerun()
    status = get_status()
    success = status.get("succes")
    last_sync = (
        datetime.fromisoformat(success).astimezone(PARIS).strftime("%d/%m à %H:%M")
        if success
        else "En attente"
    )
    following = status.get("prochaine")
    label = "En attente"
    if following:
        scheduled = datetime.fromisoformat(following).astimezone(PARIS)
        if scheduled.timestamp() > datetime.now(PARIS).timestamp():
            label = scheduled.strftime("%H:%M" if scheduled.date() == today else "%d/%m à %H:%M")
    end = latest + timedelta(minutes=30)
    delayed = status.get("erreurs") or label == "En attente" or not success
    st.html(f"""
        <div class="freshness {"delayed" if delayed else ""}" aria-label="Suivi des données en heure de Paris">
          <span><i></i>RTE · Dernière demi-heure <b>{latest:%d/%m} · {latest:%H:%M} – {end:%H:%M}</b></span>
          <span>Dernière synchronisation réussie <b>{last_sync}</b></span>
          <span>Prochaine vérification <b>{label}</b></span>
        </div>""")
    if status.get("erreurs"):
        st.warning(
            "Synchronisation incomplète. Affichage des dernières données disponibles. "
            + " ".join(status["erreurs"])
        )


def main():
    st.set_page_config(
        page_title="EnergyMap · Électricité régionale", page_icon=MARK, layout="wide"
    )
    st.html(ASSETS / "style.css")
    if not DB.is_file():
        st.error("Base absente. Lancez l’application avec docker compose up --build.")
        st.stop()
    version = DB.stat().st_mtime_ns
    q = query("SELECT * FROM qualite").iloc[0]
    regions = dict(
        query("SELECT code, nom FROM regions ORDER BY nom").itertuples(index=False, name=None)
    )
    st.session_state.first_day = q.debut.date()
    st.session_state.today = paris_today()
    latest = q.dernier.date()
    if "day" not in st.session_state or st.session_state.day == st.session_state.get(
        "previous_latest"
    ):
        st.session_state.day = latest
    st.session_state.previous_latest = latest
    st.session_state.setdefault("region", "11")
    st.session_state.setdefault("weather_field", "temperature_2m")
    st.session_state.pop("weather_next", None)
    if "open_region" in st.session_state:
        selected = st.session_state.pop("open_region")
        if selected in regions:
            st.session_state.nav = REGION
            st.session_state.region = selected
            st.session_state.period = "Journée"
    page = header(q)
    if st.session_state.pop("scroll_to_top", False):
        # Le bouton d'accès est en bas du tableau de bord, notamment sur mobile.
        st.html(
            "<script>document.querySelector('.st-key-header')?.scrollIntoView({block:'start'});</script>",
            unsafe_allow_javascript=True,
        )
    freshness(q.dernier, version, st.session_state.today)
    if page == COMPARE:
        compare_page(regions, q)
    elif page == ANALYSIS:
        analysis_page(regions, q)
    else:
        territory_page(page, regions, q)
    footer(q)


if __name__ == "__main__":
    main()
