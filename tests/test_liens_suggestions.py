"""Lier plutôt que recopier (INV-LIEN-3) : suggestions à la création et sur une fiche, lien vers une note,
`orch lier` et `orch creer --lier`, règle de la consigne des tours."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, cli
from orchestrateur.moteur import Moteur
from conftest import ecrire, tache_md

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
ALPHA = "Projets/C1-Alpha"
T = f"{ALPHA}/taches/"


@pytest.fixture
def client(config, vault, faux, racine):
    ecrire(racine, T + "grille.md", tache_md(titre="Refondre la grille tarifaire"))
    ecrire(racine, T + "cautions.md", tache_md(titre="Relancer les cautions tarifaire impayées"))
    ecrire(racine, T + "jardin.md", tache_md(titre="Tondre la pelouse"))
    ecrire(racine, "Ressources/Grille tarifaire 2026.md", "# Grille tarifaire 2026\n\nTarifs des cautions.\n")
    ecrire(racine, "Ressources/Recette des crêpes.md", "# Recette des crêpes\n\nFarine, œufs, lait.\n")
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=BASE) as c:
        yield c


def _proches(client, ident):
    r = client.get(f"/api/rapprochement/taches/{ident}/proches")
    assert r.status_code == 200
    return r.json()


def test_suggestions_de_creation_par_titre_et_description_taches_et_notes(client):
    r = client.get("/api/rapprochement/proches", params={
        "titre": "Grille tarifaire des cautions", "description": "Revoir les tarifs.", "notes": "1"}).json()
    ids = [c["id"] for c in r["candidates"]]
    assert any(i.endswith("grille") for i in ids) and not any(i.endswith("jardin") for i in ids)
    chemins = [n["chemin"] for n in r["notes"]]
    assert chemins[0] == "Ressources/Grille tarifaire 2026.md"
    assert "Ressources/Recette des crêpes.md" not in chemins
    assert not any("/taches/" in c for c in chemins)  # une tâche se suggère comme tâche, jamais comme note
    assert "notes" not in client.get("/api/rapprochement/proches", params={"titre": "Grille tarifaire"}).json()


def test_creer_ne_lie_rien_sans_choix(client):
    r = client.post("/api/taches", json={"titre": "Grille tarifaire des cautions", "conteneur": "Projets/C2-Beta",
                                         "forcer": True}, headers=H)
    assert r.status_code == 201
    t = r.json()
    assert not any(t["liens"][k] for k in ("alimente", "prerequis", "voir_aussi"))
    assert "[[" not in t["corps"] and "Notes liées" not in t["corps"]


def test_proches_non_liees_excluent_liens_et_notes_citees(client):
    p = _proches(client, "grille")
    assert [c["id"] for c in p["taches"]] == ["cautions"]
    assert [n["chemin"] for n in p["notes"]] == ["Ressources/Grille tarifaire 2026.md"]
    assert client.post("/api/taches/grille/liens", json={"type": "voir_aussi", "cible": "cautions"}, headers=H).status_code == 200
    assert client.post("/api/taches/grille/liens/note", json={"cible": "Ressources/Grille tarifaire 2026.md"},
                       headers=H).status_code == 200
    assert _proches(client, "grille") == {"taches": [], "notes": []}


def test_lier_note_ecrit_le_corps_seul_et_refuse_doublon_et_inconnue(client, racine):
    p = racine / T / "grille.md"
    avant = p.read_text(encoding="utf-8")
    r = client.post("/api/taches/grille/liens/note", json={"cible": "[[Grille tarifaire 2026]]"}, headers=H)
    assert r.status_code == 200
    apres = p.read_text(encoding="utf-8")
    assert apres.startswith(avant.split("\n---\n", 1)[0] + "\n---\n")  # INV-VAULT-1 : frontmatter intact
    assert "## Notes liées\n- [[Ressources/Grille tarifaire 2026]]\n" in apres
    assert client.post("/api/taches/grille/liens/note", json={"cible": "Grille tarifaire 2026"}, headers=H).status_code == 409
    assert client.post("/api/taches/grille/liens/note", json={"cible": "[[Absente]]"}, headers=H).status_code == 404


def test_lier_note_ferme_avec_la_famille_liens(client, config):
    config.interface.liens = False  # même garde que le bouton « Lier… » (INV-INTERFACE-1)
    assert client.post("/api/taches/grille/liens/note", json={"cible": "[[Grille tarifaire 2026]]"},
                       headers=H).status_code == 409


def test_consigne_du_tour_porte_la_regle_des_liens(config, vault, faux, racine):
    ecrire(racine, T + "libre.md", tache_md(titre="Libre"))
    c = Moteur(config, vault, {"faux": faux})._consigne("libre")
    assert "[[Nom]]" in c and " lier <id> prerequis|alimente|voir-aussi <cible>" in c
    assert "orch.py\" lier" in c  # `{orch}` rempli : commande complète, comme le reste du gabarit
    assert "--lier" in c


@pytest.fixture
def appels(monkeypatch):
    journal, reponses = [], {
        ("POST", "/taches"): {"id": "n1", "titre": "Neuve"},
        ("GET", "/rapprochement/taches/n1/proches"): {
            "taches": [{"id": "voisine", "statut": "a-faire", "titre": "Voisine"}],
            "notes": [{"chemin": "Ressources/Grille.md", "titre": "Grille"}]},
    }

    def faux(methode, chemin, corps=None):
        journal.append((methode, chemin, corps))
        return reponses.get((methode, chemin), {"id": "n1"})

    monkeypatch.setattr(cli, "appeler", faux)
    monkeypatch.setenv("ORCH_TACHE", "t1")
    return journal


def test_orch_lier_tache_et_note(appels, capsys):
    assert cli.main(["lier", "a", "voir-aussi", "b"]) == 0
    assert appels[-1] == ("POST", "/taches/a/liens", {"type": "voir_aussi", "cible": "b"})
    assert cli.main(["lier", "a", "prerequis", "b"]) == 0
    assert appels[-1] == ("POST", "/taches/a/liens", {"type": "prerequis", "cible": "b"})
    assert cli.main(["lier", "a", "voir-aussi", "[[Grille]]"]) == 0
    assert appels[-1] == ("POST", "/taches/a/liens/note", {"cible": "[[Grille]]"})
    assert "lien posé" in capsys.readouterr().out


def test_orch_lier_refuse_type_inconnu_et_note_en_prerequis(appels, capsys):
    assert cli.main(["lier", "a", "parent", "b"]) == 1
    assert cli.main(["lier", "a", "alimente", "[[Grille]]"]) == 1
    assert appels == [] and "voir-aussi" in capsys.readouterr().err


def test_creer_lier_pose_les_liens_demandes_puis_suggere(appels, capsys):
    assert cli.main(["creer", "Neuve", "--description", "Une phrase utile.", "--lier", "alimente:integ",
                     "--lier", "voir-aussi:[[Grille]]"]) == 0
    assert [a[:2] for a in appels] == [("POST", "/taches"), ("POST", "/taches/n1/liens"),
                                       ("POST", "/taches/n1/liens/note"), ("GET", "/rapprochement/taches/n1/proches")]
    assert appels[1][2] == {"type": "alimente", "cible": "integ"}
    sortie = capsys.readouterr().out
    assert "proches non liées" in sortie and "- voisine [a-faire] Voisine" in sortie and "[[Ressources/Grille]]" in sortie


def test_creer_sans_lier_ne_pose_aucun_lien(appels):
    assert cli.main(["creer", "Neuve", "--description", "Une phrase utile."]) == 0
    assert not any(c.endswith(("/liens", "/liens/note")) for _, c, _ in appels)


def test_creer_lier_mal_forme_ne_cree_rien(appels, capsys):
    assert cli.main(["creer", "Neuve", "--description", "Une phrase utile.", "--lier", "integ"]) == 1
    assert appels == [] and "TYPE:CIBLE" in capsys.readouterr().err
