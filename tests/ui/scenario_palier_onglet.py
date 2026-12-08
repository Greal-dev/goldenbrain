"""Palier d'affichage (INV-PALIER-1) : la tâche ouverte survit au changement de palier (A), le palier est indépendant de
Simple / Avancé (B) et propre à chaque onglet du navigateur, retrouvé au rechargement (C). Captures dans `GB_CAPTURES` si posé."""

import os
import re
import time
from pathlib import Path

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}
TITRE = "Tâche du palier d'onglet"


def _dossier(tmp_path) -> Path:
    d = Path(os.environ.get("GB_CAPTURES") or tmp_path)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _interface(page) -> dict:
    return page.request.get(page.url_serveur + "/api/interface").json()


def _palier(page, nom: str) -> None:
    page.locator(f'#selecteur-palier [data-palier="{nom}"]').click()
    page.wait_for_selector(f"body.palier-{nom}")


def _preparer(page, serveur) -> None:
    univers.ecrire(serveur.vault, "Projets/C1-PalierOnglet/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: PalierOnglet\n---\n")
    univers.ecrire(serveur.vault, "Projets/C1-PalierOnglet/taches/po-a.md", univers.tache(TITRE))
    page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})
    page.goto(page.url_serveur + "/#t=po-a")
    page.wait_for_selector("body.palier-complet")
    expect(page.locator("#volet-droit")).to_contain_text(TITRE)


def test_tache_ouverte_gardee_d_un_palier_a_l_autre(page, serveur, tmp_path):
    captures = _dossier(tmp_path)
    _preparer(page, serveur)
    try:
        page.screenshot(path=str(captures / "palier-onglet-1-tache-complet.png"))
        _palier(page, "chat")
        expect(page).to_have_url(re.compile(r"#t=po-a$"))  # l'adresse garde la tâche : un rechargement la rouvrirait
        expect(page.locator("#volet-droit")).to_be_hidden()  # gardée sélectionnée, non affichée
        page.screenshot(path=str(captures / "palier-onglet-2-chat.png"))
        _palier(page, "kanban")
        expect(page).to_have_url(re.compile(r"#t=po-a$"))
        _palier(page, "complet")
        expect(page.locator("#volet-droit")).to_contain_text(TITRE)
        expect(page).to_have_url(re.compile(r"#t=po-a$"))
        page.screenshot(path=str(captures / "palier-onglet-3-retour-complet.png"))
        _palier(page, "chat")
        _palier(page, "complet")  # elle reste ouverte tant que l'écran la montre : un second aller-retour la retrouve aussi
        expect(page.locator("#volet-droit")).to_contain_text(TITRE)
        assert not page.erreurs, page.erreurs
    finally:
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})


def test_palier_et_simple_avance_sont_independants(page, serveur):
    _preparer(page, serveur)
    try:
        _palier(page, "kanban")
        for _ in range(30):  # le serveur retient le choix un instant après le clic
            etat = _interface(page)
            if etat["palier"] == "kanban":
                break
            time.sleep(0.1)
        assert (etat["mode"], etat["palier"]) == ("avance", "kanban")  # choisir un palier ne touche pas Simple / Avancé
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "simple"})
        page.wait_for_selector("body.mode-simple")
        expect(page.locator("body")).to_have_class(re.compile(r"palier-kanban"))  # et inversement
        etat = _interface(page)
        assert (etat["mode"], etat["palier"]) == ("simple", "kanban")
        # Un appel parti avant le passage en Simple peut aboutir après : 409 voulu d'une famille fermée (INV-INTERFACE-1), sous charge.
        assert not [e for e in page.erreurs if "409" not in e], page.erreurs
    finally:
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})


def test_deux_onglets_deux_paliers_retrouves_au_rechargement(page, serveur, tmp_path):
    captures = _dossier(tmp_path)
    _preparer(page, serveur)
    autre = page.context.new_page()
    try:
        _palier(page, "kanban")
        autre.goto(page.url_serveur + "/")
        autre.wait_for_selector("body.palier-kanban")  # onglet neuf : le dernier palier choisi
        _palier(autre, "chat")
        # Chaque onglet garde le sien, même après l'événement poussé par le serveur.
        page.reload()
        page.wait_for_selector("body.palier-kanban")
        autre.reload()
        autre.wait_for_selector("body.palier-chat")
        expect(page.locator("body")).not_to_have_class(re.compile(r"palier-chat"))
        etat = _interface(page)
        assert etat["mode"] == "avance" and etat["palier"] == "chat"  # le serveur retient le dernier choix, seulement comme départ
        page.screenshot(path=str(captures / "palier-onglet-4-onglet-kanban.png"))
        autre.screenshot(path=str(captures / "palier-onglet-5-onglet-chat.png"))
        assert not page.erreurs, page.erreurs
    finally:
        autre.close()
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})
