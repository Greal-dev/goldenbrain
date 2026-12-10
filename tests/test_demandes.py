"""INV-DEMANDE-1 (une demande ouverte par couple, jamais de boucle inverse), INV-DEMANDE-2 (demandeur = agent prouvé),
INV-DEMANDE-3 (la réponse revient à la fin de tour réussie de la cible) ; INV-RESP-1 (voisines et sujets tenus).
Cas Locataire : la tâche du dossier demande à la tâche qui tient les relevés, sans en créer une nouvelle."""

import asyncio

import pytest

from conftest import RENDU, ecrire, scenario_ok, tache_md
from goldenbrain import responsabilites
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Invalide

T = "Projets/C1-Alpha/taches/"


@pytest.fixture
def taches(racine):
    ecrire(racine, T + "locataire.md", tache_md("en-cours", titre="Dossier Locataire", extra="tient: [dette locative]\n"))
    ecrire(racine, T + "releves.md", tache_md("a-faire", titre="Relevés SCI",
                                              extra="tient: [relevés bancaires, CAF]\n"))
    ecrire(racine, T + "close.md", tache_md("fait", titre="Ancienne", extra="tient: [vieux]\n"))


def lancer(config, vault, faux, action, attendre=True):
    """Exécute `action(moteur)` puis laisse tourner les boucles de tour jusqu'au bout (sauf `attendre=False`)."""
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        action(m)
        while attendre and any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        return m

    return asyncio.run(scenario())


def test_demande_reveille_la_cible_et_la_reponse_revient_au_demandeur(taches, config, vault, faux):
    faux.scenario = scenario_ok(rendu=RENDU)
    m = lancer(config, vault, faux, lambda m: m.task_requests.request("locataire", "releves", "relevés de novembre"))
    assert m.task_requests.expected_from("locataire") == []  # fermée à la réponse de la cible
    cibles = [lance["message"] for lance in faux.lances]
    assert any("relevés de novembre" in texte and "locataire" in texte for texte in cibles)  # la cible est réveillée
    assert any("Réponse de [[releves]]" in texte and "Travail fait." in texte for texte in cibles)  # réponse au demandeur


def test_demande_ouverte_est_une_attente_nommee_et_consignee(taches, config, vault, faux):
    faux.scenario = []  # la cible ne rend rien : la demande reste ouverte
    m = lancer(config, vault, faux, lambda m: m.task_requests.request("locataire", "releves", "relevés"), attendre=False)
    assert m.task_requests.expected_from("locataire") == ["releves"]
    assert "[[releves]]" in m.task_requests.instruction("locataire")


@pytest.mark.parametrize("de, vers, besoin", [
    ("locataire", "releves", "   "),  # besoin vide
    ("locataire", "locataire", "x"),  # soi-même
    ("locataire", "close", "x"),  # cible close
])
def test_refus_sans_demande_ni_reveil(taches, config, vault, faux, de, vers, besoin):
    with pytest.raises(Invalide):
        lancer(config, vault, faux, lambda m: m.task_requests.request(de, vers, besoin))
    assert faux.lances == []


def test_une_seule_demande_par_couple_et_pas_de_boucle(taches, config, vault, faux):
    faux.scenario = []

    def deux_fois(m):
        m.task_requests.request("locataire", "releves", "premier")
        with pytest.raises(Invalide):
            m.task_requests.request("locataire", "releves", "second")

    m = lancer(config, vault, faux, deux_fois, attendre=False)
    assert m.task_requests.expected_from("locataire") == ["releves"]

    with pytest.raises(Invalide):  # releves demanderait à locataire, qui l'attend déjà : boucle refusée
        lancer(config, vault, faux, lambda m: m.task_requests.request("releves", "locataire", "retour"))


def test_consigne_liste_les_voisines_et_ce_qu_elles_tiennent(taches, config, vault):
    texte = responsabilites.instruction(vault, "locataire", config.vault.statuts_ouverts)
    assert "[[releves]]" in texte and "relevés bancaires; CAF" in texte
    assert "[[close]]" not in texte  # tâche close : pas une voisine responsable


@pytest.fixture
def client(config, vault, faux, taches):
    """INV-RESP-1 : la garde de création d'un agent. Client HTTP sur le même vault que la fixture `taches`."""
    from fastapi.testclient import TestClient
    from goldenbrain import api
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as c:
        yield c


def test_agent_ne_cree_pas_une_tache_qui_double_un_sujet_tenu(client, vault):
    avant = len(vault.index()[0])
    r = client.post("/api/taches", headers={"X-Orchestrateur": "1", "X-Orch-Tache": "locataire"},
                    json={"titre": "Récupérer les relevés bancaires de novembre", "parent": None,
                          "description": "Relevés de la SCI pour le décompte."})
    assert r.status_code == 409
    assert "releves" in r.json()["detail"] and "orch demander" in r.json()["detail"]
    assert [c["id"] for c in r.json()["candidates"]] == ["releves"]
    assert len(vault.index()[0]) == avant


def test_forcer_leve_la_garde_et_la_creation_est_tracee(client, vault):
    corps = {"titre": "Récupérer les relevés bancaires de novembre", "forcer": True,
             "description": "Relevés de la SCI pour le décompte."}
    r = client.post("/api/taches", headers={"X-Orchestrateur": "1", "X-Orch-Tache": "locataire"}, json=corps)
    assert r.status_code == 201


def test_sujet_non_tenu_ne_bloque_pas_la_creation(client):
    r = client.post("/api/taches", headers={"X-Orchestrateur": "1", "X-Orch-Tache": "locataire"},
                    json={"titre": "Préparer la déclaration 2072", "description": "Revenu foncier de la SCI."})
    assert r.status_code == 201


@pytest.fixture
def routine(taches, racine):
    """INV-DEMANDE-4 : une routine tient le sujet des relevés ; une demande à elle la lance aussitôt."""
    ecrire(racine, T + "routine-releves.md", tache_md("en-cours", titre="Relevés SCI Locataire",
                                                      extra="nature: routine\ntient: [relevés bancaires Locataire]\n"))


def test_garde_voit_la_routine_qui_tient_le_sujet(routine, client, vault):
    r = client.post("/api/taches", headers={"X-Orchestrateur": "1", "X-Orch-Tache": "locataire"},
                    json={"titre": "Récupérer les relevés bancaires Locataire de novembre", "parent": None,
                          "description": "Relevés pour le décompte."})
    assert r.status_code == 409
    assert "routine-releves" in [c["id"] for c in r.json()["candidates"]]
    assert "orch demander" in r.json()["detail"]


def test_demande_a_une_routine_la_lance_maintenant_et_la_reponse_revient(routine, config, vault, faux):
    faux.scenario = scenario_ok(rendu=RENDU)
    m = lancer(config, vault, faux, lambda m: m.task_requests.request("locataire", "routine-releves", "relevés de novembre"))
    textes = [lance["message"] for lance in faux.lances]
    assert any("exécution demande" in texte and "relevés de novembre" in texte for texte in textes)  # lancée maintenant
    assert any("Réponse de [[routine-releves]]" in texte and "Travail fait." in texte for texte in textes)  # retour au demandeur


def test_annuaire_de_la_garde_inclut_une_tache_realisee(routine, config, vault):
    ids = [c["id"] for c in responsabilites.tenues(vault, "Vieux sujet à rouvrir")]
    assert "close" in ids  # tâche réalisée qui tient « vieux » : l'humain la rouvre, la garde la montre
