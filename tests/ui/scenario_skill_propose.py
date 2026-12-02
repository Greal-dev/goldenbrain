"""Skill proposé (INV-SKILLAUTO-1) : à 1366×690, la page Décisions montre la proposition « Créer le skill … » ; déplier
la ligne montre le SKILL.md proposé (borné, défilant) et les tâches sources ; « Créer le skill » l'écrit dans les
skills perso du poste factice (`ORCH_ACCUEIL_HOME`) et la proposition quitte la liste.
Vault temporaire, harnais factice ; la proposition est posée dans l'état avant le lancement (la rédaction est un tour d'agent).
"""
import json

import pytest
from playwright.sync_api import expect

import univers
from conftest import demarrer

CONTENU = "---\nname: rapport-ventes\ndescription: Produire le rapport des ventes\n---\n\n# Rapport des ventes\n" + \
    "".join(f"{i}. Étape {i} du rapport.\n" for i in range(1, 40))
TITRES = ["Rapport des ventes semaine 40", "Rapport des ventes semaine 41", "Rapport des ventes semaine 42"]


def peupler(vault):
    univers.ecrire(vault, "Projets/C1-Alpha/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Alpha\n---\n")
    for i, titre in enumerate(TITRES):
        univers.ecrire(vault, f"Projets/C1-Alpha/taches/sk-{i}.md", univers.tache(titre))
    etat = vault.parent / "etat"
    etat.mkdir(exist_ok=True)
    (etat / "propositions.json").write_text(json.dumps([{
        "n": 1, "type": "skill", "tache": "sk-0", "titre_tache": TITRES[0], "valeur": "rapport-ventes", "de": "",
        "motif": "Produire le rapport des ventes", "etat": "en_attente", "cree": "2026-12-01T10:00:00",
        "taches": ["sk-0", "sk-1", "sk-2"], "titres": TITRES, "description": "Produire le rapport des ventes",
        "contenu": CONTENU, "harnais": "claude"}], ensure_ascii=False), encoding="utf-8")


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    yield from demarrer(tmp_path_factory.mktemp("skill"), '\n[interface]\nmode = "avance"\nlangue = "fr"\n', avant=peupler)


def test_proposition_de_skill_visible_puis_acceptee(navigateur, srv):
    c = navigateur.new_context(viewport={"width": 1366, "height": 690}, locale="fr-FR")
    p = c.new_page()
    erreurs = []
    p.on("pageerror", lambda e: erreurs.append(str(e)))
    p.goto(srv.url + "/#decisions")
    lot = p.locator(".dc-proposition").first
    expect(lot).to_be_visible(timeout=20000)
    expect(lot).to_contain_text("rapport-ventes")
    p.evaluate("() => document.querySelectorAll('.dc-proposition details').forEach((d) => { d.open = true })")
    apercu = lot.locator(".prop-skill-md")
    expect(apercu).to_be_visible()
    expect(apercu).to_contain_text("# Rapport des ventes")
    expect(lot.locator(".prop-skill li")).to_have_count(3)
    hauteur = apercu.evaluate("(e) => e.getBoundingClientRect().height")
    assert 0 < hauteur <= 230, hauteur  # aperçu borné : la page reste lisible à 690 px de haut
    bouton = lot.locator("[data-creer-skill]")
    expect(bouton).to_have_text("Créer le skill")
    bouton.scroll_into_view_if_needed()
    bouton.click()
    expect(p.locator(".dc-proposition")).to_have_count(0, timeout=5000)
    skill = srv.home / ".claude" / "skills" / "rapport-ventes" / "SKILL.md"
    assert skill.read_text(encoding="utf-8") == CONTENU
    assert not erreurs, erreurs
    c.close()
