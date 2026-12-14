"""Scénario du consultant : un projet ouvert → un clic → le rapport s'affiche, borné à 300 mots, et devient une note.

Rôle : jouer le geste de bout en bout (INV-CONSULTING-1) sur le vrai serveur, harnais factice sourd à la limite.
Frontières : n'écrit que dans le vault temporaire ; la composition de la mission se vérifie dans `test_consulting.py`.
"""

import re

import univers

PROJECT = "Projets/C1-Conseil"
TITLE = "Projet à conseiller"


def test_consultant_remet_un_rapport_court_en_un_clic(page, serveur):
    # Les directives du harnais factice voyagent dans la fiche de contexte : elle est remise au consultant.
    univers.ecrire(serveur.vault, f"{PROJECT}/contexte.md",
                   f"---\ntype: contexte\ncasquette: C1-Pro\nnom: {TITLE}\n---\n\n[lent 2] [mots 600]\n")
    univers.ecrire(serveur.vault, f"{PROJECT}/taches/offre.md", univers.tache("Écrire l'offre"))
    reports = serveur.vault / PROJECT / "rapports"
    page.goto(page.url_serveur + "/")
    page.click(f".ligne.t-conteneur >> text={TITLE}", position={"x": 4, "y": 4})
    button = page.locator("[data-id=consulting]")
    button.wait_for()
    page.wait_for_timeout(500)
    assert not reports.exists()  # afficher un projet ne mobilise personne
    button.click()
    page.wait_for_selector(".consulting-wait")
    text = page.locator("[data-id=consulting-text]")
    text.wait_for(timeout=15000)
    assert page.locator(".consulting-wait").count() == 0
    assert "État" in text.inner_text()
    assert 0 < len(re.findall(r"\S*\w\S*", text.inner_text())) <= 300
    assert len(list(reports.glob("*-consultant-mbb.md"))) == 1
    # Fermer puis rouvrir relit le même rapport ; seul « nouveau rapport » en commande un autre.
    page.click("[data-id=consulting-close]")
    text.wait_for(state="detached")
    button.click()
    text.wait_for()
    assert len(list(reports.glob("*.md"))) == 1
    page.click("[data-id=consulting-new]")
    page.wait_for_selector(".consulting-wait")
    page.wait_for_selector(".consulting-wait", state="detached", timeout=15000)
    assert len(list(reports.glob("*.md"))) == 2
    # Un autre projet n'hérite pas du rapport affiché.
    page.click(".ligne.t-conteneur >> text=Beta", position={"x": 4, "y": 4})
    page.wait_for_selector("[data-id=consulting-report]", state="hidden")
    assert not page.erreurs, page.erreurs
