"""Dictée vocale, voie locale : programme réglé lancé sans shell, bornes, refus d'un agent (INV-DICTEE-1)."""

import json
import shlex
import sys

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, dictee
from orchestrateur.moteur import Moteur

H = {"X-Orchestrateur": "1"}
BASE = "http://127.0.0.1:8399"
FAUX = (
    "import json, sys, time\n"
    "journal, fichier, langue, mode = sys.argv[1:5]\n"
    "entete = open(fichier, 'rb').read(4)\n"
    "json.dump({'fichier': fichier, 'langue': langue, 'entete': entete.decode('latin-1')}, open(journal, 'w'))\n"
    "if mode == 'lent':\n    time.sleep(10)\n"
    "if mode == 'echec':\n    sys.exit(3)\n"
    "print('  bonjour à tous  ')\n"
)


@pytest.fixture
def reglage(config, tmp_path):
    script = tmp_path / "faux transcripteur.py"  # espace dans le chemin : un seul argument
    script.write_text(FAUX, encoding="utf-8")
    journal = tmp_path / "journal.json"

    def regler(mode="ok"):
        config.dictee.commande = shlex.join([sys.executable, str(script), str(journal), "{fichier}", "{langue}", mode])
        return journal
    return regler


@pytest.fixture
def client(config, vault, faux):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE) as c:
        yield c


def envoyer(c, corps=b"RIFFxxxx", **entetes):
    return c.post("/api/dictee?langue=de", content=corps, headers={**H, "Content-Type": "audio/wav", **entetes})


def test_non_regle_la_voie_locale_est_absente(client):
    assert client.get("/api/dictee").json() == {"locale": False}
    assert envoyer(client).status_code == 501


def test_succes_rend_le_texte_passe_fichier_et_langue_puis_supprime_le_fichier(client, reglage):
    journal = reglage()
    assert client.get("/api/dictee").json() == {"locale": True}
    r = envoyer(client)
    assert r.status_code == 200 and r.json() == {"texte": "bonjour à tous"}
    vu = json.loads(journal.read_text(encoding="utf-8"))
    assert vu["langue"] == "de" and vu["entete"] == "RIFF"
    assert not __import__("pathlib").Path(vu["fichier"]).exists()


def test_programme_absent_502_sans_fichier_residuel(client, config, monkeypatch, tmp_path):
    config.dictee.commande = str(tmp_path / "inexistant") + " {fichier}"
    vus = []
    monkeypatch.setattr(dictee, "arguments", lambda c, f, lg: vus.append(f) or [str(tmp_path / "inexistant"), f])
    assert envoyer(client).status_code == 502
    assert not __import__("pathlib").Path(vus[0]).exists()


def test_programme_en_echec_502(client, reglage):
    reglage("echec")
    assert envoyer(client).status_code == 502


def test_delai_depasse_504(client, reglage, monkeypatch):
    reglage("lent")
    monkeypatch.setattr(dictee, "DELAI_S", 1)
    assert envoyer(client).status_code == 504


def test_corps_trop_gros_413(client, reglage, monkeypatch):
    reglage()
    monkeypatch.setattr(dictee, "TAILLE_MAX", 100)
    assert envoyer(client, b"x" * 101).status_code == 413


def test_agent_refuse_403_en_lecture_et_en_ecriture(client, reglage):
    reglage()
    assert client.get("/api/dictee", headers={"X-Orch-Tache": "mere"}).status_code == 403
    assert envoyer(client, **{"X-Orch-Tache": "mere"}).status_code == 403
