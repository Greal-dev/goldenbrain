"""INV-LECTEUR-IA-1 : barre IA du lecteur sur un .md/.txt hors vault — proposition seulement, application par la route
d'édition (contrôle de version), poste seul. Adaptateur factice ; fichiers sous tmp_path."""

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, lecteur
from goldenbrain.config_lecteur import ConfigLecteur
from goldenbrain.harnais import Evenement
from goldenbrain.moteur import Moteur

H = {"X-Orchestrateur": "1"}
LOCAL = "http://127.0.0.1:8399"
CORPS = "---\ntype: note\n---\n# Titre\nun texte à reformuler\n"


@pytest.fixture
def dossier(config, tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    config.lecteur = ConfigLecteur(dossiers=[str(d)])
    lecteur.vider_cache()
    return d


@pytest.fixture
def client(config, vault, faux, dossier):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=LOCAL) as c:
        yield c


def ia(client, chemin, action="reformuler", consigne="", entetes=H):
    return client.post("/api/lecteur/ia", headers=entetes, json={"chemin": str(chemin), "action": action, "consigne": consigne})


def test_proposition_rend_le_texte_complet_sans_rien_ecrire(client, faux, dossier):
    f = dossier / "note.md"
    f.write_text(CORPS, encoding="utf-8")
    faux.scenario = [Evenement("fin", texte="<proposition>un texte reformulé</proposition>")]
    j = ia(client, f).json()
    assert j["nouveau"] == "---\ntype: note\n---\nun texte reformulé\n"  # frontmatter conservée, fin de ligne conservée
    assert j["original"] == "# Titre\nun texte à reformuler\n"
    assert j["mtime_ns"] and j["contenu"] == CORPS
    assert f.read_text(encoding="utf-8") == CORPS  # proposition seulement
    assert "un texte à reformuler" in faux.lances[-1]["message"]


def test_txt_commencant_par_tirets_garde_son_texte_entier(client, faux, dossier):
    f = dossier / "brut.txt"
    f.write_text("---\nligne\n", encoding="utf-8")
    faux.scenario = [Evenement("fin", texte="<proposition>résumé</proposition>")]
    j = ia(client, f, "resumer").json()
    assert j["original"] == "---\nligne\n"  # un .txt n'a pas de frontmatter à mettre à part
    assert j["nouveau"] == "résumé\n"


def test_application_par_la_route_d_edition_puis_conflit_si_version_depassee(client, faux, dossier):
    f = dossier / "note.md"
    f.write_text(CORPS, encoding="utf-8")
    faux.scenario = [Evenement("fin", texte="<proposition>nouveau</proposition>")]
    j = ia(client, f).json()
    ok = client.put("/api/lecteur/edition", headers=H, json={"chemin": str(f), "contenu": j["nouveau"], "mtime_ns": j["mtime_ns"]})
    assert ok.status_code == 200 and f.read_text(encoding="utf-8") == j["nouveau"]
    perime = client.put("/api/lecteur/edition", headers=H, json={"chemin": str(f), "contenu": CORPS, "mtime_ns": j["mtime_ns"]})
    assert perime.status_code == 409 and perime.json()["courante"]["contenu"] == j["nouveau"]


def test_action_inconnue_ou_libre_sans_consigne_refusees(client, faux, dossier):
    f = dossier / "note.md"
    f.write_text(CORPS, encoding="utf-8")
    assert ia(client, f, "traduire").status_code == 400
    assert ia(client, f, "libre").status_code == 400


def test_consigne_libre_transmise_au_modele(client, faux, dossier):
    f = dossier / "note.md"
    f.write_text(CORPS, encoding="utf-8")
    faux.scenario = [Evenement("fin", texte="<proposition>- liste</proposition>")]
    assert ia(client, f, "libre", "mets en liste").status_code == 200
    assert "mets en liste" in faux.lances[-1]["message"]


def test_agent_refuse(client, faux, dossier):
    f = dossier / "note.md"
    f.write_text(CORPS, encoding="utf-8")
    faux.lances.clear()
    r = ia(client, f, entetes={"X-Orchestrateur": "1", "x-orch-tache": "t1"})
    assert r.status_code >= 400
    assert faux.lances == []  # aucun appel de modèle lancé pour un agent
