"""Compagnon mobile (INV-COMPAGNON-1, INV-PWA-2) : instantané en liste blanche, ETag et 304,
refus sans appareil appairé, indicateur `hors_ligne` posé par la configuration."""

import json

from fastapi.testclient import TestClient

from conftest import PORT, ecrire, tache_md
from test_appareils import ECOUTE, DISTANT, H, appairer, poste  # noqa: F401  (fixture)
from goldenbrain import api, compagnon
from goldenbrain.config import ConfigDistant, ConfigExecuteurs
from goldenbrain.moteur import Moteur

URL = "/api/compagnon/instantane"
VAULT_RETOUR = "retour-humain"
SECRET = "SECRET-CORPS-DE-FICHE"


def _monde(racine):
    ecrire(racine, "Projets/C1-Alpha/taches/question.md",
           tache_md(statut=VAULT_RETOUR, extra=f"commentaire: Faut-il publier ?\n", titre="À trancher")
           .replace("Corps.", f"{SECRET} chemin /srv/prive/x"))


def _local(config, vault, faux, **distant):
    config.distant = ConfigDistant(**distant)
    return api.creer_app(config, Moteur(config, vault, {"faux": faux}))


def test_instantane_liste_blanche_sans_corps_ni_chemin(config, vault, faux, racine):
    _monde(racine)
    with TestClient(_local(config, vault, faux), base_url=f"http://127.0.0.1:{PORT}") as c:
        r = c.get(URL)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    j = r.json()
    assert {"arbre", "decisions", "travaux", "empreinte", "genere", "ttl_s", "hors_ligne", "tronque"} <= set(j)
    texte = json.dumps(j, ensure_ascii=False)
    assert SECRET not in texte and "/srv/prive" not in texte and str(racine) not in texte
    assert any(n["titre"] == "Mère" and n["parent"] for n in j["arbre"])
    assert all(set(n) <= {"parent", *compagnon.CHAMPS_NOEUD} for n in j["arbre"])
    d = [x for x in j["decisions"] if x["titre"] == "À trancher"]
    assert d and d[0]["question"] == "Faut-il publier ?" and d[0]["genre"] == "reponse"
    assert j["hors_ligne"] is False and j["ttl_s"] == 7 * 86400


def test_etag_304_puis_changement(config, vault, faux, racine):
    with TestClient(_local(config, vault, faux), base_url=f"http://127.0.0.1:{PORT}") as c:
        etag = c.get(URL).headers["etag"]
        r = c.get(URL, headers={"If-None-Match": etag})
        assert r.status_code == 304 and r.content == b"" and r.headers["etag"] == etag
        _monde(racine)
        vault._index = None  # l'index en mémoire ne doit pas masquer la tâche neuve
        r = c.get(URL, headers={"If-None-Match": etag})
        assert r.status_code == 200 and r.headers["etag"] != etag


def test_arbre_tronque_et_decisions_bornees(config, vault, faux, monkeypatch):
    monkeypatch.setattr(compagnon, "NOEUDS_MAX", 3)
    with TestClient(_local(config, vault, faux), base_url=f"http://127.0.0.1:{PORT}") as c:
        j = c.get(URL).json()
    assert len(j["arbre"]) == 3 and j["tronque"] is True


def test_hors_ligne_suit_la_configuration(config, vault, faux):
    with TestClient(_local(config, vault, faux, hors_ligne=True), base_url=f"http://127.0.0.1:{PORT}") as c:
        assert c.get(URL).json()["hors_ligne"] is True


def test_appareil_non_appaire_refuse_appaire_admis_revoque_refuse(poste):
    with TestClient(poste, base_url=DISTANT) as anonyme:
        assert anonyme.get(URL).status_code == 401
    tel = appairer(poste)
    r = tel.get(URL)
    assert r.status_code == 200 and r.json()["arbre"]
    with TestClient(poste, base_url=f"http://127.0.0.1:{PORT}") as local:
        ident = local.get("/api/appareils").json()["appareils"][0]["id"]
        assert local.delete(f"/api/appareils/{ident}", headers=H).status_code == 200
    assert tel.get(URL).status_code == 401


def _validation_factice(monkeypatch):
    ligne = {"id": "v1", "genre": "validation", "libelle": "À valider", "tache": "t1", "titre": "Livrée", "projet": "P",
             "question": "", "echeance": None, "retard": False, "fait": "x" * 300}
    monkeypatch.setattr(compagnon.decisions, "rassembler", lambda moteur: {"decisions": [ligne]})


def test_resume_absent_par_defaut_court_si_active(config, vault, faux, monkeypatch):
    _validation_factice(monkeypatch)
    with TestClient(_local(config, vault, faux), base_url=f"http://127.0.0.1:{PORT}") as c:
        j = c.get(URL).json()
    assert j["decisions"] and all("resume" not in d for d in j["decisions"])  # INV-COMPAGNON-1 : rien ne sort sans réglage
    with TestClient(_local(config, vault, faux, resume=True), base_url=f"http://127.0.0.1:{PORT}") as c:
        r = c.get(URL)
    assert r.headers["cache-control"] == "no-store"
    assert len(r.json()["decisions"][0]["resume"]) <= compagnon.RESUME_MAX


def test_recentes_ouvertes_etiquetees_recent_seulement(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/r-vieille.md", tache_md(extra="etiquettes: [recent]\nupdated: 2026-01-01\n", titre="Vieille"))
    ecrire(racine, "Projets/C1-Alpha/taches/r-neuve.md", tache_md(extra="etiquettes: [recent]\nupdated: 2026-11-01\n", titre="Neuve"))
    ecrire(racine, "Projets/C1-Alpha/taches/r-close.md", tache_md(statut="fait", extra="etiquettes: [recent]\n", titre="Close"))
    ecrire(racine, "Projets/C1-Alpha/taches/r-autre.md", tache_md(extra="etiquettes: [autre]\n", titre="Autre"))
    vault._index = None
    with TestClient(_local(config, vault, faux), base_url=f"http://127.0.0.1:{PORT}") as c:
        j = c.get(URL).json()
    assert [x["titre"] for x in j["recentes"]] == ["Neuve", "Vieille"]  # ouvertes, la plus récente d'abord
    assert set(j["recentes"][0]) == {"tache", "titre", "statut", "etat"}


def test_tache_epinglable_porte_statut_et_etat_execution(config, vault, faux, racine):
    # Une tâche épinglée affiche son statut et son état d'agent : l'instantané doit les porter (INV-STATUT-1).
    ecrire(racine, "Projets/C1-Alpha/taches/epinglee.md", tache_md(statut="en-cours", titre="Épinglée"))
    with TestClient(_local(config, vault, faux), base_url=f"http://127.0.0.1:{PORT}") as c:
        j = c.get(URL).json()
    n = next(x for x in j["arbre"] if x["titre"] == "Épinglée")
    assert n["statut8"] == "en-cours"
    assert n["etat_execution"] == "inactif"
