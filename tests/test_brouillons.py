"""Brouillon du composeur : par tâche, restitué, effacé, hors fiche, refusé à un agent (INV-BROUILLON-1)."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, brouillons
from orchestrateur.moteur import Moteur
from conftest import ecrire, tache_md

H = {"X-Orchestrateur": "1"}
BASE = "http://127.0.0.1:8399"


def app(config, vault, faux):
    return TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE)


@pytest.fixture
def client(config, vault, faux):
    with app(config, vault, faux) as c:
        yield c


def poser(c, ident, texte, **entetes):
    return c.put(f"/api/taches/{ident}/brouillon", json={"texte": texte}, headers={**H, **entetes})


def lire(c, ident):
    return c.get(f"/api/taches/{ident}/brouillon").json()["texte"]


def test_brouillon_restitue_apres_rechargement_du_serveur(config, vault, faux):
    with app(config, vault, faux) as c:
        assert lire(c, "mere") == ""
        assert poser(c, "mere", "préparer\nla suite").status_code == 200
        assert lire(c, "mere") == "préparer\nla suite"
    with app(config, vault, faux) as c:  # autre appareil, ou page rechargée après redémarrage
        assert lire(c, "mere") == "préparer\nla suite"


def test_deux_taches_gardent_chacune_leur_brouillon(client):
    poser(client, "mere", "pour la mère")
    poser(client, "enfant", "pour l'enfant")
    poser(client, "mere", "mère, version 2")
    assert (lire(client, "mere"), lire(client, "enfant")) == ("mère, version 2", "pour l'enfant")


def test_saisie_videe_efface_le_fichier(client, config):
    poser(client, "mere", "a")
    dossier = config.donnees / "etat" / "brouillons"
    assert [p.name for p in dossier.iterdir()] == ["mere.json"]
    assert poser(client, "mere", "  \n").status_code == 200
    assert lire(client, "mere") == "" and not list(dossier.iterdir())


def test_brouillon_hors_fiche_et_jamais_envoye(config, vault, faux, racine):
    fiche = racine / "Projets/C1-Alpha/taches/mere.md"
    avant = fiche.read_bytes()
    with app(config, vault, faux) as c:
        poser(c, "mere", "ne part pas")
        assert c.get("/api/taches/mere/conversation", headers=H).json() == []
    assert fiche.read_bytes() == avant and faux.lances == []


def test_brouillon_au_dela_de_64_kio_refuse_sans_ecraser(client):
    poser(client, "mere", "ancien")
    r = poser(client, "mere", "é" * (brouillons.PLAFOND // 2 + 1))
    assert r.status_code == 400 and lire(client, "mere") == "ancien"
    assert poser(client, "mere", "é" * (brouillons.PLAFOND // 2)).status_code == 200


@pytest.mark.parametrize("entete", [{"X-Orch-Tache": "enfant"}, {"X-Orch-Jeton": "jeton-agent"}])
def test_brouillon_refuse_a_un_agent(client, entete):
    poser(client, "mere", "privé")
    assert poser(client, "mere", "x", **entete).status_code == 403
    assert client.get("/api/taches/mere/brouillon", headers=entete).status_code == 403
    assert lire(client, "mere") == "privé"


def test_brouillon_d_une_tache_inconnue_refuse(client, config):
    assert poser(client, "../evasion", "x").status_code in (404, 405)
    assert poser(client, "fantome", "x").status_code == 404
    assert not (config.donnees / "etat" / "brouillons").exists()


def test_brouillon_efface_avec_la_tache_supprimee(client, config, racine):
    config.vault.taches += ["Projets/*/*/taches/*.md"]
    ecrire(racine, "Projets/C1-Alpha/taches/seul.md", tache_md(titre="Seul"))
    poser(client, "seul", "orphelin")
    poser(client, "mere", "reste")
    assert client.post("/api/taches/seul/supprimer", json={}, headers=H).status_code == 200
    dossier = config.donnees / "etat" / "brouillons"
    assert [p.name for p in dossier.iterdir()] == ["mere.json"]
