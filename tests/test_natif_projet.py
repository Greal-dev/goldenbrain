"""INV-NATIF-1 pour un projet : `POST /api/pilotage/natif` ouvre la conversation du projet au terminal."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, pilotage
from orchestrateur.config_distant import ConfigDistant, ConfigExecuteurs
from orchestrateur.moteur import Moteur
from test_natif import faux_natif, onglet  # noqa: F401  (fixtures partagées : harnais et terminal factices)

H = {"X-Orchestrateur": "1"}
PROJET = "Projets/C1-Alpha"
CORPS = {"noeud": PROJET}


@pytest.fixture
def client(config, vault, faux_natif, onglet, tmp_path):
    onglet["ferme"] = asyncio.Event()  # l'onglet reste ouvert tant que le test ne le ferme pas
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text("[serveur]\nport = 8399\n", encoding="utf-8")
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux_natif}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as c:
        yield c


def test_ouvre_la_conversation_du_projet_creee_au_besoin_dans_son_dossier(client, config, onglet, tmp_path):
    code = tmp_path / "code"
    code.mkdir()
    assert client.put("/api/dossier-travail", json={"conteneur": PROJET, "dossier": str(code)}, headers=H).status_code == 200
    r = client.post("/api/pilotage/natif", headers=H, json=CORPS)
    assert r.status_code == 200, r.text
    ident = r.json()["tache"]
    assert client.get(f"/api/pilotage?noeud={PROJET}").json()["tache"] == ident
    titre, dossier, argv = onglet["onglets"][0]
    assert titre == "Pilotage — Alpha" and dossier == str(code) and argv[-2] == "natif"
    spec = json.loads((config.donnees / f"etat/natif/{ident}.json").read_text("utf-8"))
    assert spec["argv"][1] == "--session-id" and spec["env"]["ORCH_TACHE"] == ident
    assert "Descendance" in spec["argv"][4]  # INV-PILOTAGE-2 : amorçage de la conversation neuve
    assert client.get(f"/api/taches/{ident}").json()["frontmatter"]["session"] == r.json()["session"]


def test_deja_ouverte_refusee(client, onglet):
    assert client.post("/api/pilotage/natif", headers=H, json=CORPS).status_code == 200
    assert client.post("/api/pilotage/natif", headers=H, json=CORPS).status_code == 409
    assert len(onglet["onglets"]) == 1


def test_seance_en_cours_refuse_l_ouverture(client, faux_natif, onglet):
    faux_natif.scenario = ["attendre"]  # le tour ne finit pas
    client.post("/api/pilotage", headers=H, json={**CORPS, "texte": "bonjour"})
    r = client.post("/api/pilotage/natif", headers=H, json=CORPS)
    assert r.status_code == 409 and "séance de travail" in r.json()["detail"]
    assert not onglet["onglets"]


def test_noeud_inconnu_400(client):
    assert client.post("/api/pilotage/natif", headers=H, json={"noeud": "Projets/Nul-Part"}).status_code == 400


def test_agent_refuse_403(client, onglet):
    r = client.post("/api/pilotage/natif", headers={**H, "X-Orch-Tache": "mere"}, json=CORPS)
    assert r.status_code == 403 and not onglet["onglets"]


def test_appareil_distant_refuse_403(config, vault, faux_natif, onglet):
    from test_appareils import appairer, ECOUTE
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux_natif})))
    assert tel.post("/api/pilotage/natif", headers=H, json=CORPS).status_code == 403
    assert not onglet["onglets"]


def test_fermeture_rend_la_main_au_projet(config, vault, faux_natif, onglet):
    async def scenario():
        onglet["ferme"] = asyncio.Event()
        m = Moteur(config, vault, {"faux": faux_natif})
        r = m.natif.ouvrir(pilotage.ouvrir(m, PROJET))
        etat = m.soumettre(r["tache"], "message pendant le terminal")
        ouvert = m.natif.ouvert(r["tache"]) is not None
        onglet["ferme"].set()
        for _ in range(50):
            await asyncio.sleep(0)
        return m, r, etat, ouvert

    m, r, etat, ouvert = asyncio.run(scenario())
    assert etat == "en_file" and ouvert and m.natif.ouvert(r["tache"]) is None  # INV-NATIF-1 : verrou levé
