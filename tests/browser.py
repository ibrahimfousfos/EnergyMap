"""Parcours facultatif dans un vrai navigateur contre l'application démarrée."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import Page, expect, sync_playwright


def check_map(page: Page):
    page.locator("footer").wait_for()
    expect(page.locator(".brand img")).to_be_visible()
    page.evaluate("document.fonts.ready")
    for family in ("IBM Plex Sans", "Source Serif Four"):
        assert page.evaluate(
            """name => Array.from(document.fonts).some(font =>
                font.family === name && font.status === 'loaded')""",
            family,
        ), f"Police non chargée : {family}"
    expect(page.locator(".freshness b")).to_have_count(3)
    expect(page.locator(".freshness")).to_contain_text("Prochaine vérification")
    expect(page.locator("h1")).to_have_text("Tableau de bord")
    page.get_by_text("Carte de France", exact=True).click()
    expect(page.locator("#france path")).to_have_count(12)
    expect(page.locator("#list .row")).to_have_count(12)
    slider = page.locator("#hour")
    expect(slider).to_have_value(slider.get_attribute("max"))
    page.get_by_role("button", name="Ouvrir le calendrier").click()
    page.locator("#annee").select_option("2013")
    page.locator("#mois").select_option("0")
    page.get_by_role("button", name="1 janvier 2013", exact=True).click()
    expect(page.locator("h1 + p")).to_contain_text("1 janvier 2013")
    expect(slider).to_have_attribute("max", "47")
    page.get_by_role("button", name="Ouvrir le calendrier").click()
    page.get_by_role("button", name="Aujourd’hui").click()
    expect(page.locator("#date")).to_have_value(
        datetime.now(ZoneInfo("Europe/Paris")).strftime("%d/%m/%Y")
    )
    page.locator("#date").fill("18/06/2025")
    page.locator("#date").press("Enter")
    expect(page.locator("h1 + p")).to_contain_text("18 juin 2025")
    expect(page.locator("#france")).to_have_attribute(
        "aria-label", "Consommation des douze régions le 18/06/2025"
    )
    expect(slider).to_have_attribute("max", "47")
    scale = page.locator("#max").inner_text()
    play = page.locator("#play")
    time = page.locator("#time")
    expect(time).to_have_text("14:00")
    # Lire la première image dans le même tour du navigateur que le clic.
    first_frame = play.evaluate("""button => {
        button.click();
        return button.getRootNode().querySelector("#time").textContent;
    }""")
    assert first_frame == "00:00"
    expect(time).not_to_have_text("00:00")
    play.click()
    expect(play).to_have_text("Reprendre")
    play.click()
    expect(play).to_have_text("Rejouer la journée", timeout=35000)
    expect(time).to_have_text("23:30")
    expect(page.locator("#max")).to_have_text(scale)

    slider.press("Home")
    expect(time).to_have_text("00:00")
    page.locator('[data-testid="stSelectbox"] [data-baseweb="select"]').click()
    page.get_by_role("option", name="Solaire / consommation", exact=True).click()
    expect(page.locator("#title")).to_have_text("Solaire / consommation")
    expect(page.locator("#max")).to_contain_text("%")

    page.get_by_role("button", name="Ouvrir le calendrier").click()
    page.locator("#picker #mois").select_option("9")
    page.get_by_role("button", name="26 octobre 2025", exact=True).click()
    expect(slider).to_have_attribute("max", "49")
    slider.press("Home")
    for _ in range(4):
        slider.press("ArrowRight")
    expect(time).to_have_text("02:00 UTC+02")
    expect(page.locator("#total")).to_have_text("—")
    slider.press("ArrowRight")
    slider.press("ArrowRight")
    expect(time).to_have_text("02:00 UTC+01")
    expect(page.locator("#total")).to_have_text("0,0")
    page.locator("#date").fill("30/03/2025")
    page.locator("#date").press("Enter")
    expect(slider).to_have_attribute("max", "45")


def check_regions(page: Page):
    page.locator("#date").fill("18/06/2025")
    page.locator("#date").press("Enter")
    expect(page.locator("#hour")).to_have_attribute("max", "47")
    page.locator("#france path[data-code='11']").click()
    expect(page.locator("h1")).to_have_text("Île-de-France")
    expect(page.locator(".st-key-chart_demand .js-plotly-plot")).to_be_visible()
    expect(page.locator(".st-key-chart_sources .js-plotly-plot")).to_be_visible()
    expect(page.locator(".metric").nth(1)).to_contain_text("13:00")
    page.get_by_text("Comparateur", exact=True).click()
    table = page.locator(".comparison")
    expect(table).to_contain_text("162 603,0 MWh")
    expect(table).to_contain_text("1,62 %")
    page.get_by_text("Journée", exact=True).click()
    page.get_by_role("option", name="Mois", exact=True).click()
    expect(table).to_contain_text("4 596 869,0 MWh")
    expect(table).to_contain_text("1,25 %")
    month = page.locator(".st-key-month").get_by_role("combobox")
    month.click()
    month.fill("Octobre 2025")
    page.get_by_role("option", name="Octobre 2025", exact=True).click()
    expect(
        page.locator('[data-testid="stAlert"]').filter(has_text="Données incomplètes")
    ).to_be_visible()
    expect(table).to_contain_text("—")


def check_years(page: Page):
    page.get_by_text("Années", exact=True).click()
    expect(page.locator(".year_table tbody tr")).to_have_count(3)
    selection = page.locator(".st-key-years")
    selection.get_by_role("button", name="Clear all").click()
    expect(page.locator(".year_table")).to_have_count(0)
    picker = selection.get_by_role("combobox")
    for year in ("2024", "2025"):
        picker.fill(year)
        page.get_by_role("option", name=year, exact=True).click()
    picker.press("Escape")
    expect(page.locator(".year_table tbody tr")).to_have_count(2)
    expect(page.get_by_text("Bilan sur 11 mois complets", exact=False)).to_be_visible()
    expect(page.get_by_text("Mois partiel", exact=False)).to_be_visible()
    expect(page.locator(".st-key-chart_years .scatterlayer .trace .point")).to_have_count(24)
    area = page.get_by_role("combobox", name="Selected France continentale. Territoire")
    area.fill("Île-de-France")
    page.get_by_role("option", name="Île-de-France", exact=True).click()
    page.locator('.st-key-year_month [data-baseweb="select"]').click()
    page.get_by_role("option", name="Juin", exact=True).click()
    table = page.locator(".year_table").first
    expect(table).to_contain_text("4 596 869,00")
    expect(table).to_contain_text("+235 904,50")
    expect(table).to_contain_text("+5,41")
    page.locator(".st-key-year_indicator input").fill("Solaire /")
    page.get_by_role("option", name="Solaire / consommation", exact=True).click()
    expect(table).to_contain_text("Écart avec 2024 (points)")
    expect(table).to_contain_text("+0,23")
    page.locator(".st-key-year_month input").fill("Octobre")
    page.get_by_role("option", name="Octobre", exact=True).click()
    expect(table).to_contain_text("Couverture")
    expect(table).to_contain_text("99,87 %")
    expect(table).not_to_contain_text("Écart avec")


def check_national(page: Page):
    page.locator(".st-key-nav").get_by_text("Tableau de bord", exact=True).click()
    expect(page.locator("h1")).to_have_text("Tableau de bord")
    expect(page.locator("#date")).to_have_value("18/06/2025")
    expect(page.locator(".mix tbody tr")).to_have_count(6)
    expect(page.locator(".js-plotly-plot")).to_have_count(2)
    for label in ["126,6 %", "1 109,33", "1 403,89", "27,4 %", "6 sur 12", "+1,91 %"]:
        expect(page.locator(".dashboard-cards")).to_contain_text(label)
    expect(page.locator(".balances tbody tr")).to_have_count(12)
    expect(page.locator(".highlights")).to_contain_text("Hauts-de-France")
    expect(page.locator(".st-key-national_power")).to_contain_text("13:00")
    expect(page.locator(".st-key-national_power")).to_contain_text("15,60")
    page.locator("#date").fill("26/10/2025")
    page.locator("#date").press("Enter")
    expect(page.get_by_text("Bilan partiel sur 48 des 50", exact=False)).to_be_visible()
    expect(page.locator(".dashboard-key")).to_contain_text("46 demi-heures")
    expect(page.locator(".metric").first).to_contain_text("—")
    expect(page.locator(".mix")).to_contain_text("—")


def check_weather(page: Page):
    page.get_by_text("Carte de France", exact=True).click()
    page.get_by_text("Météo", exact=True).click()
    expect(page.locator("#scope")).to_have_text("Moyenne des 12 villes")
    expect(page.locator("#hour")).to_have_attribute("max", "24")
    page.locator("#hour").press("Home")
    page.locator("#hour").press("ArrowRight")
    for offset in ("+02", "+01"):
        page.locator("#hour").press("ArrowRight")
        expect(page.locator("#time")).to_have_text(f"02:00 UTC{offset}")
    page.locator("#date").fill("18/06/2025")
    page.locator("#date").press("Enter")
    expect(page.locator("#hour")).to_have_attribute("max", "23")
    expect(page.locator(".weather-meta")).to_contain_text("ERA5")
    expect(page.locator("#list .row")).to_have_count(12)
    paris = page.locator('#france path[data-code="11"]')
    expect(paris).to_have_attribute("aria-label", "Paris (Île-de-France) · 27,9 °C")
    page.locator(".st-key-map_metric input").fill("Rayonnement")
    page.get_by_role("option", name="Rayonnement solaire", exact=True).click()
    expect(page.locator("#max")).to_contain_text("W/m²")
    expect(paris).to_have_attribute("aria-label", "Paris (Île-de-France) · 869 W/m²")
    paris.click()
    panel = page.locator(".st-key-weather_panel")
    expect(panel).to_contain_text("Météo à Paris")
    expect(panel).to_contain_text("Solaire · MW")
    expect(panel.locator(".js-plotly-plot")).to_be_visible()
    for metric, pair in [
        ("Vent", "Éolien"),
        ("Température", "Consommation"),
        ("Précipitations", "Consommation"),
    ]:
        panel.locator("label").filter(has_text=metric).click()
        expect(panel).to_contain_text(f"{pair} · MW")
    expect(panel).to_contain_text("Précipitations à Paris · mm")
    expect(panel).to_contain_text("0,00 mm")
    page.locator("#date").fill("26/10/2025")
    page.locator("#date").press("Enter")
    expect(panel).to_contain_text("2,10 mm")
    expect(panel.locator("label:has(input:checked)")).to_contain_text("Précipitations")
    expect(panel.locator(".barlayer")).to_be_visible()
    page.get_by_text("Carte de France", exact=True).click()
    expect(page.locator("#title")).to_have_text("Précipitations")


def check_analyses(page: Page):
    page.get_by_text("Analyses", exact=True).click()
    expect(page.locator(".heat-info")).to_contain_text("744 / 745")
    expect(page.locator(".st-key-heat_panel .heatmaplayer image")).to_have_count(2)
    page.locator(".st-key-analysis_month input").fill("Juin 2025")
    page.get_by_role("option", name="Juin 2025", exact=True).click()
    expect(page.locator(".heat-info")).to_contain_text("720 / 720")
    expect(page.locator(".heat-info")).to_contain_text("8 492,5 MW")
    if os.getenv("ENERGYMAP_TEST_WEATHER"):
        page.get_by_text("Corrélations", exact=True).click()
        expect(page.locator(".pair-key")).to_contain_text("720 / 720")
        solar = page.locator(".st-key-pair_metric label").filter(has_text="Rayonnement")
        expect(solar).to_contain_text("+0,93")
        solar.click()
        expect(page.locator(".st-key-correlation_panel")).to_contain_text("Solaire (MW)")
        expect(page.locator(".st-key-correlation_panel .point")).to_have_count(720)
    page.get_by_text("Autonomie", exact=True).click()
    expect(page.locator(".coverage tbody tr")).to_have_count(12)
    expect(page.locator(".coverage tbody tr").first).to_contain_text("487,2 %")
    page.set_viewport_size({"width": 320, "height": 844})
    page.wait_for_function(
        """() => {
            const main = document.querySelector('[data-testid="stMain"]');
            return window.innerWidth === 320 && main.scrollWidth <= main.clientWidth;
        }"""
    )
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator(".st-key-coverage_period [data-baseweb='select']").click()
    page.get_by_role("option", name="Journée", exact=True).click()
    expect(page.locator("#date")).to_have_value("26/06/2025")
    page.locator("#date").fill("18/06/2025")
    page.locator("#date").press("Enter")
    row = page.locator(".coverage tbody tr").filter(has_text="Hauts-de-France")
    expect(row).to_contain_text("100,6 %")
    expect(row).to_contain_text("54,2 %")
    page.get_by_text("Carte de France", exact=True).click()
    page.get_by_text("Électricité", exact=True).click()
    page.locator(".st-key-indicator input").fill("Autonomie")
    page.get_by_role("option", name="Autonomie électrique", exact=True).click()
    expect(page.locator("#scope")).to_have_text("Couverture des 12 régions")
    expect(page.locator("#max")).to_contain_text("%")
    expect(page.locator("#total")).not_to_have_text("—")
    page.locator(".st-key-indicator input").fill("Déficit")
    page.get_by_role("option", name="Déficit local", exact=True).click()
    expect(page.locator("#scope")).to_have_text("Somme des déficits locaux")
    expect(page.locator("#time")).to_have_text("14:00")
    expect(page.locator("#france path[data-code='32']")).to_have_attribute(
        "aria-label", "Hauts-de-France · 631 MW"
    )


def check_diagnostic(page: Page):
    page.locator(".st-key-nav").get_by_text("Tableau de bord", exact=True).click()
    row = page.locator(".balances tbody tr").filter(has_text="Hauts-de-France")
    expect(row).to_contain_text("+0,73")
    expect(row).to_contain_text("3,25")
    expect(row).to_contain_text("11 h")
    page.set_viewport_size({"width": 390, "height": 844})
    page.get_by_role("button", name="Ouvrir le diagnostic").click()
    expect(page.locator("h1")).to_have_text("Hauts-de-France")
    panel = page.locator(".diagnosis")
    expect(panel).to_be_in_viewport()
    for label in [
        "727,00 MWh",
        "22 demi-heures sur 48",
        "661,0 MW",
        "07:00 – 16:30",
        "3 248,50",
        "3 975,50",
    ]:
        expect(panel).to_contain_text(label)
    expect(page.locator(".st-key-timeline .barlayer .point")).to_have_count(48)
    expect(page.locator(".st-key-histogram .barlayer .point")).to_have_count(8)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator(".st-key-period [data-baseweb='select']").click()
    page.get_by_role("option", name="Mois", exact=True).click()
    expect(panel).to_contain_text("23 jours sur 30")
    expect(page.locator(".st-key-timeline .barlayer .point")).to_have_count(60)
    page.locator(".st-key-nav").get_by_text("Tableau de bord", exact=True).click()
    expect(page.locator(".dashboard-key")).to_contain_text("mois précédent")
    expect(page.locator(".dashboard-cards")).to_contain_text("31 636,15")
    page.get_by_text("Analyses", exact=True).click()
    page.locator(".st-key-heat_metric [data-baseweb='select']").click()
    page.get_by_role("option", name="Solde électrique", exact=True).click()
    expect(page.locator("h1")).to_have_text("Solde horaire")
    expect(page.locator(".heat-info")).to_contain_text("720 / 720")
    expect(page.locator(".heat-info")).to_contain_text("Solde horaire minimal")


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL"))
        page = browser.new_page(locale="fr-FR", timezone_id="Europe/Paris")
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(os.getenv("ENERGYMAP_URL", "http://localhost:8501"))
        check_map(page)
        check_regions(page)
        check_years(page)
        check_national(page)
        if os.getenv("ENERGYMAP_TEST_WEATHER"):
            check_weather(page)
            print("Carte météo et rapprochement horaire avec les trois séries RTE vérifiés.")
        check_analyses(page)
        check_diagnostic(page)
        expect(page.locator('[data-testid="stException"]')).to_have_count(0)
        assert not errors, errors
        browser.close()
        print(
            "Carte, changements d’heure, comparateur, analyses, tableau de bord, diagnostic et histogramme vérifiés."
        )
