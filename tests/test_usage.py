"""INV-USAGE-1, INV-USAGE-2 : journal d'usage local (réglage, liste blanche, contenu, purge, résumé, API)."""

import json

from fastapi.testclient import TestClient

from goldenbrain import api, usage
from goldenbrain.config import ConfigUsage
from goldenbrain.moteur import Moteur

H = {"X-Orchestrateur": "1"}


def lignes(journal):
    return [json.loads(x) for f in sorted(journal.dossier.glob("usage-*.jsonl")) for x in f.read_text(encoding="utf-8").splitlines()]


def test_desactive_n_ecrit_rien(tmp_path):
    j = usage.UsageLog(tmp_path, "desactive")
    assert j.record([{"geste": "clic"}], "interface") == 0
    assert not j.dossier.exists()


def test_gestes_sans_contenu_et_gestes_contenu_avec(tmp_path):
    texte = "x" * 5000
    usage.UsageLog(tmp_path, "gestes").record([{"geste": "envoi", "contenu": texte}], "interface")
    assert "contenu" not in lignes(usage.UsageLog(tmp_path, "gestes"))[0]
    j = usage.UsageLog(tmp_path, "gestes_contenu")
    j.record([{"geste": "envoi", "contenu": texte}], "interface")
    assert len(lignes(j)[-1]["contenu"]) == usage.CONTENT_LIMIT


def test_liste_blanche_et_geste_invalide_refuse(tmp_path):
    j = usage.UsageLog(tmp_path, "gestes")
    n = j.record([{"geste": "clic", "cookie": "secret", "statut": 200},
                     {"geste": "<script>"}, {"pas": "un geste"}], "interface")
    assert n == 1
    ligne = lignes(j)[0]
    assert set(ligne) == {"t", "origine", "geste", "statut"}


def test_purge_retire_l_ancien_et_garde_le_recent(tmp_path):
    j = usage.UsageLog(tmp_path, "gestes")
    j.record([{"geste": "recent"}], "interface")
    fichier = next(j.dossier.glob("usage-*.jsonl"))
    ancien = json.dumps({"t": "2020-01-01T00:00:00", "origine": "interface", "geste": "vieux"})
    fichier.write_text(ancien + "\n" + fichier.read_text(encoding="utf-8"), encoding="utf-8")
    assert j.purge(30) == 1
    assert [x["geste"] for x in lignes(j)] == ["recent"]


def test_resume_compte_gestes_parcours_et_frictions(tmp_path):
    j = usage.UsageLog(tmp_path, "gestes")
    j.record([{"geste": "ecran", "ecran": "accueil", "duree_ms": 4000},
                 {"geste": "ecran", "ecran": "taches", "duree_ms": 2000},
                 {"geste": "retour"}, {"geste": "clic relancer tache"}], "interface")
    r = usage.resumer(j, 30)
    assert r["evenements"] == 4
    assert r["parcours"] == [("accueil → taches", 1)]
    assert r["frictions"] == {"retours_arriere": 1, "annulations_relances": 1}


def test_routes_reglage_reception_et_purge(config, tmp_path):
    config.usage = ConfigUsage(mode="desactive")
    with TestClient(api.creer_app(config, Moteur(config)), base_url=f"http://127.0.0.1:{config.port}") as c:
        assert c.get("/api/usage/reglage").json() == {"mode": "desactive"}
        assert c.put("/api/usage/reglage", json={"mode": "n_importe"}, headers=H).status_code in (400, 422)  # refus de validation
        assert c.put("/api/usage/reglage", json={"mode": "gestes"}, headers=H).json() == {"mode": "gestes"}
        assert c.post("/api/usage/evenements", json={"events": [{"geste": "clic bouton"}]}, headers=H).json() == {"consignes": 1}
        assert c.post("/api/usage/purge", json={"days": 0}, headers=H).status_code in (400, 422)
        assert c.post("/api/usage/purge", json={"days": 30}, headers=H).json() == {"supprimees": 0}


def test_gestes_d_api_consignes_hors_routes_usage(config):
    config.usage = ConfigUsage(mode="gestes")
    with TestClient(api.creer_app(config, Moteur(config)), base_url=f"http://127.0.0.1:{config.port}") as c:
        c.post("/api/etoile/usage", json={"secondes": 60}, headers=H)
        c.post("/api/usage/evenements", json={"events": []}, headers=H)
    gestes = [x for x in lignes(usage.UsageLog(config.donnees, "gestes")) if x["origine"] == "serveur"]
    assert [g["geste"] for g in gestes] == ["POST /api/etoile/usage"]
    assert gestes[0]["statut"] == 200


def test_commande_usage_sans_option_config_utilise_la_config_par_defaut(monkeypatch, tmp_path, capsys):
    # Régression : `orch usage` sans --config plantait (AttributeError sur a.config).
    from types import SimpleNamespace

    from goldenbrain import usage_cli

    recu = []

    def charger(chemin=None):
        recu.append(chemin)
        return SimpleNamespace(donnees=tmp_path, usage=SimpleNamespace(mode="desactive"))

    monkeypatch.setattr(usage_cli.configuration, "charger", charger)
    assert usage_cli.command(SimpleNamespace(since=30, format="md", purge=None, config=None)) == 0
    assert recu == [None]
    assert capsys.readouterr().out
