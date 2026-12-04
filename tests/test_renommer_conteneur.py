"""Renommer un projet-dossier par son titre affiché (INV-RENOMMER-3) : le `# …` de `contexte.md`, jamais le dossier."""

import pytest
from conftest import ecrire, tache_md
from fastapi.testclient import TestClient

from orchestrateur import api, fiches
from orchestrateur.moteur import Moteur
from orchestrateur.vault import Invalide, NonTrouve

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
FM = "---\ntype: contexte\ncasquette: C1-Pro\ncle_perso:   garde  l'espace # commentaire\nnom: Alpha\n---\n"


@pytest.fixture
def client(config, vault, faux):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE) as c:
        yield c


def test_titre_du_conteneur_est_le_titre_du_contexte_sinon_nom_puis_dossier(racine, vault):
    assert vault.conteneur("Projets/C1-Alpha").titre == "Alpha"  # repli `nom:`
    assert vault.conteneur("Projets/C2-Beta").titre == "C2-Beta"  # repli dossier
    ecrire(racine, "Projets/C1-Alpha/contexte.md", FM + "\nNote\n\n# Le grand Alpha\n")
    vault._index = None
    assert vault.conteneur("Projets/C1-Alpha").titre == "Le grand Alpha"


def test_renommer_ecrit_le_titre_sans_reformater_le_frontmatter(racine, vault, client):
    ecrire(racine, "Projets/C1-Alpha/contexte.md", FM + "\n# Alpha  \n\nCorps\n")
    avant = fiches.lire(racine / "Projets/C1-Alpha/contexte.md")
    r = client.post("/api/conteneurs/Projets/C1-Alpha/renommer", headers=H, json={"titre": "  Alpha   Pro "})
    assert r.status_code == 200 and r.json() == {"id": "Projets/C1-Alpha", "titre": "Alpha Pro"}
    apres = fiches.lire(racine / "Projets/C1-Alpha/contexte.md")
    assert apres == avant.replace("# Alpha", "# Alpha Pro")
    vault._index = None
    assert vault.conteneur("Projets/C1-Alpha").titre == "Alpha Pro"
    assert vault.tache("mere").conteneur == "Projets/C1-Alpha" and (racine / "Projets/C1-Alpha/taches/mere.md").is_file()


def test_renommer_pose_un_titre_en_tete_du_corps_s_il_n_y_en_a_pas(racine, vault, client):
    r = client.post("/api/conteneurs/Projets/C1-Alpha/renommer", headers=H, json={"titre": "Neuf"})
    assert r.status_code == 200
    texte = fiches.lire(racine / "Projets/C1-Alpha/contexte.md")
    assert texte.startswith("---\ntype: contexte\ncasquette: C1-Pro\nparent: \"[[Operation-X]]\"\nnom: Alpha\n---\n# Neuf\n")


def test_renommer_cree_un_contexte_minimal_s_il_manque(racine, vault, client):
    ecrire(racine, "Projets/C9-Sans/taches/t.md", tache_md(titre="Tâche sans contexte"))
    vault._index = None
    assert not vault.conteneur("Projets/C9-Sans").contexte
    r = client.post("/api/conteneurs/Projets/C9-Sans/renommer", headers=H, json={"titre": "Sans contexte"})
    assert r.status_code == 200
    texte = fiches.lire(racine / "Projets/C9-Sans/contexte.md")
    assert fiches.frontmatter(texte)["type"] == "contexte" and texte.rstrip().endswith("# Sans contexte")
    vault._index = None
    c = vault.conteneur("Projets/C9-Sans")
    assert c.contexte and c.titre == "Sans contexte" and vault.tache("t").conteneur == "Projets/C9-Sans"


def test_renommer_refuse_vide_identique_ou_inconnu(vault, client):
    for mauvais in ("", "  ", "Alpha"):
        assert client.post("/api/conteneurs/Projets/C1-Alpha/renommer", headers=H, json={"titre": mauvais}).status_code == 400
    assert client.post("/api/conteneurs/Projets/Absent/renommer", headers=H, json={"titre": "X"}).status_code == 404
    with pytest.raises(Invalide):
        vault.renommer("mere", "")
    with pytest.raises(NonTrouve):
        vault.conteneur("Projets/Absent")


def test_un_agent_ne_renomme_pas_un_projet_il_propose(client, vault):
    r = client.post("/api/conteneurs/Projets/C1-Alpha/renommer", headers={**H, "X-Orch-Tache": "mere"}, json={"titre": "Pirate"})
    assert r.status_code == 403
    assert vault.conteneur("Projets/C1-Alpha").titre == "Alpha"
