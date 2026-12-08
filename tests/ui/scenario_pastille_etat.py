"""Pastille de l'arbre : l'état réel de la tâche en clair, jamais « IA » / « Humain » (INV-MAIN-1).

Vault temporaire, harnais factice. Une tâche par état ; les tâches à « main » humain (à faire,
bloquée, à valider) gardent leur main en infobulle seulement.
"""
import json
import time
import urllib.request
from pathlib import Path

import pytest

import univers
from conftest import demarrer

LANGUES = ("fr", "en", "de", "es")
RACINE = Path(__file__).resolve().parents[2]
# Clés lues sur la fiche (anciennes ou nouvelle : pause) ; l'arbre montre les huit statuts (INV-STATUT-1), jamais l'ancien nom.
ETATS = ["a-faire", "confier-agent", "en-cours", "pause", "retour-humain", "bloque", "fait", "cloture", "abandonne"]
LIBELLE = {"a-faire": "statut.a_faire", "en-cours": "statut.en_cours", "pause": "statut.pause", "en-attente": "statut.retour",
           "bloque": "statut.bloque", "termine": "statut.fait", "valide": "statut.cloture", "annule": "statut.abandonne"}


@pytest.fixture(scope="module", params=LANGUES)
def srv(request, tmp_path_factory):
    for s in demarrer(tmp_path_factory.mktemp("pastille"), f'\n[interface]\nmode = "avance"\nlangue = "{request.param}"\n'):
        s.code = request.param
        for st in ETATS:
            univers.ecrire(s.vault, f"Projets/C1-Alpha/taches/etat-{st}.md", univers.tache(f"Etat {st}", st))
        univers.ecrire(s.vault, "Projets/C1-Alpha/taches/etat-valider.md", univers.tache("Etat valider", "fait", "session: abc123\n"))
        for _ in range(40):
            if "Etat valider" in urllib.request.urlopen(f"{s.url}/api/arbre").read().decode("utf-8"):
                break
            time.sleep(0.25)
        yield s


def test_pastille_dit_l_etat_reel(navigateur, srv):
    dico = json.loads((RACINE / "web" / "langues" / f"{srv.code}.json").read_text(encoding="utf-8"))
    ctx = navigateur.new_context(viewport={"width": 1280, "height": 800}, locale="fr-FR")
    ctx.add_init_script("try{localStorage.setItem('gb.disposition','{\"tout\":true}')}catch(e){}")
    p = ctx.new_page()
    p.goto(srv.url + "/")
    p.wait_for_timeout(900)
    p.click("#vue-toutes")  # les tâches faites, closes et abandonnées y figurent aussi
    for _ in range(4):  # déplie casquette et projet
        chev = p.locator('[role="treeitem"][aria-expanded="false"] .chev')
        if not chev.count():
            break
        chev.first.click()
        p.wait_for_timeout(300)
    p.wait_for_selector('[role="treeitem"] .badge-st', timeout=8000)
    lus = p.eval_on_selector_all('[role="treeitem"] .badge-st[data-statut]', "es => es.map(e => [e.dataset.statut, e.textContent.trim(), e.hasAttribute('data-main'), e.title])")
    assert lus, "aucune pastille d'état"
    for cle, texte, a_main, _ in lus:
        assert texte == dico[LIBELLE[cle]], f"{cle} : « {texte} »"
        assert not a_main and texte.lower() not in ("ia", "humain", "ai", "human", "mensch", "humano"), f"pastille « {texte} » dit l'exécutant"
    assert {c for c, *_ in lus} >= {"a-faire", "en-cours", "pause", "bloque", "termine", "valide", "annule", "en-attente"}, lus
    assert {c for c, *_ in lus} <= set(LIBELLE), f"clé hors des huit statuts : {lus}"
    assert any("—" in titre for *_, titre in lus), f"la main n'est plus en infobulle : {lus}"
    ctx.close()
