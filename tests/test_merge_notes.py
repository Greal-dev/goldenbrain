"""Regroupement de notes en un document : brouillon, validation, annulation (INV-REGRDOC-1, -2).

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
P = "/api/vault/note/regroupement"


@pytest.fixture
def client(config, vault, faux, racine):
    ecrire(racine, "Notes/a.md", "# A\nvoir [[b]]\n")
    ecrire(racine, "Notes/b.md", "# B\n")
    ecrire(racine, "Notes/ailleurs.md", "# Ailleurs\nrenvoie vers [[a]]\n")
    config.notes = ConfigNotes(exclure=["Prive"], ttl_s=0.2)
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=BASE) as c:
        yield c


def _brouillon(client, paths=("Notes/a.md", "Notes/b.md"), title="Fusion"):
    return client.post(f"{P}/brouillon", json={"paths": list(paths), "title": title}, headers=H)


def test_brouillon_ne_touche_rien(client, racine, config):
    r = _brouillon(client)
    assert r.status_code == 200, r.text
    assert (racine / "Notes" / "a.md").is_file() and (racine / "Notes" / "b.md").is_file()
    assert not (racine / "Notes" / "Fusion.md").exists()
    assert (config.donnees / "regroupements" / f"{r.json()['id']}.json").is_file()


def test_brouillon_refuse_une_seule_note(client):
    assert _brouillon(client, paths=("Notes/a.md",)).status_code >= 400


def test_brouillon_refuse_une_note_archivee(client, racine):
    ecrire(racine, "Archives/x.md", "# X\n")
    assert _brouillon(client, paths=("Notes/a.md", "Archives/x.md")).status_code >= 400


def test_annuler_supprime_le_brouillon_seulement(client, racine, config):
    ident = _brouillon(client).json()["id"]
    r = client.post(f"{P}/annuler", json={"id": ident}, headers=H)
    assert r.status_code == 200, r.text
    assert not (config.donnees / "regroupements" / f"{ident}.json").exists()
    assert (racine / "Notes" / "a.md").is_file()


def test_valider_range_les_sources_et_reecrit_les_citations_externes(client, racine, config):
    ident = _brouillon(client).json()["id"]
    r = client.post(f"{P}/valider", json={"id": ident}, headers=H)
    assert r.status_code == 200, r.text
    assert (racine / "Notes" / "Fusion.md").is_file()
    assert not (racine / "Notes" / "a.md").exists()
    assert not (racine / "Notes" / "b.md").exists()
    assert (racine / "Archives" / "regroupes").is_dir()
    ailleurs = (racine / "Notes" / "ailleurs.md").read_text(encoding="utf-8")
    assert "[[Fusion]]" in ailleurs and "[[a]]" not in ailleurs
    journal = (config.donnees / "journal" / "regroupements.jsonl").read_text(encoding="utf-8")
    entry = json.loads(journal.splitlines()[-1])
    assert entry["cible"] == "Notes/Fusion.md" and entry["quoi"] == "regroupement-document"
    assert "Notes/ailleurs.md" in entry["reecrits"]


def test_valider_bloque_si_une_source_a_change(client, racine):
    ident = _brouillon(client).json()["id"]
    ecrire(racine, "Notes/a.md", "# A modifiée après coup\n")
    r = client.post(f"{P}/valider", json={"id": ident}, headers=H)
    assert r.status_code == 409
    assert (racine / "Notes" / "a.md").is_file()
    assert not (racine / "Notes" / "Fusion.md").exists()


def test_valider_bloque_si_la_destination_existe(client, racine):
    ident = _brouillon(client).json()["id"]
    ecrire(racine, "Notes/Fusion.md", "# Déjà là\n")
    r = client.post(f"{P}/valider", json={"id": ident}, headers=H)
    assert r.status_code == 409
    assert (racine / "Notes" / "a.md").is_file()


def test_agent_refuse_brouillon_validation_et_annulation(client, racine):
    agent = {**H, "X-Orch-Tache": "t1"}
    assert _brouillon(client).status_code == 200
    r = client.post(f"{P}/brouillon", json={"paths": ["Notes/a.md", "Notes/b.md"], "title": "F"}, headers=agent)
    assert r.status_code == 403
    assert client.post(f"{P}/valider", json={"id": "absent"}, headers=agent).status_code == 403
    assert client.post(f"{P}/annuler", json={"id": "absent"}, headers=agent).status_code == 403
    assert (racine / "Notes" / "a.md").is_file()
