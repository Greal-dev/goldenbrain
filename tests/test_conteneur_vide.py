"""INV-ARBRE-4 : un projet vide reste visible en « Ouvertes » ; un nom de frère déjà pris (casse, accents) est refusé."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api
from orchestrateur.moteur import Moteur
from conftest import ecrire, tache_md

H = {"X-Orchestrateur": "1"}


@pytest.fixture(autouse=True)
def sous_projets(config):
    config.vault.taches.append("Projets/*/*/taches/*.md")


def _client(config, vault, faux):
    return TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399")


def _noeuds(ns, out=None):
    out = {} if out is None else out
    for n in ns:
        out[n["id"]] = n
        _noeuds(n.get("enfants", []), out)
    return out


def test_doublon_de_casse_ou_d_accents_refuse_sans_creer_de_dossier(config, vault, faux, racine):
    # Régression (02/12) : « SUbventions » naissait à côté de « Subventions » (dossier sensible à la casse).
    with _client(config, vault, faux) as c:
        assert c.post("/api/conteneurs", headers=H, json={"nom": "Subventions", "dans": "Projets/Vide"}).status_code == 201
        avant = sorted(p.as_posix() for p in racine.rglob("*"))
        for nom in ("SUbventions", "subventions", "Subvéntions"):
            r = c.post("/api/conteneurs", headers=H, json={"nom": nom, "dans": "Projets/Vide"})
            assert r.status_code == 409 and r.json()["existant"] == "Projets/Vide/Subventions", (nom, r.text)
    assert sorted(p.as_posix() for p in racine.rglob("*")) == avant


def test_arbre_ouvertes_garde_projet_vide_et_projet_aux_taches_closes(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/Clos/contexte.md", "---\ntype: contexte\nnom: Clos\n---\n")
    ecrire(racine, "Projets/C1-Alpha/Clos/taches/fini.md", tache_md(titre="Fini", statut="fait"))
    with _client(config, vault, faux) as c:
        assert c.post("/api/conteneurs", headers=H, json={"nom": "Neuf", "dans": "Projets/C1-Alpha"}).status_code == 201
        ids = _noeuds(c.get("/api/arbre?toutes=0").json()["noeuds"])
        tout = _noeuds(c.get("/api/arbre?toutes=1").json()["noeuds"])
    assert "Projets/C1-Alpha/Neuf" in ids and "Projets/C1-Alpha/Clos" in ids
    assert ids["Projets/C1-Alpha/Clos"]["enfants"] == []  # ses tâches closes restent masquées
    assert len(tout["Projets/C1-Alpha/Clos"]["enfants"]) == 1  # visibles en « Toutes »
