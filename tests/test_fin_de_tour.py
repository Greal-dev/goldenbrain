"""Fin de tour (INV-FINTOUR-1) : Bloqué = une question, Terminé = fini à valider, attente machine = En cours ;
jamais de clôture par un agent, jamais « Bloqué » faute de mieux."""

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, attente_muette, fiches, langues, relance_fiche, revues
from goldenbrain.moteur import Moteur
from conftest import scenario_ok
from test_identite_agent import H, agent

RACINE = Path(__file__).resolve().parents[1]


def bare(statut: str, prochain: str = "") -> str:
    return f"<fiche>\nstatut: {statut}\nfait: x\nprochain_pas: {prochain}\n</fiche>"


def fiche(statut: str, prochain: str = "") -> str:
    return boxed(statut, "[x] lire", prochain=prochain)  # INV-CASES-1 : sans case, elle serait renvoyée une fois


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


# INV-CASES-1 : « terminée » n'est reçue que si toutes les cases de la fiche rendue sont cochées.
def boxed(statut: str, *boxes: str, prochain: str = "") -> str:
    return bare(statut, prochain).replace("</fiche>", "sous_taches:\n" + "\n".join(f"- {b}" for b in boxes) + "\n</fiche>")


def play_in_turn(config, vault, faux, *rendus, ident="mere"):
    """Un rendu par tour, le dernier répété : l'agent corrige sa fiche après un renvoi."""
    class InTurn(faux):
        async def lancer(self, message, **kw):
            type(self).scenario = scenario_ok(rendu=rendus[min(len(type(self).lances), len(rendus) - 1)])
            async for ev in super().lancer(message, **kw):
                yield ev

    return InTurn, play_class(config, vault, InTurn, ident)


def play_class(config, vault, classe, ident):
    async def scenario():
        m = Moteur(config, vault, {"faux": classe})
        m.soumettre(ident, "go")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        return m

    return asyncio.run(scenario())


def test_open_boxes_lit_les_cases_vides_de_la_fiche_rendue():
    f = fiches.analyser_rendu(boxed("terminee", "[x] lire", "[ ] écrire", "[X] relire", "[ ] livrer"))
    assert fiches.open_boxes(f) == ["écrire", "livrer"]
    assert fiches.open_boxes(None) == [] and fiches.open_boxes({}) == []


def test_terminee_avec_une_case_vide_est_renvoyee_puis_acceptee_une_fois_cochee(config, vault, faux):
    classe, m = play_in_turn(config, vault, faux, boxed("terminee", "[x] lire", "[ ] écrire"),
                             boxed("terminee", "[x] lire", "[x] écrire"))
    messages = [x["message"] for x in classe.lances]
    assert len(messages) == 2 and messages[1].startswith("[GoldenBrain — conclus]")
    assert "- [ ] écrire" in messages[1] and "] lire" not in messages[1]  # les vides seules
    assert vault.tache("mere").statut == "fait" and m.attente_muette.renvois("mere") == 0


def test_case_jamais_cochee_deux_renvois_puis_rendue_a_l_humain_jamais_terminee(config, vault, faux, monkeypatch):
    triggered, posed, original = [], [], vault.poser_statut
    monkeypatch.setattr(vault, "poser_statut", lambda i, s, *a, **k: (posed.append(s), original(i, s, *a, **k))[1])
    monkeypatch.setattr(revues.Revues, "declencher", lambda self, ident: triggered.append(ident))
    m = jouer(config, vault, faux, boxed("terminee", "[ ] écrire"))
    assert len(faux.lances) == 1 + attente_muette.MAX_RENVOIS
    assert m.attente_muette.epuise("mere") and vault.tache("mere").statut == vault.retour
    assert posed and "fait" not in posed and triggered == []
    assert m.economie.echecs.get("mere", 0) == 0  # un renvoi n'est pas un échec : pas d'escalade de modèle


def test_terminee_toutes_cases_cochees_est_recue_du_premier_coup(config, vault, faux):
    jouer(config, vault, faux, boxed("terminee", "[x] lire"))
    assert len(faux.lances) == 1 and vault.tache("mere").statut == "fait"


def test_case_retiree_parce_que_sans_objet_la_fin_est_recue(config, vault, faux):
    classe, _ = play_in_turn(config, vault, faux, boxed("terminee", "[x] lire", "[ ] écrire"), boxed("terminee", "[x] lire"))
    assert len(classe.lances) == 2 and "retire-la" in classe.lances[1]["message"]
    assert vault.tache("mere").statut == "fait"


def test_fiche_sans_aucune_case_renvoyee_une_seule_fois_par_tache(config, vault, faux):
    m = jouer(config, vault, faux, bare("terminee"))
    messages = [x["message"] for x in faux.lances]
    assert len(messages) == 2 and messages[1] == attente_muette.NO_BOX_MESSAGE  # puis reçue telle quelle
    assert vault.tache("mere").statut == "fait" and m.attente_muette.renvois("mere") == 0
    m.attente_muette.remettre("mere")  # un geste humain ne redemande pas les cases
    assert attente_muette.AttenteMuette(m).held_back("mere", bare("terminee")) is None  # ni un redémarrage


def test_question_sans_case_renvoyee_une_fois_puis_posee(config, vault, faux):
    question = bare("en_attente").replace("prochain_pas: ", "prochain_pas: Fusionner la branche ?")
    boxes = "sous_taches:\n- [x] lire\n- [ ] fusionner\n</fiche>"
    classe, m = play_in_turn(config, vault, faux, question, question.replace("</fiche>", boxes))
    assert len(classe.lances) == 2 and vault.tache("mere").statut == vault.retour
    assert len(vault.tache("mere").fiche["sous_taches"]) == 2 and not m.attente_muette.epuise("mere")


@pytest.mark.parametrize("keys", [{"nature": "permanente"}, {"nature": "recurrente"}, {"nature": "routine"},
                                  {"nature": "pilotage"}, {"executant": "humain"}])
def test_tache_sans_fin_ou_menee_par_l_humain_jamais_retenue(config, vault, faux, keys):
    vault.modifier("mere", keys)
    m = Moteur(config, vault, {"faux": faux})
    assert m.attente_muette.held_back("mere", bare("terminee")) is None
    assert m.attente_muette.held_back("mere", boxed("terminee", "[ ] écrire")) is None


def test_l_arbre_porte_le_decompte_des_cases(config, vault, faux):
    jouer(config, vault, faux, boxed("en_attente", "[x] lire", "[ ] fusionner").replace("prochain_pas: ", "prochain_pas: Fusionner ?"))
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399") as c:
        found, todo = {}, [c.get("/api/arbre?toutes=1", headers=H).json()]
        while todo:
            x = todo.pop()
            todo += x if isinstance(x, list) else [v for v in x.values() if isinstance(v, (list, dict))] if isinstance(x, dict) else []
            if isinstance(x, dict) and x.get("type") == "tache":
                found[x["id"]] = x["boxes"]
    assert found["mere"] == [1, 2]


def test_une_question_avec_des_cases_vides_reste_une_question(config, vault, faux):
    rendu = boxed("en_attente", "[ ] fusionner").replace("prochain_pas: ", "prochain_pas: Fusionner la branche ?")
    jouer(config, vault, faux, rendu)
    assert len(faux.lances) == 1 and vault.tache("mere").statut == vault.retour


def test_les_lignes_de_la_tache_ne_retiennent_pas_la_fin(config, vault, faux):
    """INV-LIGNES-1 : une ligne se coche dans l'interface ; l'agent ne peut être renvoyé pour elle."""
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399") as c:
        assert c.post("/api/taches/mere/lignes", json={"texte": "à faire"}, headers=H).status_code < 300
    jouer(config, vault, faux, boxed("terminee", "[x] lire"))
    assert len(faux.lances) == 1 and vault.tache("mere").statut == "fait"


def test_tache_permanente_jamais_renvoyee_pour_une_case(config, vault, faux):
    vault.modifier("mere", {"nature": "permanente"})
    jouer(config, vault, faux, boxed("terminee", "[ ] écrire"))
    assert len(faux.lances) == 1


def test_la_consigne_annonce_la_regle_des_cases_dans_chaque_langue():
    for code in ("fr", "en", "de", "es"):
        assert langues.t("serveur.fin_de_tour.consigne", code).count("sous_taches") >= 1
    assert "sous_taches : une case vide interdit terminee" in relance_fiche.MESSAGE


def test_la_consigne_rappelle_les_verifications_de_fin_dans_les_quatre_langues(config, vault, faux):
    # INV-FINTOUR-1 : contrôle, branche et livrable rappelés avant `terminee`, dans les quatre dictionnaires.
    jouer(config, vault, faux, fiche("terminee"))
    assert "livrable <id>" in faux.lances[0]["consigne"]
    for lg in ("fr", "en", "de", "es"):
        assert "{orch} livrable" in langues.t("serveur.fin_de_tour.consigne", lg)
