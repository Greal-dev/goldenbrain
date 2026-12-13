"""Fin de tour (INV-FINTOUR-1) : Bloqué = une question, Terminé = fini à valider, attente machine = En cours ;
jamais de clôture par un agent, jamais « Bloqué » faute de mieux."""

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, attente_muette, fiches, langues, relance_fiche
from goldenbrain.moteur import Moteur
from conftest import scenario_ok
from test_identite_agent import H, agent

RACINE = Path(__file__).resolve().parents[1]


def fiche(statut: str, prochain: str = "") -> str:
    return f"<fiche>\nstatut: {statut}\nfait: x\nprochain_pas: {prochain}\n</fiche>"


def jouer(config, vault, faux, rendu, ident="mere"):
    faux.scenario = scenario_ok(rendu=rendu)

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        m._q = m.abonner()
        m.soumettre(ident, "go")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        return m

    return asyncio.run(scenario())


@pytest.mark.parametrize("ecrit,attendu", [
    ("terminee", "terminee"), ("Terminé", "terminee"), ("terminée", "terminee"), ("fait", "terminee"),
    ("en_cours", "en_cours"), ("En cours", "en_cours"), ("en-cours (tu continues)", "en_cours"),
    ("en_attente", "en_attente"), ("Bloqué", "en_attente"), ("en attente", "en_attente"),
    ("cloture", ""), ("Validé", ""), ("abandonne", ""), ("", ""), ("n'importe quoi", ""),
    ("en_cours | en_attente | terminee", ""),  # la liste recopiée du gabarit ne choisit rien
])
def test_declaration_lit_les_noms_courants_et_refuse_le_reste(ecrit, attendu):
    assert fiches.declaration(fiche(ecrit)) == attendu


def test_sans_bloc_fiche_aucune_declaration():
    assert fiches.declaration("Travail fait, voilà.") == ""


def test_la_ligne_du_gabarit_n_est_pas_une_declaration():
    ligne = next(x for x in (RACINE / "config.exemple.toml").read_text(encoding="utf-8").splitlines()
                 if x.startswith("statut:"))
    assert fiches.declaration(f"<fiche>\n{ligne}\n</fiche>") == ""
    assert all(v in ligne for v in fiches.DECLARATIONS)


def test_statut_illisible_est_relance_puis_bloque_jamais_lu_comme_bloque(config, vault, faux):
    m = jouer(config, vault, faux, fiche("cloture", "valider ?"))
    messages = [x["message"] for x in faux.lances]
    assert len(messages) == 2 and messages[1] == relance_fiche.MESSAGE  # une relance, pas deux
    t = vault.tache("mere")
    assert t.statut == "bloque" and t.statut != vault.retour and t.fm.get("echec_tour")
    assert m.relance_fiche.public()["bloquees"] == 1


def test_bloque_sans_question_est_renvoye_puis_pose_a_l_humain(config, vault, faux):
    m = jouer(config, vault, faux, fiche("en_attente", "attendre la porte, puis fusionner"))
    messages = [x["message"] for x in faux.lances]
    assert len(messages) == 3 and all(x.startswith("[GoldenBrain — conclus]") for x in messages[1:])
    assert "en_cours" in messages[1] and "machine" in messages[1]  # le renvoi nomme la voie de l'attente machine
    assert m.attente_muette.epuise("mere")


@pytest.mark.parametrize("demande", ["Fusionner la branche ?", "Choix : a) garder, b) retirer. Si a), je livre."])
def test_bloque_avec_question_ou_choix_n_est_pas_renvoye(config, vault, faux, demande):
    m = jouer(config, vault, faux, fiche("en_attente", demande))
    assert len(faux.lances) == 1 and vault.tache("mere").statut == vault.retour
    assert m.attente_muette.renvois("mere") == 0


def test_demande_precise():
    d = attente_muette.demande_precise
    assert d("Garde-t-on A ou B ?") and d("Choisis : a) oui b) non") and d("(a) oui (b) non")
    assert not d("") and not d("rien") and not d("attendre la porte") and not d("a la maison")


def test_terminee_pose_fait_pas_valide(config, vault, faux):
    jouer(config, vault, faux, fiche("terminee"))
    assert vault.tache("mere").statut == "fait"


@pytest.mark.parametrize("statut", ["cloture", "abandonne", "fait"])
def test_un_agent_ne_pose_jamais_valide_annule_ni_termine(config, vault, faux, statut):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399") as c:
        r = c.post("/api/taches/mere/statut", json={"statut": statut}, headers=agent(config, "enfant"))
        assert r.status_code == 403
        assert vault.tache("mere").statut not in (statut, vault.cle_statut(statut))


def test_la_consigne_de_tout_agent_porte_la_regle_meme_sans_gabarit_a_jour(config, vault, faux):
    jouer(config, vault, faux, fiche("terminee"))
    consigne = faux.lances[0]["consigne"]
    assert langues.t("serveur.fin_de_tour.consigne").split("{orch}")[0] in consigne
    for mot in ("Bloqué", "Terminé", "Validé", "en_cours", "machine", "?"):
        assert mot in langues.t("serveur.fin_de_tour.consigne", "fr")

def test_la_consigne_rappelle_les_verifications_de_fin_dans_les_quatre_langues(config, vault, faux):
    # INV-FINTOUR-1 : contrôle, branche et livrable rappelés avant `terminee`, dans les quatre dictionnaires.
    jouer(config, vault, faux, fiche("terminee"))
    assert "livrable <id>" in faux.lances[0]["consigne"]
    for lg in ("fr", "en", "de", "es"):
        assert "{orch} livrable" in langues.t("serveur.fin_de_tour.consigne", lg)
