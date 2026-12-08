"""Accords humains en attente (INV-CONN-4) : lecture des demandes, réponse à usage unique, route réservée à la personne.

Le dossier d'accords est celui que le hook `garde_mcp` remplit ; ici on dépose les demandes à la main (même format).
"""

import json
import os
import time
import uuid

import pytest

from orchestrateur import accords, api, api_appareils, api_executeurs
from orchestrateur.config_distant import ConfigDistant, ConfigExecuteurs
from orchestrateur.harnais import garde_mcp
from orchestrateur.moteur import Moteur
from test_connecteurs import H, client, maison, moteur  # noqa: F401  (fixtures du lot 1)

ROUTE = "/api/decisions/accords"


def deposer(donnees, identifiant=None, outil="mcp__faux__ecrire_note", demande_le=None, delai=garde_mcp.DELAI_ACCORD, **plus):
    identifiant = identifiant or uuid.uuid4().hex
    d = accords.dossier(donnees)
    d.mkdir(parents=True, exist_ok=True)
    corps = {"outil": outil, "arguments": '{"titre": "x"}', "tache": "", "delai": delai,
             "demande_le": time.time() if demande_le is None else demande_le, **plus}
    (d / f"{identifiant}.demande.json").write_text(json.dumps(corps), encoding="utf-8")
    return identifiant


# --- module accords ------------------------------------------------------------------------------------------

def test_aucun_dossier_aucune_demande(tmp_path):
    assert accords.en_attente(tmp_path) == []


def test_demandes_listees_la_plus_ancienne_d_abord_avec_leur_echeance(tmp_path):
    maintenant = time.time()
    recent = deposer(tmp_path, demande_le=maintenant - 5)
    ancien = deposer(tmp_path, demande_le=maintenant - 50, outil="mcp__faux__supprimer")
    vues = accords.en_attente(tmp_path, maintenant)
    assert [v["id"] for v in vues] == [ancien, recent]
    assert vues[0]["outil"] == "mcp__faux__supprimer"
    assert vues[0]["echeance"] == pytest.approx(maintenant - 50 + garde_mcp.DELAI_ACCORD)


def test_demande_perimee_est_purgee_avec_sa_reponse(tmp_path):
    maintenant = time.time()
    vieille = deposer(tmp_path, demande_le=maintenant - garde_mcp.DELAI_ACCORD - accords.MARGE - 10)
    (accords.dossier(tmp_path) / f"{vieille}.reponse").write_text("oui", encoding="utf-8")
    assert accords.en_attente(tmp_path, maintenant) == []
    assert list(accords.dossier(tmp_path).iterdir()) == []


def test_fichier_etranger_ou_illisible_ignore_sans_planter(tmp_path):
    d = accords.dossier(tmp_path)
    d.mkdir(parents=True)
    (d / "notes.txt").write_text("x", encoding="utf-8")
    (d / "pas-un-identifiant.demande.json").write_text("{}", encoding="utf-8")
    (d / f"{uuid.uuid4().hex}.demande.json").write_text("{pas du json", encoding="utf-8")
    assert accords.en_attente(tmp_path) == []
    assert (d / "notes.txt").exists(), "un fichier dont le nom n'est pas un identifiant n'est jamais touché"


@pytest.mark.parametrize("accord, attendu", [(True, "oui"), (False, "non")])
def test_reponse_ecrite_en_oui_ou_non_seulement(tmp_path, accord, attendu):
    i = deposer(tmp_path)
    assert accords.repondre(tmp_path, i, accord) is True
    assert (accords.dossier(tmp_path) / f"{i}.reponse").read_text(encoding="utf-8") == attendu
    assert not list(accords.dossier(tmp_path).glob("*.tmp")), "aucun fichier temporaire ne reste"


def test_une_seule_reponse_par_demande(tmp_path):
    i = deposer(tmp_path)
    assert accords.repondre(tmp_path, i, False) is True
    assert accords.repondre(tmp_path, i, True) is False
    assert (accords.dossier(tmp_path) / f"{i}.reponse").read_text(encoding="utf-8") == "non"


def test_demande_repondue_disparait_de_la_liste(tmp_path):
    i = deposer(tmp_path)
    assert [v["id"] for v in accords.en_attente(tmp_path)] == [i]
    accords.repondre(tmp_path, i, True)
    assert accords.en_attente(tmp_path) == []


@pytest.mark.parametrize("mauvais", ["", "../../etc/passwd", "ABC", "0" * 31, "0" * 33, uuid.uuid4().hex.upper(), None, 7,
                                     "0" * 32 + "\n"])  # « $ » acceptait un saut de ligne final (revue de sécurité)
def test_identifiant_invalide_refuse_sans_rien_ecrire(tmp_path, mauvais):
    deposer(tmp_path)
    assert accords.repondre(tmp_path, mauvais, True) is False
    assert not list(accords.dossier(tmp_path).glob("*.reponse*"))


def test_identifiant_inconnu_ou_demande_perimee_refuse(tmp_path):
    assert accords.repondre(tmp_path, uuid.uuid4().hex, True) is False
    vieille = deposer(tmp_path, demande_le=time.time() - garde_mcp.DELAI_ACCORD - accords.MARGE - 10)
    assert accords.repondre(tmp_path, vieille, True) is False


def test_reponse_orpheline_ancienne_purgee(tmp_path):
    d = accords.dossier(tmp_path)
    d.mkdir(parents=True)
    f = d / f"{uuid.uuid4().hex}.reponse"
    f.write_text("oui", encoding="utf-8")
    ancien = time.time() - garde_mcp.DELAI_ACCORD - accords.MARGE - 10
    os.utime(f, (ancien, ancien))
    accords.en_attente(tmp_path)
    assert not f.exists()


# --- page Décisions et route ---------------------------------------------------------------------------------

def test_accord_en_tete_de_la_page_decisions_avec_son_motif(client, config):
    i = deposer(config.donnees)
    liste = client.get("/api/decisions").json()
    premiere = liste["decisions"][0]
    assert premiere["genre"] == "accord"
    assert premiere["titre"] == "mcp__faux__ecrire_note" and premiere["accord"]["id"] == i and premiere["motif"]
    assert premiere["rang"] == 1
    assert client.get("/api/etat").json()["decisions"] >= 1


def test_route_oui_ecrit_la_reponse_et_une_seconde_est_refusee(client, config):
    i = deposer(config.donnees)
    r = client.post(ROUTE, json={"id": i, "accord": True}, headers=H)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert (accords.dossier(config.donnees) / f"{i}.reponse").read_text(encoding="utf-8") == "oui"
    assert client.post(ROUTE, json={"id": i, "accord": False}, headers=H).status_code == 404


def test_route_refus_ecrit_non(client, config):
    i = deposer(config.donnees)
    assert client.post(ROUTE, json={"id": i, "accord": False}, headers=H).status_code == 200
    assert (accords.dossier(config.donnees) / f"{i}.reponse").read_text(encoding="utf-8") == "non"


def test_route_identifiant_inconnu_ou_malforme_404_sans_ecriture(client, config):
    deposer(config.donnees)
    for mauvais in (uuid.uuid4().hex, "../x", "x" * 40):
        assert client.post(ROUTE, json={"id": mauvais, "accord": True}, headers=H).status_code == 404
    assert not list(accords.dossier(config.donnees).glob("*.reponse*"))


def test_route_403_pour_un_agent_ou_un_executeur_sans_rien_ecrire(client, config):
    i = deposer(config.donnees)
    for entete in ({"X-Orch-Tache": "mere"}, {api_executeurs.ENTETE: "jeton"}):
        r = client.post(ROUTE, json={"id": i, "accord": True}, headers={**H, **entete})
        assert r.status_code == 403
    assert not (accords.dossier(config.donnees) / f"{i}.reponse").exists(), "un agent ne s'accorde jamais un outil"


def test_route_403_depuis_un_appareil_distant(config, vault, faux):
    from test_appareils import appairer, ECOUTE
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    i = deposer(config.donnees)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux})))
    assert tel.post(ROUTE, json={"id": i, "accord": True}, headers=H).status_code == 403
    assert not (accords.dossier(config.donnees) / f"{i}.reponse").exists()


def test_la_route_est_dans_la_liste_du_poste_seul():
    assert ROUTE in api_appareils.POSTE_SEUL
