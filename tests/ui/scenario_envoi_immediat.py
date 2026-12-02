"""« Envoyer maintenant » (INV-ENVOI-1) : le bouton n'apparaît que pendant un tour, visible à 1366×690,
et Ctrl+Maj+Entrée interrompt la séance puis repart aussitôt avec le message."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect


def test_envoyer_maintenant_pendant_un_tour(page, serveur):
    projet(serveur, "C1-EnvoiImm", {"ei-un": ("Un EI", "")})
    charger(page)
    ligne(page, "Un EI").click()
    expect(page.locator(".d-titre")).to_have_text("Un EI")
    page.set_viewport_size({"width": 1366, "height": 690})
    bouton = page.locator("[data-id='envoyer-maintenant']")
    expect(bouton).to_be_hidden()  # aucun tour : « Envoyer » suffit
    page.fill(".composer textarea", "Travail interminable [fidele] [lent 60]")
    page.press(".composer textarea", "Control+Enter")
    expect(bouton).to_be_visible(timeout=10000)
    expect(bouton).to_be_in_viewport()
    assert "Ctrl+Maj+Entrée" in (bouton.get_attribute("title") or "")
    page.fill(".composer textarea", "Change de cap [fidele]")
    page.press(".composer textarea", "Control+Shift+Enter")
    page.wait_for_selector("text=en bonne voie", timeout=15000)  # le nouveau tour a conclu, sans attendre 60 s
    expect(bouton).to_be_hidden(timeout=10000)
    expect(page.locator(".conv .msg.user", has_text="Change de cap")).to_have_count(1)
    assert not page.erreurs, page.erreurs
