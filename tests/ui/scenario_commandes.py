"""Commandes du composeur (INV-COMMANDES-1, 1366×690) : `/` ouvre le menu, `/rex essai` part vers la tâche de développement
et vide le composeur (brouillon compris), une commande inconnue garde le texte. Vault temporaire, harnais factice."""
import pytest
from playwright.sync_api import expect

import univers
from conftest import demarrer
from aides_arbre import charger, ligne

SAISIE = ".composer textarea"
MENU = ".cmd-menu"


@pytest.fixture(scope="module")
def serveur(tmp_path_factory):
    def avant(vault):
        univers.ecrire(vault, "Projets/C1-Cmd/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Cmd\n---\n")
        univers.ecrire(vault, "Projets/C1-Cmd/taches/cmd-source.md", univers.tache("Tâche CMD source"))
        univers.ecrire(vault, "Projets/C1-Cmd/taches/cmd-dev.md", univers.tache("Développement CMD"))
    for s in demarrer(tmp_path_factory.mktemp("commandes"), '\n[commandes]\nrex_tache = "cmd-dev"\n', avant=avant):
        yield s


def _ouvrir(page, titre):
    ligne(page, titre).locator(".titre").click(position={"x": 4, "y": 4})
    expect(page.locator(".d-titre")).to_have_text(titre)


def test_slash_ouvre_le_menu_et_rex_envoie_puis_vide_le_composeur(page, serveur):
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _ouvrir(page, "Tâche CMD source")
    page.fill(SAISIE, "/")
    expect(page.locator(MENU)).to_be_visible()
    expect(page.locator(MENU)).to_contain_text("/rex")
    page.press(SAISIE, "Enter")  # sélection au clavier : complète « /rex »
    expect(page.locator(SAISIE)).to_have_value("/rex ")
    expect(page.locator(MENU)).to_be_hidden()
    page.type(SAISIE, "essai de retour")
    page.press(SAISIE, "Control+Enter")
    expect(page.locator(".cmd-confirmation")).to_contain_text("Retour envoyé à la tâche de développement")
    expect(page.locator(SAISIE)).to_have_value("")
    assert page.locator(".conv .msg.user").count() == 0  # rien n'est parti vers l'agent de la tâche courante
    page.click("[data-id='cmd-ouvrir']")
    expect(page.locator(".d-titre")).to_have_text("Développement CMD")
    page.wait_for_selector("text=essai de retour", timeout=15000)
    assert not page.erreurs, page.erreurs


def test_commande_inconnue_garde_le_texte(page, serveur):
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _ouvrir(page, "Tâche CMD source")
    page.fill(SAISIE, "/zzz bonjour")
    page.press(SAISIE, "Control+Enter")
    expect(page.locator(".erreur, [role=alert]").first).to_be_visible(timeout=5000)
    expect(page.locator(SAISIE)).to_have_value("/zzz bonjour")
    expect(page.locator(".cmd-confirmation")).to_be_hidden()
