"""Suppression d'une note : aperçu, rangement dans les archives, refus (INV-SUPPR-2).

Vault temporaire et harnais factice (conftest) ; jamais de vrai vault.
"""

import json

import pytest
from fastapi.testclient import TestClient

from conftest import ecrire
from goldenbrain import api
from goldenbrain.config import ConfigNotes
from goldenbrain.moteur import Moteur

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}


@pytest.fixture
def client(config, vault, faux, racine):
    ecrire(racine, "Notes/Accueil.md", "# Accueil\nvoir [[b]]\n")
    ecrire(racine, "Notes/b.md", "# B\n")
    ecrire(racine, "Notes/seule.md", "# Seule\n")
    config.notes = ConfigNotes(exclure=["Prive"], ttl_s=0.2)
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=BASE) as c:
        yield c


def test_apercu_liste_les_citants_et_l_archive_sans_rien_modifier(client, racine):
    d = client.get("/api/vault/note/suppression?chemin=Notes/b.md", headers=H).json()
    assert d["cites_par"] == ["Notes/Accueil.md"]
    assert d["archive"].startswith("Archives/supprimes/") and d["archive"].endswith("Notes/b.md")
    assert (racine / "Notes" / "b.md").is_file()


def test_supprimer_range_la_note_sans_reecrire_les_citations(client, racine, config):
    avant = (racine / "Notes" / "Accueil.md").read_text(encoding="utf-8")
    r = client.post("/api/vault/note/supprimer", json={"chemin": "Notes/b.md"}, headers=H)
    assert r.status_code == 200, r.text
    archive = r.json()["archive"]
    assert not (racine / "Notes" / "b.md").exists()
    assert (racine / archive).read_text(encoding="utf-8") == "# B\n"
    assert (racine / "Notes" / "Accueil.md").read_text(encoding="utf-8") == avant  # lien mort, non réécrit


def test_supprimer_journalise_le_geste(client, config):
    client.post("/api/vault/note/supprimer", json={"chemin": "Notes/seule.md"}, headers=H)
    lignes = (config.donnees / "journal" / "suppressions.jsonl").read_text(encoding="utf-8").splitlines()
    dernier = json.loads(lignes[-1])
    assert dernier["quoi"] == "note" and dernier["cible"] == "Notes/seule.md"
    assert dernier["archive"].endswith("Notes/seule.md")


def test_supprimer_refuse_un_agent(client, racine):
    r = client.post("/api/vault/note/supprimer", json={"chemin": "Notes/seule.md"},
                    headers={**H, "X-Orch-Tache": "t1"})
    assert r.status_code == 403
    assert (racine / "Notes" / "seule.md").is_file()


def test_supprimer_refuse_d_ecraser_une_archive_existante(client, racine):
    client.post("/api/vault/note/supprimer", json={"chemin": "Notes/seule.md"}, headers=H)
    ecrire(racine, "Notes/seule.md", "# Nouvelle\n")
    r = client.post("/api/vault/note/supprimer", json={"chemin": "Notes/seule.md"}, headers=H)
    assert r.status_code == 409  # même jour : la destination existe déjà, rien n'est écrasé
    assert (racine / "Notes" / "seule.md").read_text(encoding="utf-8") == "# Nouvelle\n"


def test_supprimer_note_absente_renvoie_404(client):
    r = client.post("/api/vault/note/supprimer", json={"chemin": "Notes/fantome.md"}, headers=H)
    assert r.status_code == 404
