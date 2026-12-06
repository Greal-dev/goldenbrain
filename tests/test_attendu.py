"""Boîte de décision (INV-ATTENDU-1..3) : une boîte au plus, issue de la conclusion du dernier tour, jamais périmée."""

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from conftest import ecrire, scenario_ok, tache_md
from orchestrateur import api, attendu, etat_main
from orchestrateur.moteur import Moteur
from test_api import BASE, H, attendre_inactif

QUESTION = ("Voilà.\n<fiche>\nstatut: en_attente\nfait: page prête\n"
            "prochain_pas: Publier la page ? a) oui, elle part ce soir b) non, elle reste en brouillon\n</fiche>")
LIVRE = ("Fait.\n<fiche>\nstatut: terminee\nfait: page publiée\nresultat: https://exemple.test/page\n"
         "essai: ouvrir l'adresse, le titre doit paraître\nprochain_pas:\n</fiche>")


@pytest.fixture
def monde(config, vault, faux):
    m = Moteur(config, vault, {"faux": faux})
    with TestClient(api.creer_app(config, m), base_url=BASE) as c:
        yield c, m


def tour(c, faux, rendu, texte="go"):
    faux.scenario = scenario_ok(rendu=rendu)
    assert c.post("/api/taches/mere/messages", headers=H, json={"texte": texte}).status_code < 300
    attendre_inactif(c, "mere")
    return c.get("/api/taches/mere").json()["attendu"]


def test_boite_attendu_apres_un_tour_conclu_en_demande_avec_ses_choix(monde, faux):
    c, _ = monde
    a = tour(c, faux, QUESTION)
    assert a["genre"] == "attendu" and a["texte"] == "Publier la page ?"
    assert a["choix"] == ["oui, elle part ce soir", "non, elle reste en brouillon"]


def test_reponse_humaine_puis_livraison_remplace_la_boite_par_livre_a_valider(monde, faux):
    c, _ = monde
    assert tour(c, faux, QUESTION)["genre"] == "attendu"
    a = tour(c, faux, LIVRE, texte="a) oui")
    assert a["genre"] == "livre" and a["texte"] == "https://exemple.test/page"
    assert a["essai"].startswith("ouvrir l'adresse") and a["choix"] == []


def test_message_ulterieur_sans_tour_n_enleve_pas_la_boite(monde, faux):
    c, m = monde
    tour(c, faux, QUESTION)
    with m._journal("mere") as j:  # remontée d'une autre tâche : une ligne du système, aucun tour
        j.write(json.dumps({"type": "orch_remontee", "texte": "« Enfant » a fini un tour", "date": "2099-01-01T00:00:00"}) + "\n")
    conv = c.get("/api/taches/mere/conversation").json()
    assert conv[-1]["role"] == "systeme"  # le message postérieur est bien au fil
    assert c.get("/api/taches/mere").json()["attendu"]["genre"] == "attendu"


def test_question_perimee_la_boite_tombe_des_la_reponse_avant_meme_le_tour(config, vault, faux):
    """Symptôme (05/12) : la fiche demandait encore « oui ou non ? » alors que l'utilisateur avait déjà tranché."""
    ecrire(config.vault.racine, "Projets/C1-Alpha/taches/q.md", tache_md("retour-humain", "session: s-1\n", "Q"))
    vault.modifier("q", {}, {**vault.tache("q").fiche, "prochain_pas": "Oui ou non ?"})
    m = Moteur(config, vault, {"faux": faux})

    async def scenario():
        bloc = asyncio.Event()

        async def attente(_ident):  # le tour ne démarre pas encore (verrou tenu ailleurs)
            await bloc.wait()
        m._attendre_verrou = attente
        assert etat_main.vue(m, vault.tache("q"))["attendu"]["texte"] == "Oui ou non ?"
        m.soumettre("q", "Oui", humain=True)
        await asyncio.sleep(0.05)
        assert vault.tache("q").statut == "retour-humain"  # le statut n'a pas bougé…
        assert etat_main.vue(m, vault.tache("q"))["attendu"] is None  # …la boîte, si
        bloc.set()
        await m.arreter("q")

    asyncio.run(scenario())


def test_commentaire_ancien_ne_masque_pas_la_demande_du_dernier_tour(config, vault, faux):
    """Symptôme (05/12) : `commentaire:` (clé jamais réécrite) l'emportait sur le prochain pas du dernier tour."""
    ecrire(config.vault.racine, "Projets/C1-Alpha/taches/q.md",
           tache_md("retour-humain", 'session: s-1\ncommentaire: "Oui ou non ?"\n', "Q"))
    vault.modifier("q", {}, {**vault.tache("q").fiche, "prochain_pas": "Quelle date de mise en ligne ?"})
    m = Moteur(config, vault, {"faux": faux})
    assert etat_main.vue(m, vault.tache("q"))["attendu"]["texte"] == "Quelle date de mise en ligne ?"


@pytest.mark.parametrize("statut,extra", [("fait", ""), ("cloture", "session: s-1\n"), ("en-cours", "")])
def test_aucune_boite_si_rien_n_est_attendu_de_l_humain(config, vault, faux, statut, extra):
    ecrire(config.vault.racine, "Projets/C1-Alpha/taches/q.md", tache_md(statut, extra + "nature: permanente\n" * (statut == "en-cours"), "Q"))
    m = Moteur(config, vault, {"faux": faux})
    assert etat_main.vue(m, vault.tache("q"))["attendu"] is None


def test_bloquee_dit_sur_quoi(config, vault, faux):
    ecrire(config.vault.racine, "Projets/C1-Alpha/taches/q.md", tache_md("bloque", "waiting-for: le devis du notaire\n", "Q"))
    m = Moteur(config, vault, {"faux": faux})
    a = etat_main.vue(m, vault.tache("q"))["attendu"]
    assert a["genre"] == "bloque" and "devis du notaire" in a["texte"]


def test_choix_exige_au_moins_deux_options_dans_l_ordre():
    assert attendu.choix("Lequel ? (a) A (b) B") == ("Lequel ?", ["A", "B"])
    assert attendu.choix("Voir b) seulement a) ici") == ("Voir b) seulement a) ici", [])
    assert attendu.choix("Une seule a) option") == ("Une seule a) option", [])
