"""Prudence des agents (INV-PRUDENCE-1) et dossier de travail d'un projet (INV-DEPOT-3), sans éditer de fichier :
« Limité » choisi puis relu après rechargement ; dossier posé, relu, hérité par le sous-projet, puis retiré."""

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import _ECRITS, charger, ligne
from playwright.sync_api import expect

from goldenbrain import config_cles

CAS = "Casquettes/C9-Prud"


def test_prudence_limite_choisie_puis_relue(page, serveur):
    page.goto(page.url_serveur + "/#reglages/prudence")
    page.wait_for_selector("[data-id=prudence-libre]")
    expect(page.locator("[data-id=prudence-libre]")).to_have_attribute("aria-pressed", "true")
    try:
        with page.expect_response(lambda r: r.url.endswith("/api/prudence") and r.request.method == "PUT") as rep:
            page.click("[data-id=prudence-limite]")
        assert rep.value.json()["niveau"] == "limite"
        assert config_cles.lire(serveur.vault.parent / "config.toml")["prudence"]["niveau"] == "limite"
        page.reload()
        page.wait_for_selector("[data-id=prudence-limite]")
        expect(page.locator("[data-id=prudence-limite]")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("[data-id=prudence-harnais] [data-harnais=faux]")).to_contain_text("ne sait pas se limiter")
    finally:  # serveur partagé : les autres scénarios retrouvent le défaut
        page.click("[data-id=prudence-libre]")
        expect(page.locator("[data-id=prudence-libre]")).to_have_attribute("aria-pressed", "true")
    assert not page.erreurs, page.erreurs


def _ouvrir_dossier(page, titre, conteneur):
    charger(page)
    ligne(page, titre).locator(".titre").click(position={"x": 2, "y": 5})  # à droite, les boutons de ligne survolée (« Monter d'un niveau ») couvrent le titre
    page.click(f'.casc-depot [data-id=dossier-travail][data-conteneur="{conteneur}"]')
    page.wait_for_selector("dialog.dlg input[name=dossier]")


def _attendre(page, fichier, present):
    for _ in range(50):  # écriture par la route : rien à attendre à l'écran
        if ("depot:" in fichier.read_text("utf-8")) == present:
            return
        page.wait_for_timeout(100)
    assert ("depot:" in fichier.read_text("utf-8")) == present


def test_dossier_de_travail_pose_herite_retire(page, serveur):
    _ECRITS.append(serveur.vault / CAS)
    code = serveur.vault.parent / "code-prudence"
    code.mkdir(exist_ok=True)
    _ECRITS.append(code)
    pere = f"{CAS}/Pere-pr"
    univers.ecrire(serveur.vault, f"{pere}/contexte.md", "---\ntype: contexte\ncasquette: C9\nnom: Pere PR\n---\n")
    univers.ecrire(serveur.vault, f"{pere}/taches/pr-a.md", univers.tache("Tâche A PR"))
    univers.ecrire(serveur.vault, f"{pere}/Fils-pr/contexte.md", "---\ntype: contexte\ncasquette: C9\nnom: Fils PR\n---\n")
    univers.ecrire(serveur.vault, f"{pere}/Fils-pr/taches/pr-b.md", univers.tache("Tâche B PR"))
    ctx = serveur.vault / pere / "contexte.md"

    # Dossier trop large : confirmation demandée, refusée, rien d'écrit.
    _ouvrir_dossier(page, "Pere PR", pere)
    page.fill("dialog.dlg input[name=dossier]", "/")
    page.click("dialog.dlg .dlg-actions .primaire")
    page.wait_for_selector("dialog.dlg >> text=Dossier très large")
    page.click("dialog.dlg [data-refus]")
    assert "depot:" not in ctx.read_text("utf-8")

    # Pose, puis relu à la réouverture.
    _ouvrir_dossier(page, "Pere PR", pere)
    page.fill("dialog.dlg input[name=dossier]", str(code))
    page.click("dialog.dlg .dlg-actions .primaire")
    _attendre(page, ctx, True)
    page.click(".casc-depot [data-id=dossier-travail]")
    expect(page.locator("dialog.dlg input[name=dossier]")).to_have_value(str(code))
    page.click("dialog.dlg [data-refus]")

    # Le sous-projet hérite : affiché, sans réglage propre.
    _ouvrir_dossier(page, "Fils PR", f"{pere}/Fils-pr")
    expect(page.locator("dialog.dlg input[name=dossier]")).to_have_value("")
    expect(page.locator("[data-id=dossier-herite]")).to_contain_text(f"hérité de {pere} — {code}")
    page.click("dialog.dlg [data-refus]")

    # Retirer : la ligne `depot:` disparaît, le reste du contexte est intact.
    _ouvrir_dossier(page, "Pere PR", pere)
    page.click("dialog.dlg [data-id=dossier-retirer]")
    _attendre(page, ctx, False)
    assert ctx.read_text("utf-8") == "---\ntype: contexte\ncasquette: C9\nnom: Pere PR\n---\n"
    _ouvrir_dossier(page, "Fils PR", f"{pere}/Fils-pr")
    expect(page.locator("[data-id=dossier-herite]")).to_contain_text("Sans réglage ici")
    page.click("dialog.dlg [data-refus]")
    assert not page.erreurs, page.erreurs
