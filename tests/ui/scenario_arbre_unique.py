"""Scénario de l'arbre unique (onglet « Tâches ») : tâches et notes dans la même arborescence, filtrées par boutons.

L'onglet « Notes » n'existe plus (INV-ARBRE-2) ; les boutons Tâches / Notes se combinent mais ne peuvent s'éteindre ensemble,
et leur état survit au rechargement.
"""

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

NOM = "C1-Unique"


def _monde(serveur):
    projet(serveur, NOM, {"un-tache": ("Tâche unique", "")})
    univers.ecrire(serveur.vault, f"Projets/{NOM}/annexe-unique.md", "---\ntype: ressource\n---\n\n# Annexe unique\n")


def _notes(page):
    return page.locator("#arbre .ligne.t-note")


def test_taches_et_notes_dans_la_meme_arborescence(page, serveur):
    _monde(serveur)
    charger(page)
    expect(page.locator("#onglet-notes")).to_have_count(0)  # plus d'onglet Notes
    expect(page.locator("#voir-taches")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#voir-notes")).to_have_attribute("aria-pressed", "true")
    assert ligne(page, "Tâche unique").count() == 1
    expect(_notes(page).filter(has_text="annexe-unique")).to_have_count(1)  # sous le même projet que la tâche
    # Un clic sur une note l'ouvre dans le volet droit.
    _notes(page).filter(has_text="annexe-unique").click()
    page.wait_for_selector(".vue-note .d-titre >> text=Annexe unique")
    assert not page.erreurs, page.erreurs


def test_boutons_tache_note_se_combinent_sans_s_eteindre_ensemble(page, serveur):
    _monde(serveur)
    charger(page)
    # Notes seules : la tâche disparaît, la note reste.
    page.click("#voir-taches")
    expect(page.locator("#voir-taches")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#arbre .ligne", has_text="Tâche unique")).to_have_count(0)
    expect(_notes(page).filter(has_text="annexe-unique")).to_have_count(1)
    # Éteindre aussi les notes est refusé : l'arbre ne serait plus qu'un désert.
    page.click("#voir-notes")
    expect(page.locator("#voir-notes")).to_have_attribute("aria-pressed", "true")
    # Tâches seules : la note disparaît.
    page.click("#voir-taches")
    page.click("#voir-notes")
    expect(page.locator("#voir-taches")).to_have_attribute("aria-pressed", "true")
    expect(_notes(page)).to_have_count(0)
    assert ligne(page, "Tâche unique").count() == 1
    assert not page.erreurs, page.erreurs


def test_filtre_des_boutons_survit_au_rechargement(page, serveur):
    _monde(serveur)
    charger(page, deplier=False)
    page.click("#voir-taches")  # notes seules
    page.reload()
    page.wait_for_selector("#arbre .ligne")
    expect(page.locator("#voir-taches")).to_have_attribute("aria-pressed", "false")
    expect(page.locator("#voir-notes")).to_have_attribute("aria-pressed", "true")
    assert not page.erreurs, page.erreurs
