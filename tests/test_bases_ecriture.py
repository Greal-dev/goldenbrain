"""Bases modifiables (INV-BASES-2) : réécriture d'une seule ligne de frontmatter, conflit 409,
création de ligne, fiches de tâche refusées."""

import pytest
from fastapi.testclient import TestClient

from conftest import ecrire
from orchestrateur import api, fiches
from orchestrateur.bases_ecriture import poser, valider_nom
from orchestrateur.moteur import Moteur
from orchestrateur.vault import Invalide

H = {"X-Orchestrateur": "1"}
NOTE = ("---\n# commentaire de tête\ntitre: 'Loyer : janvier'\nmontant: 800  # en euros\n"
        "locataire: \"[[Durand]]\"\ntags: [loyer, a]\nlistes:\n  - un\n  - deux\nautre: x\n---\n# Corps\n")


def _seule_ligne_changee(avant: str, apres: str, attendue: str) -> None:
    a, b = avant.splitlines(keepends=True), apres.splitlines(keepends=True)
    diff = [(x, y) for x, y in zip(a, b, strict=True) if x != y]
    assert [y for _, y in diff] == [attendue], diff


def test_nombre_seule_sa_ligne_change_commentaire_garde():
    _seule_ligne_changee(NOTE, poser(NOTE, "montant", 950), "montant: 950  # en euros\n")


def test_guillemets_conserves_et_lien_quote():
    _seule_ligne_changee(NOTE, poser(NOTE, "titre", "Loyer d'été"), "titre: 'Loyer d''été'\n")
    _seule_ligne_changee(NOTE, poser(NOTE, "locataire", "[[Martin]]"), 'locataire: "[[Martin]]"\n')
    apres = poser(NOTE, "autre", "[[Petit]]")  # valeur nue d'origine : le lien exige des guillemets
    assert fiches.frontmatter(apres)["autre"] == "[[Petit]]"


def test_liste_en_ligne_et_en_bloc():
    _seule_ligne_changee(NOTE, poser(NOTE, "tags", ["loyer", "b, c", "true"]),
                         'tags: [loyer, "b, c", "true"]\n')
    apres = poser(NOTE, "listes", ["trois", "un"])
    assert "listes:\n  - trois\n  - un\nautre: x\n" in apres
    assert fiches.frontmatter(apres)["listes"] == ["trois", "un"]


def test_date_case_et_texte_qui_ressemble_a_autre_chose():
    fm = fiches.frontmatter(poser(poser(poser(NOTE, "date", "2026-07-05"), "paye", True), "autre", "true"))
    assert fm["date"] == "2026-07-05" and fm["paye"] is True and fm["autre"] == "true"
    assert "date: 2026-07-05\npaye: true\n---\n" in poser(poser(NOTE, "date", "2026-07-05"), "paye", True)


def test_cle_absente_ajoutee_en_fin_et_note_sans_frontmatter():
    apres = poser(NOTE, "neuve", "ok")
    assert apres == NOTE.replace("autre: x\n---", "autre: x\nneuve: ok\n---")
    assert poser("# Corps\n", "montant", 3) == "---\nmontant: 3\n---\n# Corps\n"


def test_valeur_videe_la_propriete_reste():
    apres = poser(NOTE, "montant", "")
    _seule_ligne_changee(NOTE, apres, "montant:  # en euros\n")
    assert "montant" in fiches.frontmatter(apres) and fiches.frontmatter(apres)["montant"] is None
    assert "listes:\nautre: x\n" in poser(NOTE, "listes", [])


@pytest.mark.parametrize("texte", [
    "---\nresume: |\n  ligne 1\n  ligne 2\n---\n",
    "---\nresume: debut\n  suite pliee\n---\n",
    "---\nresume:\n  cle: valeur\n---\n",
    "---\nresume: {a: 1}\n---\n",
])
def test_valeur_multiligne_ou_structuree_refus_propre(texte):
    with pytest.raises(Invalide):
        poser(texte, "resume", "x")


def test_bom_et_crlf_windows_conserves():
    avant = "﻿---\r\nmontant: 800\r\nautre: x\r\n---\r\n# Corps\r\n"
    assert poser(avant, "montant", 9) == "﻿---\r\nmontant: 9\r\nautre: x\r\n---\r\n# Corps\r\n"
    assert poser(avant, "neuve", "a") .endswith("autre: x\r\nneuve: a\r\n---\r\n# Corps\r\n")
    assert poser("﻿# Corps\r\n", "k", 1) == "﻿---\r\nk: 1\r\n---\r\n# Corps\r\n"


@pytest.mark.parametrize("texte", ["---\nmontant: [1\n---\n", "---\nmontant: 1\n", "---\na: 1\na: 2\n---\n",
                                   "---\ntype: tache\nstatut: a-faire\n---\n"])
def test_frontmatter_illisible_doublon_ou_tache_refuse(texte):
    with pytest.raises(Invalide):
        poser(texte, "a", 3)


@pytest.mark.parametrize("nom", ["", "a\nb", ":x", "---", "- x", "# x", "a: b", "[x]", "true", "12", "x" * 81])
def test_nom_de_propriete_invalide(nom):
    with pytest.raises(Invalide):
        valider_nom(nom)


def test_nom_de_propriete_valide():
    assert valider_nom("  Prix unitaire ") == "Prix unitaire" and valider_nom("date_fin") == "date_fin"


# --- routes ---------------------------------------------------------------------------------------
@pytest.fixture
def client(config, vault, faux, racine):
    ecrire(racine, "Base/janvier.md", NOTE)
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url="http://127.0.0.1:8399") as c:
        yield c


def _ligne(client, nom="janvier"):
    d = client.get("/api/bases/table?dossier=Base", headers=H).json()
    return next(l for l in d["lignes"] if l["chemin"] == f"Base/{nom}.md")


def test_route_cellule_ecrit_puis_409_si_changee_ailleurs(client, racine):
    l = _ligne(client)
    r = client.put("/api/bases/cellule", headers=H, json={"chemin": l["chemin"], "propriete": "montant",
                                                          "valeur": 975, "mtime_ns": l["mtime_ns"]})
    assert r.status_code == 200, r.text
    assert r.json()["valeurs"]["montant"] == 975 and r.json()["mtime_ns"] != l["mtime_ns"]
    assert "montant: 975  # en euros\n" in (racine / "Base/janvier.md").read_text(encoding="utf-8")
    avant = (racine / "Base/janvier.md").read_bytes()
    r = client.put("/api/bases/cellule", headers=H, json={"chemin": l["chemin"], "propriete": "montant",
                                                          "valeur": 1, "mtime_ns": l["mtime_ns"]})
    assert r.status_code == 409 and r.json()["courante"]["valeurs"]["montant"] == 975
    assert (racine / "Base/janvier.md").read_bytes() == avant


def test_route_cellule_fiche_de_tache_refusee(client, racine):
    chemin = "Projets/C1-Alpha/taches/mere.md"
    mtime = str((racine / chemin).stat().st_mtime_ns)
    avant = (racine / chemin).read_bytes()
    r = client.put("/api/bases/cellule", headers=H, json={"chemin": chemin, "propriete": "statut",
                                                          "valeur": "fait", "mtime_ns": mtime})
    assert r.status_code == 400 and (racine / chemin).read_bytes() == avant


def test_route_cellule_hors_vault_404(client):
    r = client.put("/api/bases/cellule", headers=H, json={"chemin": "../x.md", "propriete": "a",
                                                          "valeur": 1, "mtime_ns": "0"})
    assert r.status_code == 404


def test_route_nouvelle_ligne_kebab_et_colonnes_vides(client, racine):
    r = client.post("/api/bases/ligne", headers=H, json={"dossier": "Base", "nom": "Loyer Février 2026",
                                                         "proprietes": ["montant", "tags", "montant"]})
    assert r.status_code == 201, r.text
    assert r.json()["chemin"] == "Base/loyer-fevrier-2026.md"
    assert (racine / "Base/loyer-fevrier-2026.md").read_text(encoding="utf-8") == "---\nmontant:\ntags:\n---\n"
    assert _ligne(client, "loyer-fevrier-2026")["valeurs"] == {"montant": None, "tags": None}
    again = client.post("/api/bases/ligne", headers=H, json={"dossier": "Base", "nom": "loyer-fevrier-2026"})
    assert again.status_code == 409


@pytest.mark.parametrize("corps", [{"dossier": "Base", "nom": "???"},
                                   {"dossier": "Base", "nom": "x", "proprietes": ["a\nb"]},
                                   {"dossier": "Projets/C1-Alpha/taches", "nom": "fausse"}])
def test_route_nouvelle_ligne_refusee(client, corps):
    assert client.post("/api/bases/ligne", headers=H, json=corps).status_code == 400
