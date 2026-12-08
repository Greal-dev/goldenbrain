"""Dictée vocale, voie locale : programme réglé lancé sans shell, bornes, refus d'un agent (INV-DICTEE-1)."""

import json
import shlex
import sys
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, api_executeurs, dictee
from orchestrateur.moteur import Moteur

H = {"X-Orchestrateur": "1"}
BASE = "http://127.0.0.1:8399"
FAUX = (
    "import json, sys, time\n"
    "sys.stdout.reconfigure(encoding='utf-8')\n"  # Windows : sans cela, « à » sort en cp1252 et le parent lit du UTF-8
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


# --- Section « Dictée » des Réglages : état, enregistrement dans config.toml, essai (INV-DICTEE-1) ---

def test_reglage_dit_l_etat_puis_enregistre_la_commande_dans_config_toml(client, config, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text("# mes réglages\n[dictee]\ncommande = \"\"\n\n[autre]\ncle = 1\n", encoding="utf-8")
    assert client.get("/api/dictee/reglage").json() == {"commande": "", "locale": False, "programme": False}
    commande = f"'{Path(sys.executable).as_posix()}' -c 'print(1)' {{fichier}}"  # l’antislash est refusé dans config.toml (INV-DICTEE-1)
    r = client.put("/api/dictee/reglage", json={"commande": f"  {commande} "}, headers=H)
    assert r.status_code == 200 and r.json() == {"commande": commande, "locale": True, "programme": True}
    texte = config.chemin.read_text(encoding="utf-8")
    assert texte.startswith("# mes réglages") and "[autre]\ncle = 1" in texte
    assert tomllib.loads(texte)["dictee"]["commande"] == commande
    assert client.get("/api/dictee").json() == {"locale": True}


def test_reglage_programme_introuvable_est_signale(client):
    r = client.put("/api/dictee/reglage", json={"commande": "programme-qui-n-existe-pas {fichier}"}, headers=H)
    assert r.json() == {"commande": "programme-qui-n-existe-pas {fichier}", "locale": True, "programme": False}


def test_reglage_refuse_guillemet_double_et_barre_inverse_sans_rien_ecrire(client, config, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text("[dictee]\ncommande = \"\"\n", encoding="utf-8")
    for mauvaise in ('"C:/a b/w.exe" {fichier}', "C:\\w\\w.exe {fichier}", "w {fichier}\nx = 1"):
        assert client.put("/api/dictee/reglage", json={"commande": mauvaise}, headers=H).status_code == 400
    assert config.chemin.read_text(encoding="utf-8") == "[dictee]\ncommande = \"\"\n"
    assert config.dictee.commande == ""


def test_tester_lance_la_commande_sur_une_seconde_de_silence(client, reglage):
    journal = reglage()
    r = client.post("/api/dictee/tester?langue=es", json={}, headers=H)  # vide : la commande enregistrée
    assert r.status_code == 200 and r.json()["texte"] == "bonjour à tous" and r.json()["duree"] >= 0
    vu = json.loads(journal.read_text(encoding="utf-8"))
    assert vu["langue"] == "es" and vu["entete"] == "RIFF"


def test_tester_une_commande_non_enregistree_sans_l_ecrire(client, config):
    commande = shlex.join([sys.executable, "-c", "print('essai')", "{fichier}"])
    r = client.post("/api/dictee/tester", json={"commande": commande}, headers=H)
    assert r.json()["texte"] == "essai" and config.dictee.commande == ""


def test_tester_en_echec_ou_sans_commande(client, reglage):
    assert client.post("/api/dictee/tester", json={}, headers=H).status_code == 501
    reglage("echec")
    assert client.post("/api/dictee/tester", json={}, headers=H).status_code == 502


def test_reglage_et_essai_refuses_a_un_agent_et_a_un_appareil_distant(client, config, monkeypatch):
    agent = {**H, "X-Orch-Tache": "mere"}
    assert client.get("/api/dictee/reglage", headers=agent).status_code == 403
    assert client.put("/api/dictee/reglage", json={"commande": "x"}, headers=agent).status_code == 403
    assert client.post("/api/dictee/tester", json={"commande": "x"}, headers=agent).status_code == 403
    vus = []
    monkeypatch.setattr(dictee, "tester", lambda *a: vus.append(a))
    monkeypatch.setattr(api_executeurs, "distante", lambda config, request: True)  # admis par la garde des appareils
    monkeypatch.setattr(api.api_appareils, "refus", lambda *a: None)
    assert client.put("/api/dictee/reglage", json={"commande": "x"}, headers=H).status_code == 403
    assert client.post("/api/dictee/tester", json={"commande": "x"}, headers=H).status_code == 403
    assert config.dictee.commande == "" and not vus
