"""INV-ARCHIVISTE-1 : « Ranger avec l'archiviste » — discussion à plusieurs échanges (historique renvoyé), contexte
borné (arborescence, règles déclarées tronquées), propositions vérifiées sans écriture ; « Déplacer ici » par le
déplacement existant (liens entrants réécrits), « Appliquer » ne change que les clés proposées ; refus d'un agent."""

import json

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, archiviste
from orchestrateur.config import ConfigRole
from orchestrateur.harnais import Evenement
from orchestrateur.moteur import Moteur

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
NOTE = "Inbox/idee-plomberie.md"
CORPS = "---\n# commentaire gardé\ntype: capture\nstatut: brut   # à trier\n---\nappeler le plombier jeudi\n"
SOURCE = "Projets/C1-Alpha/journal.md"


def fin(reponse="Je propose de ranger.", **props):
    return [Evenement("fin", texte=f"<reponse>{reponse}</reponse><propositions>{json.dumps(props)}</propositions>")]


@pytest.fixture
def client(config, vault, faux, racine):
    config.moteurs_par_role["archiviste"] = ConfigRole(harnais="claude", modele="petit")
    (racine / "Inbox").mkdir(exist_ok=True)
    (racine / NOTE).write_text(CORPS, encoding="utf-8")
    (racine / SOURCE).write_text("voir [[Inbox/idee-plomberie]]\n", encoding="utf-8")
    (racine / "_regles").mkdir()
    (racine / "_regles/rangement.md").write_text("Toute capture va dans son projet.\n" + "x" * 30_000, encoding="utf-8")
    (racine / "_regles/index.md").write_text("JAMAIS LU : budget épuisé", encoding="utf-8")
    config.archiviste.regles = ["_regles/rangement.md", "../hors.md", "_regles/index.md"]
    with TestClient(api.creer_app(config, Moteur(config, vault, {"claude": faux})), base_url=BASE) as c:
        yield c


def discuter(client, message="", historique=(), entetes=H, chemin=NOTE):
    return client.post("/api/vault/note/archiviste", headers=entetes,
                       json={"chemin": chemin, "message": message, "historique": list(historique)})


def test_discussion_a_deux_echanges_transmet_l_historique(client, faux, racine):
    faux.scenario = fin(emplacement={"dossier": "Projets/C1-Alpha", "nom": "plomberie", "motif": "projet maison"})
    j1 = discuter(client).json()
    assert j1["propositions"]["emplacement"]["chemin"] == "Projets/C1-Alpha/plomberie.md" and j1["tour"]
    premier = faux.lances[-1]["message"]
    assert "type: capture" in premier and "appeler le plombier" in premier  # frontmatter et corps fournis
    assert "Projets/C1-Alpha" in premier.split("<arborescence>")[1]  # arborescence des dossiers
    assert ".git" not in premier.split("<arborescence>")[1].split("</arborescence>")[0]
    faux.scenario = fin("Révisé.", emplacement={"dossier": "Projets", "nom": "plomberie"})
    hist = [{"role": "utilisateur", "texte": "Propose"}, {"role": "archiviste", "texte": j1["tour"]}]
    j2 = discuter(client, "plutôt à la racine des projets", hist).json()
    second = faux.lances[-1]["message"]
    assert "[archiviste] <reponse>Je propose de ranger." in second and "[utilisateur] plutôt à la racine" in second
    assert j2["reponse"] == "Révisé." and j2["propositions"]["emplacement"]["chemin"] == "Projets/plomberie.md"
    assert (racine / NOTE).read_text(encoding="utf-8") == CORPS  # aucune écriture sans geste


def test_regles_declarees_incluses_tronquees_et_hors_vault_ignore(client, faux):
    faux.scenario = fin()
    discuter(client)
    msg = faux.lances[-1]["message"]
    regles = msg.split("<regles>")[1].split("</regles>")[0]
    assert "Toute capture va dans son projet." in regles and "[… tronqué]" in regles
    assert len(regles) < archiviste.REGLES_MAX + 200 and "JAMAIS LU" not in regles and "hors.md" not in regles


def test_propositions_verifiees_hors_vault_ecarte_notes_inexistantes_ecartees(client, faux):
    faux.scenario = fin(emplacement={"dossier": "../dehors", "nom": "x"},
                        frontmatter={"type": "capture", "projet": "C1-Alpha", "mauvaise clé": "x"},
                        liens=[{"cible": "Projets/C1-Alpha/journal", "motif": "même sujet"}, {"cible": "inexistante"}],
                        voisines=[{"chemin": "Projets/C1-Alpha/journal.md"}],
                        suggestions=[{"texte": "Créer une tâche", "tache": {"titre": "Appeler le plombier"}}])
    p = discuter(client).json()["propositions"]
    assert p["emplacement"] is None  # chemin hors vault refusé (INV-NOTE-1)
    assert p["frontmatter"] == {"cles": {"projet": "C1-Alpha"}, "avant": {"projet": None}}  # inchangée et invalide écartées
    assert p["liens"] == [{"chemin": SOURCE, "motif": "même sujet"}] and p["voisines"] == []  # dédoublonnées
    t = p["suggestions"][0]["tache"]
    assert t["titre"] == "Appeler le plombier" and "[[Inbox/idee-plomberie]]" in t["description"]


def test_appliquer_ne_touche_que_les_cles_proposees_puis_s_annule(client, racine):
    n = client.get(f"/api/vault/note?chemin={NOTE}").json()
    r = client.post("/api/vault/note/archiviste/rediger", headers=H, json={
        "chemin": NOTE, "frontmatter": {"statut": "range", "projet": "C1-Alpha"}, "liens": [SOURCE, "absente"]}).json()
    assert r["contenu"] == ("---\n# commentaire gardé\ntype: capture\nstatut: range\nprojet: C1-Alpha\n---\n"
                            "appeler le plombier jeudi\n\n- [[Projets/C1-Alpha/journal]]\n")
    assert (racine / NOTE).read_text(encoding="utf-8") == CORPS  # calcul seul
    e = client.put("/api/vault/note", headers=H, json={"chemin": NOTE, "contenu": r["contenu"], "mtime_ns": r["mtime_ns"]})
    assert e.status_code == 200 and (racine / NOTE).read_text(encoding="utf-8") == r["contenu"]
    client.put("/api/vault/note", headers=H, json={"chemin": NOTE, "contenu": n["contenu"], "mtime_ns": e.json()["mtime_ns"]})
    assert (racine / NOTE).read_text(encoding="utf-8") == CORPS  # annulable


def test_deplacer_ici_reecrit_les_liens_entrants(client, faux, racine):
    faux.scenario = fin(emplacement={"dossier": "Projets/C1-Alpha/notes", "nom": "plomberie"})
    e = discuter(client).json()["propositions"]["emplacement"]
    assert e["nouveau_dossier"] is True
    r = client.post("/api/vault/note/deplacer", headers=H, json={"chemin": NOTE, "vers": e["chemin"], "creer_dossier": True})
    assert r.status_code == 200 and r.json()["fichiers_reecrits"] == 1
    assert "[[Projets/C1-Alpha/notes/plomberie]]" in (racine / SOURCE).read_text(encoding="utf-8")
    assert client.post("/api/vault/note/deplacer", headers=H,
                       json={"chemin": e["chemin"], "vers": "../dehors.md"}).status_code == 409  # hors vault refusé


def test_agent_refuse_et_note_absente(client, faux):
    faux.scenario = fin()
    agent = {**H, "X-Orch-Tache": "enfant"}
    assert discuter(client, entetes=agent).status_code == 409
    assert client.post("/api/vault/note/archiviste/rediger", headers=agent, json={"chemin": NOTE}).status_code == 409
    assert discuter(client, chemin="Inbox/absente.md").status_code == 404
    assert discuter(client, chemin="../dehors.md").status_code == 404
    assert not faux.lances


def test_reponse_illisible_et_erreur_du_modele(client, faux):
    faux.scenario = [Evenement("fin", texte="")]
    assert discuter(client).json()["erreur"]
    faux.scenario = [Evenement("fin", texte="texte libre seulement <propositions>pas du json</propositions>")]
    j = discuter(client).json()
    assert j["reponse"] == "texte libre seulement" and j["propositions"]["emplacement"] is None
    faux.scenario = [Evenement("erreur", texte="panne")]
    assert discuter(client).json()["erreur"]  # lisible, jamais de 500
