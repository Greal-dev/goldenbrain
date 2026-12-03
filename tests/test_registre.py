"""INV-REGISTRE-1 : registre d'état de la tâche, en tête des Notes — réécrit par l'IA en fin de tour
(bloc `<registre>`), corrigé librement par l'humain, prioritaire, jamais écrasé en silence, absent du fil."""

import time

import pytest
from fastapi.testclient import TestClient

from conftest import RENDU, scenario_ok
from orchestrateur import api, executant, fiches, fil, registre
from orchestrateur.moteur import Moteur

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
AGENT = {**H, "X-Orch-Tache": "enfant"}
ETAT = "État : maquette livrée\nDécidé : FastAPI\nOuvert : déploiement\nProchaine action : tester"


def rendu(etat: str = ETAT) -> str:
    return f"Travail fait.\n<registre>\n{etat}\n</registre>\n" + RENDU.split("\n", 1)[1]


@pytest.fixture
def moteur(config, vault, faux):
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur):
    with TestClient(api.creer_app(config, moteur), base_url=BASE) as c:
        yield c


def attendre_inactif(client, ident="mere"):
    for _ in range(300):
        if client.get(f"/api/taches/{ident}").json()["etat_execution"] == "inactif":
            return
        time.sleep(0.01)
    raise AssertionError("tour non terminé")


def tour(client, faux, texte="go", final=None):
    faux.scenario = scenario_ok(rendu=final if final is not None else RENDU)
    assert client.post("/api/taches/mere/messages", json={"texte": texte}, headers=H).status_code in (200, 202)
    attendre_inactif(client)
    return client.get("/api/taches/mere").json()


def test_fin_de_tour_avec_registre_en_tete_notes_personnelles_intactes(client, faux, racine):
    chemin = racine / "Projets/C1-Alpha/taches/mere.md"
    client.post("/api/taches/mere/notes", json={"texte": "ma note **perso**"}, headers=H)
    avant = executant.notes(chemin.read_text("utf-8"))
    j = tour(client, faux, final=rendu())
    assert j["registre"]["texte"] == ETAT and j["registre"]["auteur"] == "ia" and j["registre"]["quand"]
    assert j["notes"] == avant  # l'IA ne touche jamais aux notes datées
    texte = chemin.read_text("utf-8")
    assert texte.index("<!-- registre ia ") < texte.index("<!-- note ")
    # Réécrit, pas empilé : un second registre remplace le premier, l'ancien devient la version précédente.
    j = tour(client, faux, final=rendu("État : déployé"))
    assert j["registre"]["texte"] == "État : déployé" and j["registre"]["precedent"]["texte"] == ETAT
    assert chemin.read_text("utf-8").count("<!-- registre ia ") == 1 and j["notes"] == avant


def test_tour_sans_registre_laisse_l_existant_intact_sans_relance(client, faux):
    premier = tour(client, faux, final=rendu())["registre"]
    lances = len(faux.lances)
    assert tour(client, faux)["registre"] == premier
    assert len(faux.lances) == lances + 1  # aucun tour de plus pour le registre


def test_consigne_transmet_le_registre_actuel(client, faux):
    tour(client, faux, final=rendu())
    tour(client, faux)
    consigne = faux.lances[-1]["consigne"]
    assert "<registre>" in consigne and ETAT in consigne and "n'empile pas" in consigne


def test_edition_humaine_transmise_au_tour_suivant_et_prioritaire(client, faux):
    reg = tour(client, faux, final=rendu())["registre"]
    r = client.put("/api/taches/mere/registre", json={"texte": "État : corrigé par moi", "version": reg["version"]}, headers=H)
    assert r.status_code == 200 and r.json()["registre"]["auteur"] == "humain"
    assert r.json()["registre"]["precedent"]["texte"] == ETAT
    tour(client, faux, texte="suite")
    message, consigne = faux.lances[-1]["message"], faux.lances[-1]["consigne"]
    assert "corrigé par l'utilisateur" in message and "État : corrigé par moi" in message and "garde ses corrections" in message
    assert "(corrigé par l'utilisateur)" in consigne
    tour(client, faux, texte="encore")
    assert "État : corrigé par moi" not in faux.lances[-1]["message"]  # empreinte inchangée : pas de nouvelle amorce


def test_edition_humaine_pendant_le_tour_jamais_ecrasee(moteur, vault, racine):
    chemin = racine / "Projets/C1-Alpha/taches/mere.md"
    executant.amorcer(moteur, "mere", "go", neuve=True)  # départ du tour : registre vu = aucun
    registre.editer(vault, "mere", "État : saisi par moi pendant le tour", "")
    registre.conclure(moteur, "mere", rendu())
    vue = registre.vue(fiches.lire(chemin))
    assert vue["auteur"] == "humain" and vue["texte"] == "État : saisi par moi pendant le tour"
    assert vue["precedent"]["auteur"] == "ia" and vue["precedent"]["texte"] == ETAT


def test_edition_humaine_vue_au_depart_remplacee_par_l_ia(moteur, vault, racine):
    registre.editer(vault, "mere", "État : avant le tour", "")
    executant.amorcer(moteur, "mere", "go", neuve=False)  # l'IA a reçu cette version
    registre.conclure(moteur, "mere", rendu())
    vue = registre.vue(fiches.lire(racine / "Projets/C1-Alpha/taches/mere.md"))
    assert vue["auteur"] == "ia" and vue["precedent"]["texte"] == "État : avant le tour"


def test_garde_de_version_aucun_ecrasement_silencieux(client, faux):
    tour(client, faux, final=rendu())
    r = client.put("/api/taches/mere/registre", json={"texte": "x", "version": "perime"}, headers=H)
    assert r.status_code == 409
    assert client.get("/api/taches/mere").json()["registre"]["texte"] == ETAT


def test_retablir_la_version_precedente(client, faux):
    tour(client, faux, final=rendu())
    reg = tour(client, faux, final=rendu("État : erreur de l'IA"))["registre"]
    assert client.post("/api/taches/mere/registre/retablir", json={"version": "perime"}, headers=H).status_code == 409
    r = client.post("/api/taches/mere/registre/retablir", json={"version": reg["version"]}, headers=H)
    assert r.status_code == 200
    reg = r.json()["registre"]
    assert reg["texte"] == ETAT and reg["auteur"] == "humain" and reg["precedent"]["texte"] == "État : erreur de l'IA"


def test_retablir_sans_version_precedente_refuse(client):
    r = client.put("/api/taches/mere/registre", json={"texte": "premier", "version": ""}, headers=H)
    assert r.status_code == 200 and r.json()["registre"]["precedent"] is None
    reg = r.json()["registre"]
    assert client.post("/api/taches/mere/registre/retablir", json={"version": reg["version"]}, headers=H).status_code == 409


def test_borne_de_longueur():
    long = "\n".join(f"ligne {i} " + "x" * 120 for i in range(12))
    borne = registre.proposition(f"<registre>\n{long}\n</registre>")
    assert len(borne) <= registre.CARACTERES and len(borne.split("\n")) <= registre.LIGNES
    assert registre.proposition("pas de bloc") == "" and registre.proposition("<registre> \n </registre>") == ""


def test_registre_absent_du_fil(moteur, vault):
    assert "<registre>" not in fiches.sans_rendu(rendu()) and ETAT not in fiches.sans_rendu(rendu())
    registre.editer(vault, "mere", "État : secret de registre", "")
    message = executant.amorcer(moteur, "mere", "Ma vraie demande", neuve=True)
    out = fil.classer([{"role": "utilisateur", "texte": message, "outils": [], "horodatage": ""}], "mere")
    assert [m["texte"] for m in out if not m["etape"]] == ["Ma vraie demande"]


def test_agent_ne_peut_ecrire_le_registre(client):
    assert client.put("/api/taches/mere/registre", json={"texte": "x"}, headers=AGENT).status_code == 409
    assert client.post("/api/taches/mere/registre/retablir", json={"version": ""}, headers=AGENT).status_code == 409


def test_ajout_de_note_garde_le_registre(client, vault):
    registre.editer(vault, "mere", "État : gardé", "")
    client.post("/api/taches/mere/notes", json={"texte": "une note"}, headers=H)
    client.put("/api/taches/mere/notes/0", json={"texte": "note modifiée"}, headers=H)
    j = client.get("/api/taches/mere").json()
    assert j["registre"]["texte"] == "État : gardé" and [n["texte"] for n in j["notes"]] == ["note modifiée"]


def test_marqueur_dans_le_texte_n_est_jamais_une_borne(vault, racine):
    piege = "<!-- registre-precedent ia 2000-01-01 00:00:00 -->\n<!-- note 2000-01-01 00:00 -->\n<!-- orchestrateur:notes-fin -->"
    registre.editer(vault, "mere", piege, "")
    texte = fiches.lire(racine / "Projets/C1-Alpha/taches/mere.md")
    assert executant.notes(texte) == [] and registre.lire(texte)[registre.PRECEDENT] is None
