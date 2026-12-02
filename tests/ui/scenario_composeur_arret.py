"""« Arrêter » dans le composeur (INV-ENVOI-1) : visible sous la saisie pendant un tour seulement (1366×690),
le clic appelle l'arrêt, Échap le fait depuis une saisie vide seulement."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect


def _ouvrir(page, serveur, ident, titre):
    projet(serveur, "C1-ComposeurArret", {ident: (titre, "")})
    charger(page)
    ligne(page, titre).click()
    expect(page.locator(".d-titre")).to_have_text(titre)
    page.set_viewport_size({"width": 1366, "height": 690})


def test_bouton_arreter_du_composeur_pendant_un_tour_seulement(page, serveur):
    _ouvrir(page, serveur, "ca-un", "Un CA")
    bouton = page.locator("[data-id='composeur-arreter']")
    expect(bouton).to_be_hidden()  # aucun tour
    page.fill(".composer textarea", "Travail interminable [fidele] [lent 60]")
    page.press(".composer textarea", "Control+Enter")
    expect(bouton).to_be_visible(timeout=10000)
    expect(bouton).to_be_in_viewport()
    assert "Échap" in (bouton.get_attribute("title") or "")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/arret")):
        bouton.click()
    expect(bouton).to_be_hidden(timeout=10000)
    assert not page.erreurs, page.erreurs


def test_echap_arrete_depuis_une_saisie_vide_seulement(page, serveur):
    _ouvrir(page, serveur, "ca-deux", "Deux CA")
    page.fill(".composer textarea", "Travail interminable [fidele] [lent 60]")
    page.press(".composer textarea", "Control+Enter")
    expect(page.locator("[data-id='composeur-arreter']")).to_be_visible(timeout=10000)
    page.fill(".composer textarea", "brouillon")
    page.press(".composer textarea", "Escape")  # saisie non vide : rien ne part
    expect(page.locator("[data-id='composeur-arreter']")).to_be_visible()
    page.fill(".composer textarea", "")
    with page.expect_request(lambda r: r.method == "POST" and r.url.endswith("/arret")):
        page.press(".composer textarea", "Escape")
    expect(page.locator("[data-id='composeur-arreter']")).to_be_hidden(timeout=10000)
    assert not page.erreurs, page.erreurs
