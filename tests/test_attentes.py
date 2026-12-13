"""Attentes en file par cause et par tâche bloquante (P7) : agrégat pur, relevé des bloquants au lancement,
route `GET /api/attentes` et commande `orch attentes`. Vault temporaire, harnais factice, horloge fixe.
INV-ATTENTE-1."""

import asyncio

from fastapi.testclient import TestClient

from conftest import ecrire, tache_md
from goldenbrain import api, cli_attentes, instrumentation, waits
from goldenbrain.moteur import Moteur
from test_instrumentation import Pas, lignes
from test_reseau import finir

BASE = "http://127.0.0.1:8399"


def _att(tache, **kw):
    base = {"type": "attente", "date": "2026-12-10T10:00:00", "tache": tache, "file_s": 0.0,
            "prerequis_s": 0.0, "poste_s": 0.0, "reseau_s": 0.0, "creneau_s": 0.0, "role": "", "par": {}}
    return {**base, **kw}


# --- agrégat pur -------------------------------------------------------------------------
def test_aggregate_repartit_le_poste_sur_son_detenteur():
    v = waits.aggregate([_att("a", poste_s=42.0, file_s=42.0, par={"poste": "mere"})])
    assert v["causes"]["poste"] == {"lancements": 1, "total_s": 42.0}
    assert {"cause": "poste", "qui": "mere", "secondes": 42.0} in v["bloquants"]


def test_aggregate_partage_creneau_entre_occupants_a_parts_egales():
    v = waits.aggregate([_att("a", creneau_s=30.0, par={"creneau": ["b", "c"]})])
    qui = {b["qui"]: b["secondes"] for b in v["bloquants"] if b["cause"] == "creneau"}
    assert qui == {"b": 15.0, "c": 15.0}


def test_aggregate_reseau_nomme_le_harnais_et_ligne_ancienne_reste_non_releve():
    v = waits.aggregate([_att("a", reseau_s=10.0, par={"reseau": "claude"}), _att("b", prerequis_s=5.0)])
    assert {"cause": "reseau", "qui": "reseau:claude", "secondes": 10.0} in v["bloquants"]
    assert {"cause": "prerequis", "qui": "non_releve", "secondes": 5.0} in v["bloquants"]


def test_aggregate_filtre_par_date_et_classe_par_tache():
    lignes_ = [_att("a", poste_s=5.0, par={"poste": "x"}, date="2026-12-01T00:00:00"),
               _att("b", creneau_s=8.0, par={"creneau": []}, date="2026-12-10T00:00:00")]
    v = waits.aggregate(lignes_, since="2026-12-05")
    assert v["lancements"] == 1 and [t["tache"] for t in v["taches"]] == ["b"]
    assert waits.aggregate(lignes_)["taches"][0]["tache"] == "b"  # triées par attente décroissante


def test_aggregate_ignore_les_autres_types_de_ligne():
    assert waits.aggregate([{"type": "gel", "poste_s": 9.0}])["lancements"] == 0


# --- relevé au lancement (moteur réel, vault temporaire, harnais factice) -----------------
def test_lancement_releve_le_poste_bloquant_sans_changer_l_attente(config, vault, faux, racine, monkeypatch):
    ecrire(racine, "Projets/C1-Alpha/taches/lourde.md", tache_md(extra="epreuves: lourdes\n", titre="Lourde"))
    h = Pas()
    monkeypatch.setattr(instrumentation, "horloge", h)

    async def essai():
        m = Moteur(config, vault, {"faux": faux})
        m.INTERVALLE_POSTE_S = 0.01
        m.poste.reserver("mere", "porte complète")
        m.soumettre("lourde", "go")
        await asyncio.sleep(0.1)
        h.t = 142.0
        m.poste.liberer("mere")
        await finir(m)
        return m

    m = asyncio.run(essai())
    (a,) = lignes(m, "attente")
    assert a["poste_s"] == 42.0 and a["par"]["poste"] == "mere"
    assert a["par"]["prerequis"] == [] and a["par"]["reseau"] is None


# --- route et commande -------------------------------------------------------------------
def test_route_attentes_sert_l_agregat_et_refuse_une_date_invalide(config, vault, faux):
    m = Moteur(config, vault, {"faux": faux})
    m.mesures.ajouter(_att("a", poste_s=12.0, par={"poste": "mere"}))
    with TestClient(api.creer_app(config, m), base_url=BASE) as c:
        v = c.get("/api/attentes").json()
        assert v["causes"]["poste"]["total_s"] == 12.0
        assert c.get("/api/attentes?depuis=hier").status_code == 400


def test_commande_attentes_passe_par_l_api_et_affiche_les_bloquants():
    recu = []

    def appeler(methode, chemin, corps=None):
        recu.append((methode, chemin))
        return {"lancements": 1, "depuis": "2026-12-01", "causes": {"prerequis": {"lancements": 0, "total_s": 0.0},
                "poste": {"lancements": 1, "total_s": 42.0}, "reseau": {"lancements": 0, "total_s": 0.0},
                "creneau": {"lancements": 0, "total_s": 0.0}}, "bloquants": [{"cause": "poste", "qui": "mere", "secondes": 42.0}]}

    import argparse
    p = argparse.ArgumentParser()
    sous = p.add_subparsers(dest="commande")
    cli_attentes.add_command(sous)
    a = p.parse_args(["attentes", "--depuis", "2026-12-01"])
    sortie = cli_attentes.run(a, appeler)
    assert recu == [("GET", "/attentes?depuis=2026-12-01")]
    assert "  poste : 1 lancement(s), 42.0 s" in sortie and "  bloquant poste : mere, 42.0 s" in sortie
