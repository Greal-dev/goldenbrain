"""Volet « manager » (INV-MANAGER-3) : largeur réglable (glisser, clavier, double-clic, bornes, mémoire) et
liens vers les tâches du rapport. La réponse du manager est simulée par `POST /api/telegram/question`."""

import re

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}


def _largeur(page) -> int:
    return round(page.locator("#volet-manager").bounding_box()["width"])


def _glisser(page, vers_x):
    p = page.locator(".mgr-poignee").bounding_box()
    x, y = p["x"] + p["width"] / 2, p["y"] + p["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move((x + vers_x) / 2, y)
    page.mouse.move(vers_x, y)
    page.mouse.up()


def test_volet_manager_largeur_glissee_bornee_memorisee_clavier_et_defaut(page, serveur):
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")
    page.locator("#onglet-manager").click()
    poignee = page.locator(".mgr-poignee")
    expect(poignee).to_have_attribute("role", "separator")
    expect(poignee).to_have_attribute("aria-label", "Largeur du volet (flèches gauche et droite, double-clic : largeur par défaut)")
    defaut = _largeur(page)
    maxi = int(1366 * 0.7)
    expect(poignee).to_have_attribute("aria-valuemin", str(defaut))
    expect(poignee).to_have_attribute("aria-valuemax", str(maxi))

    _glisser(page, 1366 - defaut - 200)  # 200 px de plus
    assert abs(_largeur(page) - (defaut + 200)) <= 2
    _glisser(page, 0)  # bien au-delà du maximum
    assert _largeur(page) == maxi
    _glisser(page, 1366)  # bien en deçà du minimum
    assert _largeur(page) == defaut
    assert page.evaluate("document.querySelector('#corps').scrollWidth <= innerWidth")  # le reste s'ajuste, rien ne déborde

    poignee.focus()
    page.keyboard.press("ArrowLeft")
    assert _largeur(page) == defaut + 40
    expect(poignee).to_have_attribute("aria-valuenow", str(defaut + 40))
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowRight")
    assert _largeur(page) == defaut + 40

    page.reload()  # mémorisée pour l'appareil
    expect(page.locator("#volet-manager")).to_be_visible()
    assert _largeur(page) == defaut + 40
    page.set_viewport_size({"width": 800, "height": 768})  # fenêtre réduite : bornée de nouveau à 70 %
    page.evaluate("1")
    assert _largeur(page) <= int(800 * 0.7)

    page.set_viewport_size({"width": 1366, "height": 768})
    page.locator(".mgr-poignee").dblclick()
    assert _largeur(page) == defaut
    page.reload()
    expect(page.locator("#volet-manager")).to_be_visible()
    assert _largeur(page) == defaut
    assert not page.erreurs


def test_volet_manager_rapport_lien_vers_tache_ouvre_la_tache_et_id_inconnu_reste_texte(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C1-Mgr/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Mgr\n---\n")
    univers.ecrire(serveur.vault, "Projets/C1-Mgr/taches/mgr-lien.md", univers.tache("Tâche citée"))
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")
    page.locator("#onglet-manager").click()
    page.locator("#mgr-saisie").fill("Où en est-on ?")  # la tâche de l'assistant naît au premier message
    page.locator("#mgr-saisie").press("Enter")
    expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Où en est-on ?")
    tri = page.request.get(serveur.url + "/api/manager").json()["tache"]
    texte = "1. [Tâche citée](#t=mgr-lien) bloquée ; [Fantôme](#t=inventee) aussi ; <b>[x](#t=mgr-lien)</b>"
    assert page.request.post(serveur.url + "/api/telegram/question", headers=H, data={"tache": tri, "texte": texte}).ok
    reponse = page.locator("#volet-manager .msg.agent", has_text="bloquée")
    lien = reponse.locator("a.lien-tache[data-tache='mgr-lien']").first
    expect(lien).to_have_text("Tâche citée")
    expect(reponse.locator("a.lien-tache[data-tache='inventee']")).to_have_count(0)  # dégradé côté serveur
    expect(reponse).to_contain_text("Fantôme aussi")
    assert reponse.locator(".md b").count() == 0  # texte échappé (INV-WEB-1)
    lien.click()
    page.wait_for_function("location.hash === '#t=mgr-lien'")
    expect(page.locator("#volet-droit")).to_contain_text("Tâche citée")
    assert not page.erreurs


def test_volet_manager_lien_de_tache_en_palier_chat_bascule_en_complet_et_ouvre_la_tache(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C1-Mgr/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Mgr\n---\n")
    univers.ecrire(serveur.vault, "Projets/C1-Mgr/taches/mgr-chat.md", univers.tache("Tâche du palier Chat"))
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")
    page.locator("#onglet-manager").click()
    page.locator("#mgr-saisie").fill("Bonjour")
    page.locator("#mgr-saisie").press("Enter")
    expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Bonjour")
    tri = page.request.get(serveur.url + "/api/manager").json()["tache"]
    try:
        page.evaluate("sessionStorage.setItem('orch.palier', 'chat')")  # INV-PALIER-1 : le palier est celui de l'onglet
        page.reload()
        page.wait_for_selector("body.palier-chat")
        assert page.request.post(serveur.url + "/api/telegram/question", headers=H,
                                 data={"tache": tri, "texte": "Voir [la tâche](#t=mgr-chat) maintenant"}).ok
        page.locator("#volet-manager a.lien-tache[data-tache='mgr-chat']").click()
        page.wait_for_selector("body.palier-complet")
        expect(page).to_have_url(re.compile(r"#t=mgr-chat$"))
        expect(page.locator("#volet-droit")).to_contain_text("Tâche du palier Chat")
        assert not page.erreurs
    finally:
        page.request.put(serveur.url + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})
