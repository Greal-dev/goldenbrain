"""Paliers de complexité (`chat`, `kanban`, `complet`) : modes, rétrocompatibilité, accès des agents à la structuration.
Le tableau des sujets du palier 2 : `test_sujets.py`."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api
from orchestrateur.config import ConfigInterface, charger
from orchestrateur.moteur import Moteur

H = {"X-Orchestrateur": "1"}


@pytest.fixture
def client_paliers(config, vault, faux, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text('[serveur]\nport = 8399\n', encoding="utf-8")
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as c:
        yield c, app


def test_modes_paliers_et_retrocompatibilite(tmp_path, racine):
    for mode, attendu_palier, attendu_actif in [
        ("chat", "chat", False),
        ("kanban", "kanban", False),
        ("complet", "complet", True),
        ("simple", "complet", False),
        ("avance", "complet", True),
    ]:
        i = ConfigInterface(mode=mode)
        assert i.public()["palier"] == attendu_palier
        assert i.actif("notes") is attendu_actif

    f = tmp_path / "c.toml"
    f.write_text(f'[vault]\nracine = "{racine.as_posix()}"\ntaches = []\n[interface]\nmode = "kanban"\n', encoding="utf-8")
    c = charger(f)
    assert c.interface.mode == "kanban" and c.interface.public()["palier"] == "kanban"


def test_manager_et_agents_gardent_acces_structuration_en_chat_et_kanban(client_paliers):
    c, _ = client_paliers
    # En mode simple : INV-INTERFACE-1 reste strict même avec X-Orch-Tache.
    c.put("/api/interface", headers=H, json={"mode": "simple"})
    assert c.get("/api/vault/notes", headers={**H, "X-Orch-Tache": "mere"}).status_code == 409

    # En paliers chat et kanban : les agents (X-Orch-Tache) peuvent structurer le vault,
    # tandis que les requêtes sans X-Orch-Tache restent soumises au masquage.
    for palier in ("chat", "kanban"):
        r = c.put("/api/interface", headers=H, json={"mode": palier})
        assert r.status_code == 200 and r.json()["palier"] == palier
        assert c.get("/api/alignement", headers=H).status_code == 409
        assert c.get("/api/alignement", headers={**H, "X-Orch-Tache": "mere"}).status_code == 200
        r_lien = c.post("/api/taches/mere/liens", headers={**H, "X-Orch-Tache": "mere"},
                        json={"type": "voir_aussi", "cible": "fille"})
        assert r_lien.status_code != 409
