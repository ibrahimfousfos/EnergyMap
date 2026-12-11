"""Parcours facultatif dans un vrai navigateur contre l'application démarrée."""

import os

from playwright.sync_api import Page, expect, sync_playwright


def check_map(page: Page):
    page.locator("footer").wait_for()
    expect(page.locator("#france path")).to_have_count(12)
    expect(page.locator("#list .row")).to_have_count(12)
    scale = page.locator("#max").inner_text()
    play = page.locator("#play")
    time = page.locator("#time")
    play.click()
    expect(time).to_have_text("00:00")
    expect(time).not_to_have_text("00:00")
    play.click()
    expect(play).to_have_text("Reprendre")
    play.click()
    expect(play).to_have_text("Rejouer la journée", timeout=35000)
    expect(time).to_have_text("23:30")
    expect(page.locator("#max")).to_have_text(scale)

    slider = page.locator("#hour")
    slider.press("Home")
    expect(time).to_have_text("00:00")
    page.locator('[data-testid="stSelectbox"] [data-baseweb="select"]').click()
    page.get_by_role("option", name="Solaire / consommation", exact=True).click()
    expect(page.locator("#title")).to_have_text("Solaire / consommation")
    expect(page.locator("#max")).to_contain_text("%")

    page.get_by_role("button", name="Ouvrir le calendrier").click()
    page.locator("#picker select").select_option("9")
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
    page.get_by_text("Juin", exact=True).click()
    page.get_by_role("option", name="Octobre", exact=True).click()
    expect(page.locator('[data-testid="stAlert"]').first).to_contain_text("Données incomplètes")
    expect(table).to_contain_text("—")


if __name__ == "__main__":
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=os.getenv("PLAYWRIGHT_CHANNEL"))
        page = browser.new_page(locale="fr-FR", timezone_id="Europe/Paris")
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto("http://localhost:8501")
        check_map(page)
        check_regions(page)
        assert not errors, errors
        browser.close()
        print("Carte, animation, changements d'heure, fiche et comparateur vérifiés.")
