"""Clé de tâche et gestes réservés à l'utilisateur (INV-IDENTITE-1, INV-IDENTITE-2)."""

import json
import os
import re
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from goldenbrain import __main__ as principal
from goldenbrain import api, cli, identite_agent, repetitions
from goldenbrain.moteur import Moteur

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}


@pytest.fixture
def client(config, vault, faux):
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=BASE) as c:
        yield c


def agent(config, tache="mere", sauts=0, **autres):
    return {**H, "X-Orch-Cle": identite_agent.emettre(config.donnees, tache, sauts), **autres}


def requete(qui):
    return SimpleNamespace(state=SimpleNamespace(agent=qui))


# --- la clé -------------------------------------------------------------------------------------
def test_cle_aller_retour_et_alteration_refusee(config):
    cle = identite_agent.emettre(config.donnees, "mère", 2)
    assert identite_agent.lire(config.donnees, cle) == ("mère", 2)
    version, sauts, ident, signature = cle.split(".")
    for faux_ in (f"{version}.0.{ident}.{signature}", cle[:-1], "n'importe quoi", "é.é", ""):
        assert identite_agent.lire(config.donnees, faux_) is None


@pytest.mark.skipif(os.name == "nt", reason="droits POSIX")
def test_secret_lisible_du_seul_compte(config):
    identite_agent.emettre(config.donnees, "mere")
    assert (config.donnees / "etat" / "cle_agents").stat().st_mode & 0o777 == 0o600


# --- les gestes réservés ------------------------------------------------------------------------
def test_chaque_motif_reserve_vise_une_route_reelle(client):
    """Un motif mal orthographié ne garde rien, sans que rien ne le signale."""
    routes = [(methode.upper(), re.sub(r"\{[^}]*\}", "x", chemin))
              for chemin, ops in client.app.openapi()["paths"].items() for methode in ops]
    orphelins = [r.pattern for methodes, r in identite_agent._RESERVES
                 if not any(m in methodes and r.fullmatch(c) for m, c in routes)]
    assert orphelins == []


@pytest.mark.parametrize("methode, chemin", [
    ("POST", "/api/executeurs/jetons"), ("DELETE", "/api/executeurs/jetons/x"), ("DELETE", "/api/appareils/x"),
    ("PUT", "/api/telegram"), ("POST", "/api/redemarrer"), ("PUT", "/api/interface"), ("PUT", "/api/maj-auto"),
    ("POST", "/api/manager/message"), ("POST", "/api/sujets/x/deplacer"), ("POST", "/api/validation-auto/reglage"),
    ("POST", "/api/ops/install"),
    ("POST", "/api/taches/mere/valider"), ("POST", "/api/propositions/1/accepter"),
    ("POST", "/api/installation/etapes/x"), ("PUT", "/api/conduct"), ("POST", "/api/taches/mere/agent"),
])
def test_geste_reserve_refuse_a_un_agent(client, config, methode, chemin):
    for entetes in (agent(config), {**H, "X-Orch-Tache": "mere"}):
        r = client.request(methode, chemin, json={}, headers=entetes)
        assert r.status_code == 403, (chemin, r.text)


@pytest.mark.parametrize("chemin, corps", [  # routes arrivées avec INV-HYGIENE-5 et INV-MANUELS-3
    ("/api/hygiene/fermer", {"pid": 999999}), ("/api/agents-manuels/999999/rattacher", {"tache": "mere"}),
])
def test_gestes_gardes_par_l_en_tete_restent_humains(client, config, chemin, corps):
    for entetes in (agent(config), {**H, "X-Orch-Tache": "mere"}):
        r = client.post(chemin, json=corps, headers=entetes)
        assert r.status_code == 403, r.text


def test_utilisateur_non_gene(client):
    assert client.post("/api/propositions/999/accepter", json={}, headers=H).status_code != 403
    assert client.post("/api/taches/mere/statut", json={"statut": "fait"}, headers=H).status_code == 200


def test_agent_ne_clot_pas_mais_change_un_statut_ouvert(client, config):
    r = client.post("/api/taches/mere/statut", json={"statut": "fait"}, headers=agent(config, "enfant"))
    assert r.status_code == 403
    r = client.post("/api/taches/mere/statut", json={"statut": "bloque"}, headers=agent(config, "enfant"))
    assert r.status_code == 200, r.text


def test_agent_sans_tache_reste_un_agent_pour_les_gardes_existantes(client, config):
    r = client.post("/api/manager/bouton", json={"n": 1, "choix": "oui"}, headers=agent(config, ""))
    assert r.status_code == 409, r.text


# --- identité déduite ---------------------------------------------------------------------------
def test_de_et_sauts_viennent_de_la_cle():
    corps = identite_agent.signer(requete(identite_agent.Agent(True, "mere", 2)), SimpleNamespace(de="enfant", sauts=0))
    assert (corps.de, corps.sauts) == ("mere", 3)
    corps = identite_agent.signer(requete(identite_agent.Agent(True, "", 0)), SimpleNamespace(de="", sauts=0))
    assert (corps.de, corps.sauts) == ("agent", 1)
    corps = identite_agent.signer(requete(None), SimpleNamespace(de="", sauts=0))
    assert (corps.de, corps.sauts) == ("", 0)


def test_auteur_d_une_decision():
    assert identite_agent.auteur(requete(None), "") == ""
    assert identite_agent.auteur(requete(identite_agent.Agent(True, "mere")), "") == "mere"
    assert identite_agent.auteur(requete(identite_agent.Agent(False, "")), "controleur") == "controleur"
    for sans_nom in (identite_agent.Agent(True, ""), identite_agent.Agent(False, "")):
        with pytest.raises(identite_agent.Reserve):
            identite_agent.auteur(requete(sans_nom), "")


# --- la commande des agents ----------------------------------------------------------------------
def test_orch_transmet_la_cle(monkeypatch):
    vues = []

    class Reponse:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({}).encode("utf-8")

    monkeypatch.setattr(cli.urllib.request, "urlopen", lambda req, timeout: vues.append(req) or Reponse())
    monkeypatch.setenv("ORCH_CLE", "abc")
    cli.appeler("GET", "/arbre")
    assert vues[0].get_header("X-orch-cle") == "abc"


# --- surface et droits ----------------------------------------------------------------------------
def test_documentation_d_api_fermee_hors_developpement(config, vault, faux, monkeypatch):
    for variable, attendu in ((None, 404), ("1", 200)):
        if variable:
            monkeypatch.setenv("ORCH_DOCS_API", variable)
        with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE) as c:
            assert [c.get(u).status_code for u in ("/docs", "/redoc", "/openapi.json")] == [attendu] * 3


@pytest.mark.skipif(os.name == "nt", reason="droits POSIX")
def test_etat_ferme_aux_autres_comptes(tmp_path):
    etat = tmp_path / "etat"
    (etat / "copie").mkdir(parents=True)
    for f in (etat / "a.json", etat / "copie" / "script.sh"):
        f.write_text("x", encoding="utf-8")
        f.chmod(0o755)
    principal.proteger_etat(tmp_path)
    droits = [p.stat().st_mode & 0o777 for p in (etat, etat / "a.json", etat / "copie" / "script.sh")]
    assert droits == [0o700, 0o600, 0o755]  # le script d'une copie de travail reste exécutable


@pytest.mark.parametrize("chemin", [
    "/api/redemarrer%0A", "/api/taches/mere/valider%0A", "/api/taches/mere/renvoyer", "/api/taches/mere/deriver",
    "/api/chaines/executions/mere/poursuivre", "/api/validation-auto/rouvrir", "/api/pilotage",
    "/api/accueil/cerveau/appliquer",
])
def test_autres_gestes_et_formes_de_chemin_refuses_a_un_agent(client, config, chemin):
    r = client.post(chemin, json={}, headers=agent(config))
    assert r.status_code == 403, (chemin, r.text)


@pytest.mark.parametrize("chemin, corps", [
    ("/api/lots", {"taches": ["mere"], "statut": "fait"}), ("/api/manager/bouton", {"n": 1, "choix": "oui"}),
])
def test_jeton_d_executeur_seul_reste_un_agent(client, chemin, corps):
    r = client.post(chemin, json=corps, headers={**H, "X-Orch-Jeton": "x"})
    assert r.status_code in (403, 409), r.text


def test_secret_abime_ou_demande_par_plusieurs_tours_a_la_fois(tmp_path):
    abime = tmp_path / "a" / "etat" / "cle_agents"
    abime.parent.mkdir(parents=True)
    abime.write_bytes(b"\xff" * 64)
    assert identite_agent.lire(tmp_path / "a", identite_agent.emettre(tmp_path / "a", "t")) == ("t", 0)
    with ThreadPoolExecutor(8) as ensemble:
        cles = set(ensemble.map(lambda _: identite_agent.emettre(tmp_path / "b", "t"), range(32)))
    assert len(cles) == 1


@pytest.mark.parametrize("chemin", [
    "/api/routines", "/api/routines/x/convertir", "/api/routines/x/retirer", "/api/routines/x/modifier",
    "/api/routines/x/executer", "/api/chaines", "/api/chaines/lancer", "/api/chaines/x/retirer",
])
def test_routines_et_chaines_s_ecrivent_par_l_utilisateur(client, config, chemin):
    assert client.post(chemin, json={}, headers=agent(config)).status_code == 403
    assert client.post(chemin, json={}, headers=H).status_code != 403


def test_agent_adapte_toujours_sa_chaine(client, config):
    assert client.post("/api/chaines/ajuster", json={}, headers=agent(config)).status_code != 403
    for chemin in ("/api/routines", "/api/chaines"):
        assert client.get(chemin, headers=agent(config)).status_code == 200


@pytest.mark.skipif(os.name == "nt", reason="droits POSIX")
def test_etat_des_repetitions_ferme_des_sa_creation(config):
    rep = repetitions.Repetitions(SimpleNamespace(config=config))
    for _ in range(2):
        rep._sauver()
        assert rep.chemin.stat().st_mode & 0o777 == 0o600
