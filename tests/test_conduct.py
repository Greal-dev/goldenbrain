"""INV-CONDUCT-1, INV-CONDUCT-2 : agents de conduite — résolution, consigne au tour suivant, routes et amorçage."""

import pytest
from fastapi.testclient import TestClient

from conftest import ecrire, tache_md
from goldenbrain import api, config_cles, conduct
from goldenbrain.equipe import normaliser_persona, s_applique
from goldenbrain.moteur import Moteur
from test_api import BASE, H

T = "Projets/C1-Alpha/taches/"
CONDUITE = {"developpeur", "architecte", "consultant-strategie", "redacteur", "analyste"}
FICHE = {"fait": "x", "situation": "", "reste": "", "prochain_pas": "", "sous_taches": []}


@pytest.fixture
def client(config, vault, racine, faux, tmp_path):
    config.interface.mode = "avance"  # la famille équipe est ouverte
    cfg = tmp_path / "config.toml"
    cfg.write_text('[vault]\nracine = "x"\n', encoding="utf-8")
    config.chemin = cfg
    ecrire(racine, T + "libre.md", tache_md("a-faire", titre="Libre"))
    ecrire(racine, T + "dev.md", tache_md("a-faire", titre="Dev", extra="agent: developpeur\n"))
    m = Moteur(config, vault, {"faux": faux})
    with TestClient(api.creer_app(config, m), base_url=BASE) as c:
        c.moteur = m
        yield c


def activer(client, ident, **extra):
    corps = {"nom": ident.capitalize(), "actif": True, "conduct": True, "declenchement": "a-la-demande",
             "mandat": f"Mandat {ident}.", "focus": f"Focus {ident}.", **extra}
    assert client.put(f"/api/equipe/{ident}", headers=H, json=corps).status_code == 200


def test_amorcage_cinq_agents_inactifs_et_aucun_regard_de_conduite(client):
    agents = {a["id"]: a for a in client.get("/api/conduct").json()["agents"]}
    assert set(agents) == CONDUITE and not any(a["actif"] for a in agents.values())
    assert agents["developpeur"]["subagents"] is True and agents["architecte"]["subagents"] is False
    assert not {p["id"] for p in client.get("/api/equipe").json() if p["conduct"]} - CONDUITE


def test_fiche_agent_l_emporte_sur_le_defaut():
    assert conduct.agent_of({"agent": "architecte"}, "redacteur") == "architecte"
    assert conduct.agent_of({}, "redacteur") == "redacteur"
    assert conduct.agent_of({"agent": " "}, "") == ""


def test_agent_inactif_ou_introuvable_consigne_vide(client):
    cfg, equipe = client.moteur.config, client.moteur.revues.equipe
    # developpeur est amorcé mais inactif : consigne vide, sans erreur ; « absent » n'existe pas
    assert conduct.instruction(cfg, {"agent": "developpeur"}, equipe) == ""
    assert conduct.instruction(cfg, {"agent": "absent"}, equipe) == ""


def test_consigne_au_tour_suivant_sans_nouvelle_session(client):
    activer(client, "developpeur", subagents=True)
    base = client.moteur._consigne("libre")
    r = client.post("/api/taches/libre/agent", headers=H, json={"agent": "developpeur"})
    assert r.status_code == 200 and r.json()["frontmatter"]["agent"] == "developpeur"
    c = client.moteur._consigne("libre")
    assert c.startswith(base) and "Developpeur" in c and "Mandat developpeur." in c and "sous-agents" in c
    client.post("/api/taches/libre/agent", headers=H, json={"agent": None})
    assert client.moteur._consigne("libre") == base


def test_sans_agent_de_conduite_pour_un_regard_ou_une_tache_inactive(client):
    client.moteur.config.equipe.default_agent = ""
    assert client.post("/api/taches/libre/agent", headers=H, json={"agent": "analyste"}).status_code == 400
    assert client.post("/api/taches/libre/agent", headers=H, json={"agent": "rssi"}).status_code == 400


def test_defaut_s_applique_sans_agent_propre_et_se_regle(client):
    activer(client, "redacteur")
    r = client.put("/api/conduct", headers=H, json={"default": "redacteur"})
    assert r.status_code == 200 and r.json()["default"] == "redacteur"
    assert config_cles.lire(client.moteur.config.chemin)["equipe"]["default_agent"] == "redacteur"
    assert "Redacteur" in client.moteur._consigne("libre")
    assert client.put("/api/conduct", headers=H, json={"default": "analyste"}).status_code == 400


def test_persona_de_conduite_n_est_jamais_un_regard():
    p = normaliser_persona("x", {"actif": True, "conduct": True, "declenchement": "toujours"})
    assert s_applique(p, "Préparer", FICHE, "C1", "Projets/C1-Alpha") is False


def test_mode_simple_ferme_la_conduite(client):
    activer(client, "developpeur")
    client.moteur.config.equipe.default_agent = "developpeur"
    assert "Developpeur" in client.moteur._consigne("libre")
    client.moteur.config.interface.mode = "simple"  # famille équipe fermée : consigne vide
    assert "Developpeur" not in client.moteur._consigne("libre")
    assert client.post("/api/taches/libre/agent", headers=H, json={"agent": "developpeur"}).status_code == 409


def test_agent_retire_n_est_pas_retabli_au_demarrage(client, config, vault, faux):
    assert client.delete("/api/equipe/analyste", headers=H).status_code == 204
    Moteur(config, vault, {"faux": faux})
    assert not (config.donnees / "equipe" / "analyste.md").exists()
    assert (config.donnees / "equipe" / "_retires" / "analyste.md").is_file()


@pytest.mark.parametrize("code", ["en", "de", "es"])
def test_consigne_servie_dans_la_langue_reglee(code):
    from goldenbrain import langues
    fr = langues.t("serveur.conduct.consigne", nom="N", mandat="M", focus="F")
    try:
        langues.regler(code)
        x = langues.t("serveur.conduct.consigne", nom="N", mandat="M", focus="F")
    finally:
        langues.regler("fr")
    assert x != fr and "N" in x and "M" in x and "F" in x
