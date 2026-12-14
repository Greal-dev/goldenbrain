"""Scénario « arbre ou liste » du volet gauche : bascule Arbre / Liste, liste à plat des tâches
filtrée par statut, retour à l'arbre, mémoire du navigateur après rechargement (INV-ARBRE-6)."""

import re

import aides_arbre
import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger
from playwright.sync_api import expect

TACHES = {  # fichier: (titre, statut, extra)
    "al-a": ("Alpha Liste", "en-cours", ""),
    "al-b": ("Beta Liste", "a-faire", ""),
}


def poser(serveur):
    dossier = serveur.vault / "Projets" / "C1-Listes"
    aides_arbre._ECRITS.append(dossier)
    univers.ecrire(serveur.vault, "Projets/C1-Listes/contexte.md",
                   "---\ntype: contexte\ncasquette: C1-Pro\nnom: Listes\n---\n")
    for f, (titre, statut, extra) in TACHES.items():
        univers.ecrire(serveur.vault, f"Projets/C1-Listes/taches/{f}.md", univers.tache(titre, statut, extra))


def titres_liste(page):
    return [t for t in page.locator("#arbre .liste-titre").all_inner_texts() if t.endswith("Liste")]


def test_arbre_ou_liste_filtree_par_statut_et_memoire(page, serveur):
    poser(serveur)
    charger(page)
    # Par défaut : arbre, bascule « Arbre » enfoncée, pas de liste.
    expect(page.locator("#pres-arbre")).to_have_attribute("aria-pressed", "true")
    assert page.locator("#arbre .liste-taches").count() == 0

    # Bascule vers la liste : tâches à plat, projet affiché en gris, rôle de liste.
    page.click("#pres-liste")
    page.wait_for_selector("#arbre .liste-taches")
    expect(page.locator("#pres-liste")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#arbre")).to_have_attribute("role", "list")
    assert sorted(titres_liste(page)) == ["Alpha Liste", "Beta Liste"]
    paires = page.evaluate("() => [...document.querySelectorAll('#arbre li.liste-tache')].map(li => [li.querySelector('.liste-titre')?.textContent, li.querySelector('.liste-projet')?.textContent])")
    assert paires and all(p == "Listes" for t, p in paires if t and t.endswith("Liste")), paires

    # Filtre de statut existant : seule la tâche « en cours » reste.
    page.click("#btn-filtres")
    page.locator('.f-st[data-statut="en-cours"]').click()
    assert titres_liste(page) == ["Alpha Liste"]
    page.locator("#f-raz").click()
    assert sorted(titres_liste(page)) == ["Alpha Liste", "Beta Liste"]

    # Retour à l'arbre : plus de liste, la hiérarchie revient.
    page.click("#pres-arbre")
    expect(page.locator("#arbre")).to_have_attribute("role", "tree")
    assert page.locator("#arbre .liste-taches").count() == 0
    assert page.locator("#arbre .ligne.t-tache").count() >= 2

    # Mémoire du navigateur : la liste survit au rechargement.
    page.click("#pres-liste")
    page.wait_for_selector("#arbre .liste-taches")
    page.reload()
    page.wait_for_selector("#arbre .liste-taches")
    expect(page.locator("#pres-liste")).to_have_attribute("aria-pressed", "true")
    page.click("#pres-arbre")
    assert not page.erreurs, page.erreurs
