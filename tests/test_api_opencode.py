"""INV-OPENCODE-1 : OpenCode proposé au premier lancement — rien sans geste humain, aucun modèle présélectionné."""

import time

import pytest
from fastapi.testclient import TestClient

from conftest import PORT
from goldenbrain import api, api_opencode, config_cles, installation, opencode_gere, premiers_pas
from goldenbrain.harnais.opencode import HarnaisOpencode
from goldenbrain.moteur import Moteur
from test_installation import Faux

H = {"X-Orchestrateur": "1"}
R = "/api/accueil/premiers-pas/opencode"


@pytest.fixture
def client(config, vault, faux, tmp_path, monkeypatch):
    monkeypatch.setenv("GB_DONNEES", str(tmp_path / "gb"))
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text("[serveur]\nport = 8399\n", encoding="utf-8")
    config.harnais = {}
    config.moteur.harnais_defaut = "claude"
    monkeypatch.setattr(api_opencode.shutil, "which", lambda c: None)
    monkeypatch.setattr(HarnaisOpencode, "decouvrir_modeles",
                        lambda self: ["opencode/big-pickle", "opencode/inconnu-free", "ollama/llama"])

    def absent(commande):
        raise FileNotFoundError(commande)

    monkeypatch.setattr(api_opencode, "resoudre", absent)
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=f"http://127.0.0.1:{PORT}") as c:
        c.config = config
        yield c


def ecrit(client) -> dict:
    return config_cles.lire(client.config.chemin)  # nommage interne : le fichier s'écrit en anglais (INV-CONFIG-1)


def test_etat_initial_sans_modele_choisi(client):
    e = client.get(R).json()
    assert e["disponible"] and e["version"] and not e["gere"] and not e["systeme"] and e["modele"] == ""
    assert e["liens"]["modeles"].startswith("https://opencode.ai/") and e["releve"]


def test_chaque_modele_porte_la_mention_de_ses_conditions(client):
    modeles = client.get(R + "/modeles").json()["modeles"]
    assert {m["id"]: m["mention"] for m in modeles} == {
        "opencode/big-pickle": "entrainement", "opencode/inconnu-free": "non_precise", "ollama/llama": "fournisseur"}
    assert not any("choisi" in m or "defaut" in m for m in modeles)  # rien n'est présélectionné


def test_choisir_exige_l_acceptation_et_un_modele_liste(client):
    assert client.post(R + "/choisir", json={"modele": "opencode/big-pickle"}, headers=H).status_code == 400
    corps = {"modele": "opencode/absent", "accepte": True}
    assert client.post(R + "/choisir", json=corps, headers=H).status_code == 400
    assert "harnais" not in ecrit(client) and client.config.harnais == {}


def test_choix_ecrit_et_remplace_un_assistant_par_defaut_absent(client):
    r = client.post(R + "/choisir", json={"modele": "ollama/llama", "accepte": True}, headers=H)
    assert r.status_code == 200 and r.json()["modele"] == "ollama/llama"
    assert ecrit(client)["harnais"]["opencode"]["modele_defaut"] == "ollama/llama"
    assert ecrit(client)["moteur"]["harnais_defaut"] == "opencode" == client.config.moteur.harnais_defaut


def test_choix_garde_un_assistant_par_defaut_present(client, monkeypatch):
    monkeypatch.setattr(api_opencode, "resoudre", lambda c: [c])
    client.post(R + "/choisir", json={"modele": "ollama/llama", "accepte": True}, headers=H)
    assert client.config.moteur.harnais_defaut == "claude" and "moteur" not in ecrit(client)


@pytest.mark.parametrize("chemin,corps", [("/telecharger", None), ("/choisir", {"modele": "ollama/llama", "accepte": True})])
def test_un_agent_ne_telecharge_ni_ne_choisit(client, monkeypatch, chemin, corps):
    monkeypatch.setattr(opencode_gere, "telecharger", lambda p=None: pytest.fail("téléchargement lancé"))
    r = client.post(R + chemin, json=corps, headers={**H, "X-Orch-Tache": "t1"})
    assert r.status_code == 403 and client.config.harnais == {}


@pytest.mark.parametrize("erreur,motif", [(None, ""), (opencode_gere.ErreurOpencode("empreinte"), "empreinte"),
                                          (OSError("coupé"), "reseau")])
def test_telechargement_suivi_jusqu_a_son_terme(client, monkeypatch, erreur, motif):
    def faux_telechargement(progres=None):
        progres(5, 10)
        if erreur:
            raise erreur

    monkeypatch.setattr(opencode_gere, "telecharger", faux_telechargement)
    client.post(R + "/telecharger", headers=H)
    for _ in range(100):
        t = client.get(R).json()["telechargement"]
        if t["etat"] != "en_cours":
            break
        time.sleep(0.02)
    assert t == {"etat": "erreur" if motif else "repos", "recu": 5, "total": 10, "motif": motif}


def test_copie_geree_sans_modele_non_pilotable_et_sans_node(monkeypatch):
    monkeypatch.setattr(opencode_gere, "est_gere", lambda exe: exe.endswith("opencode"))
    poste = Faux(presents=("python", "git", "opencode"))  # pas de Node.js
    ligne = next(a for a in premiers_pas.assistants(installation.Assistant(poste), {"opencode": 1})
                 if a["id"] == "opencode")
    assert ligne["installe"] and ligne["modele_requis"] and not ligne["pilotable"]
    ligne = next(a for a in premiers_pas.assistants(installation.Assistant(poste), {"opencode": 1}, "a/m")
                 if a["id"] == "opencode")
    assert ligne["pilotable"] and not ligne["modele_requis"]
