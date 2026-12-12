"""Parcours facultatif dans un vrai navigateur contre l'application démarrée."""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

from playwright.sync_api import Page, expect, sync_playwright


def check_map(page: Page):
    page.locator("footer").wait_for()
    expect(page.locator(".freshness b")).to_have_count(3)
    expect(page.locator(".freshness")).to_contain_text("Prochaine vérification")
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
    expect(page.locator(".js-plotly-plot")).to_have_count(2)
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
    page.get_by_text("Bilan national", exact=True).click()
    expect(page.locator("h1")).to_have_text("Bilan national")
    expect(page.locator("#date")).to_have_value("18/06/2025")
    expect(page.locator(".mix tbody tr")).to_have_count(6)
    expect(page.locator(".js-plotly-plot")).to_have_count(2)
    expect(page.locator(".metric").nth(0)).to_contain_text("1 109,33")
    expect(page.locator(".metric").nth(1)).to_contain_text("1 403,89")
    expect(page.locator(".metric").nth(2)).to_contain_text("13:00")
    expect(page.locator(".metric").nth(3)).to_contain_text("15,60")
    page.locator("#date").fill("26/10/2025")
    page.locator("#date").press("Enter")
    expect(page.locator(".metric").first).to_contain_text("—")
    expect(page.locator(".mix")).to_contain_text("—")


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
        expect(page.locator('[data-testid="stException"]')).to_have_count(0)
        assert not errors, errors
        browser.close()
        print(
            "Carte, animation, changements d'heure, bilan national, fiche et comparaisons vérifiés."
        )
