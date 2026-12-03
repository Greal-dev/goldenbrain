"""Brouillon du composeur (INV-BROUILLON-1, 1366×690) : restitué au changement de tâche et au rechargement,
gardé si l'envoi échoue, effacé quand le message part."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

SAISIE = ".composer textarea"
REPERE = "[data-id='brouillon-repere']"


def _ouvrir(page, titre):
    ligne(page, titre).click()
    expect(page.locator(".d-titre")).to_have_text(titre)


def _saisir(page, texte):
    with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/brouillon")):
        page.fill(SAISIE, texte)


def _serveur(page, ident):
    return page.evaluate("async (i) => (await (await fetch(`/api/taches/${i}/brouillon`)).json()).texte", ident)


def test_brouillon_suit_la_tache_et_survit_au_rechargement(page, serveur):
    projet(serveur, "C1-Brouillon", {"br-a": ("Tâche BR A", ""), "br-b": ("Tâche BR B", "")})
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _ouvrir(page, "Tâche BR A")
    _saisir(page, "instruction pour A")
    _ouvrir(page, "Tâche BR B")
    expect(page.locator(SAISIE)).to_have_value("")
    expect(page.locator(REPERE)).to_be_hidden()
    _saisir(page, "instruction pour B")
    _ouvrir(page, "Tâche BR A")
    expect(page.locator(SAISIE)).to_have_value("instruction pour A")
    expect(page.locator(REPERE)).to_be_visible()
    expect(page.locator(REPERE)).to_be_in_viewport()
    page.reload()
    charger(page)
    _ouvrir(page, "Tâche BR B")
    expect(page.locator(SAISIE)).to_have_value("instruction pour B")
    assert page.eval_on_selector(SAISIE, "e => e.selectionStart === e.value.length")  # curseur en fin
    assert not page.erreurs, page.erreurs


def test_envoi_en_echec_garde_le_brouillon_puis_envoi_l_efface(page, serveur):
    projet(serveur, "C1-BrouillonEnvoi", {"be-a": ("Tâche BE A", "")})
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _ouvrir(page, "Tâche BE A")
    _saisir(page, "ne pas perdre [fidele]")
    page.route("**/api/taches/*/messages", lambda route: route.fulfill(status=500, json={"detail": "panne simulée"}))
    page.press(SAISIE, "Control+Enter")
    expect(page.locator(".erreur, [role=alert]").first).to_be_visible(timeout=5000)
    expect(page.locator(SAISIE)).to_have_value("ne pas perdre [fidele]")
    assert _serveur(page, "be-a") == "ne pas perdre [fidele]"
    page.unroute("**/api/taches/*/messages")
    page.press(SAISIE, "Control+Enter")
    expect(page.locator(SAISIE)).to_have_value("")
    expect(page.locator(REPERE)).to_be_hidden()
    page.wait_for_selector("text=en bonne voie", timeout=15000)
    assert _serveur(page, "be-a") == ""
    page.reload()
    charger(page)
    _ouvrir(page, "Tâche BE A")
    expect(page.locator(SAISIE)).to_have_value("")
