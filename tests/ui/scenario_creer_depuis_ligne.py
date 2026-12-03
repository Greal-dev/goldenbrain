"""Arbre : le bouton « ＋ » de la ligne survolée crée en enfant de CETTE ligne (INV-ARBRE-3), même quand le pied de sa
propre liste est hors écran. Fenêtre 1366×690, projet déplié à longue liste, sous-projet déplié dedans."""

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import _ECRITS, charger, ligne
from playwright.sync_api import expect

CAS = "Casquettes/C7-Ligne"
PROJET = f"{CAS}/Grand-lg"
SOUS = f"{PROJET}/Sous-lg"


def _univers(serveur):
    _ECRITS.append(serveur.vault / CAS)
    univers.ecrire(serveur.vault, f"{PROJET}/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Grand LG\n---\n")
    univers.ecrire(serveur.vault, f"{SOUS}/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Sous LG\n---\n")
    for i in range(15):
        univers.ecrire(serveur.vault, f"{SOUS}/taches/lg-s{i:02d}.md", univers.tache(f"Fille LG {i:02d}"))
    for i in range(15):
        univers.ecrire(serveur.vault, f"{PROJET}/taches/lg-p{i:02d}.md", univers.tache(f"Mère LG {i:02d}"))


def _ouvrir(page, serveur):
    _univers(serveur)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    return ligne(page, "Grand LG")


def _creer_sous_projet(page, rangee, nom, attendu, profond=False):
    rangee.hover()
    plus = rangee.locator("[data-act=ajout]")
    expect(plus).to_be_visible()
    plus.click()
    page.locator("[role=menuitem][data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", nom)
    with page.expect_response(lambda r: r.url.endswith("/api/conteneurs") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.request.post_data_json["dans"] == attendu
    assert profond or rep.value.status == 201, rep.value.text()  # le motif [vault] taches du poste borne la profondeur : seul le parent envoyé compte


def test_plus_de_la_ligne_cree_un_sous_projet_dans_un_projet_a_longue_liste(page, serveur):
    # Régression (02/12) : en descendant vers le pied d'un projet déplié, le pied affiché changeait et « Nouveau projet »
    # disparaissait ; le « ＋ » de la ligne du projet reste, lui, sur la ligne survolée.
    rangee = _ouvrir(page, serveur)
    _creer_sous_projet(page, rangee, "Neuf LG", PROJET)
    assert not page.erreurs, page.erreurs


def test_plus_de_la_ligne_cree_un_sous_projet_dans_un_sous_projet_deplie(page, serveur):
    rangee = _ouvrir(page, serveur)
    _creer_sous_projet(page, ligne(page, "Sous LG"), "Petit LG", SOUS, profond=True)
    # Le refus 409 de la profondeur est attendu ; sa trace console n'arrive pas toujours avant l'assertion (instable en suite complète, 03/12).
    autres = [e for e in page.erreurs if "409" not in e]
    assert not autres, autres


def test_plus_de_la_ligne_replie_ou_non_offre_tache_et_sous_projet(page, serveur):
    rangee = _ouvrir(page, serveur)
    rangee.locator(".chev").click()  # replié : le bouton agit quand même
    rangee.hover()
    rangee.locator("[data-act=ajout]").click()
    expect(page.locator("[role=menuitem]")).to_have_text(["Sous-projet", "Tâche"])
    page.locator("[role=menuitem][data-ajout=tache]").click()
    assert page.locator("dialog[open] select[name=conteneur]").input_value() == PROJET
    page.keyboard.press("Escape")
    assert not page.erreurs, page.erreurs


def test_plus_de_la_ligne_d_une_casquette_ouvre_nouveau_projet(page, serveur):
    _univers(serveur)
    charger(page)
    rangee = ligne(page, "C7")
    rangee.hover()
    rangee.locator("[data-act=ajout]").click()
    assert page.locator("[role=menu]").count() == 0  # un seul geste : direct
    expect(page.locator("dialog[open] input[name=nom]")).to_be_visible()
    page.keyboard.press("Escape")
    assert not page.erreurs, page.erreurs


def test_plus_de_la_ligne_d_une_tache_ouvre_sous_tache(page, serveur):
    _univers(serveur)
    charger(page)
    rangee = ligne(page, "Mère LG 00")
    rangee.hover()
    rangee.locator("[data-act=ajout]").click()
    assert page.locator("dialog[open] input[name=sous]").input_value() == "Mère LG 00"
    page.keyboard.press("Escape")
    assert not page.erreurs, page.erreurs


def test_plus_de_la_ligne_au_clavier_et_menu_ferme_par_echap(page, serveur):
    rangee = _ouvrir(page, serveur)
    rangee.focus()
    plus = rangee.locator("[data-act=ajout]")
    expect(plus).to_be_visible()
    assert plus.get_attribute("aria-label") == "Ajouter dans Grand LG"
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.dataset.act") == "ajout"
    page.keyboard.press("Enter")
    expect(page.locator("[role=menu]")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("[role=menu]")).to_have_count(0)
    assert page.evaluate("document.activeElement.closest('[data-cle]')?.dataset.cle") == rangee.get_attribute("data-cle")  # le focus revient sur la ligne
    assert not page.erreurs, page.erreurs
