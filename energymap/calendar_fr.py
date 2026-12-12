"""Sélecteur de date français, avec saisie au format jj/mm/aaaa."""

from datetime import date
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).parent / "assets"
calendar = st.components.v2.component(
    "calendar_fr",
    html="""
        <label for="date">Date</label>
        <div class="field">
          <input id="date" type="text" maxlength="10" placeholder="jj/mm/aaaa" autocomplete="off">
          <button class="open" popovertarget="picker" aria-label="Ouvrir le calendrier">
            <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true">
              <rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M3 10h18"/>
            </svg>
          </button>
        </div>
        <div id="picker" popover>
          <div class="months">
            <button id="prev" aria-label="Mois précédent">‹</button>
            <select id="mois" aria-label="Mois"></select>
            <select id="annee" aria-label="Année"></select>
            <button id="next" aria-label="Mois suivant">›</button>
          </div>
          <div class="week"><b>Lu</b><b>Ma</b><b>Me</b><b>Je</b><b>Ve</b><b>Sa</b><b>Di</b></div>
          <div class="days"></div>
          <button class="today">Aujourd’hui</button>
        </div>
    """,
    css=(ASSETS / "calendar.css").read_text(encoding="utf-8"),
    js=(ASSETS / "calendar.js").read_text(encoding="utf-8"),
)


def _save_date():
    # Le rappel est exécuté avant le rendu des autres filtres de la page.
    try:
        selected = date.fromisoformat(st.session_state["calendar"]["selected"])
    except (TypeError, ValueError):
        return
    if st.session_state.first_day <= selected <= st.session_state.today:
        st.session_state.day = selected


def select_day():
    calendar(
        key="calendar",
        data={
            "date": st.session_state.day.isoformat(),
            "min": st.session_state.first_day.isoformat(),
            "max": st.session_state.today.isoformat(),
        },
        on_selected_change=_save_date,
    )
    return st.session_state.day
