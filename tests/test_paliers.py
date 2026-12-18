"""Paliers de complexité (`chat`, `kanban`, `tree` = palier 3 « Arbre », `complet` = palier 4) : modes, rétrocompatibilité, accès des agents à la structuration.
Le tableau des sujets du palier 2 : `test_sujets.py`."""

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api
from goldenbrain.config import ConfigInterface, charger
from goldenbrain.moteur import Moteur

H = {"X-Orchestrateur": "1"}


@pytest.fixture
def client_paliers(config, vault, faux, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text('[serveur]\nport = 8399\n', encoding="utf-8")
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as c:
        yield c, app


def test_mode_et_palier_sont_deux_champs_distincts():
    for mode, actif in (("simple", False), ("avance", True)):
        for palier in ("chat", "kanban", "tree", "complet"):
            i = ConfigInterface(mode=mode, palier=palier)
            assert (i.mode, i.palier, i.actif("notes")) == (mode, palier, actif)
            assert i.public()["mode"] == mode and i.public()["palier"] == palier
    assert ConfigInterface().palier == "complet"
    with pytest.raises(ValueError):
        ConfigInterface(palier="zen")


@pytest.mark.parametrize("ancien", ["chat", "kanban", "tree", "complet"])
def test_ancienne_config_ou_mode_vaut_un_palier(tmp_path, racine, ancien):
    # Rétrocompatibilité : `mode = "chat"` d'avant la séparation → palier lu, Simple/Avancé retombe à « avance ».
    f = tmp_path / "c.toml"
    f.write_text(f'[vault]\nracine = "{racine.as_posix()}"\ntaches = []\n[interface]\nmode = "{ancien}"\n', encoding="utf-8")
    i = charger(f).interface
    assert (i.mode, i.palier) == ("avance", ancien) and i.actif("notes") is True


def test_choisir_un_palier_ne_touche_ni_le_mode_ni_les_familles(client_paliers):
    c, app = client_paliers
    c.put("/api/interface", headers=H, json={"mode": "simple"})
    c.put("/api/interface", headers=H, json={"familles": {"notes": True}})
    for palier in ("chat", "kanban", "tree", "complet"):
        r = c.put("/api/interface", headers=H, json={"palier": palier}).json()
        assert r["palier"] == palier and r["mode"] == "simple" and r["familles"]["notes"] is True
        assert r["familles"]["equipe"] is False
    # Et inversement : changer Simple/Avancé garde le palier.
    c.put("/api/interface", headers=H, json={"palier": "kanban"})
    r = c.put("/api/interface", headers=H, json={"mode": "avance"}).json()
    assert r["palier"] == "kanban" and r["mode"] == "avance"
    assert c.put("/api/interface", headers=H, json={"palier": "zen"}).status_code == 400


def test_palier_persiste_dans_config_toml(client_paliers, config):
    c, _ = client_paliers
    c.put("/api/interface", headers=H, json={"palier": "chat"})
    toml = config.chemin.read_text(encoding="utf-8")
    assert 'mode = "avance"' in toml and 'tier = "chat"' in toml  # INV-CONFIG-1 : clé neuve, nom anglais


def test_palier_n_ouvre_ni_ne_ferme_aucune_famille_pour_les_agents(client_paliers):
    c, _ = client_paliers
    agent = {**H, "X-Orch-Tache": "mere"}
    # Simple : strict, palier sans effet (INV-INTERFACE-1).
    c.put("/api/interface", headers=H, json={"mode": "simple"})
    for palier in ("chat", "kanban", "tree", "complet"):
        c.put("/api/interface", headers=H, json={"palier": palier})
        assert c.get("/api/vault/notes", headers=agent).status_code == 409
    # Avancé : ouvert pour tous, quel que soit le palier.
    c.put("/api/interface", headers=H, json={"mode": "avance"})
    for palier in ("chat", "kanban", "tree", "complet"):
        c.put("/api/interface", headers=H, json={"palier": palier})
        assert c.get("/api/alignement", headers=H).status_code == 200
        assert c.get("/api/alignement", headers=agent).status_code == 200
