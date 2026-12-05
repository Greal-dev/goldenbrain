"""Scénario de l'encart « Fenêtres des agents » (INV-FENETRES-3) : la section des Réglages s'ouvre par son ancre et
dit l'état de la garde. Le serveur d'essai est lancé sans `DISPLAY` (conftest) : garde inactive, raison dite, aucune
vraie fenêtre lue ni déplacée."""

from playwright.sync_api import expect


def test_encart_fenetres_des_agents_dit_l_etat_de_la_garde(page, serveur):
    page.goto(page.url_serveur + "/#reglages/fenetres")
    expect(page.locator("[data-id=fe-etat]")).to_contain_text("Garde inactive")
    expect(page.locator("[data-id=fe-etat]")).to_be_visible()
    assert not page.erreurs, page.erreurs
