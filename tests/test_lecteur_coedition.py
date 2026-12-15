"""Co-édition en direct d'un `.md`/`.txt` du lecteur : détection du changement disque, fusion à trois voies (INV-COEDIT-1)."""

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, lecteur, lecteur_coedition
from goldenbrain.config_lecteur import ConfigLecteur
from goldenbrain.moteur import Moteur
from conftest import ecrire, tache_md

H = {"X-Orchestrateur": "1"}
LOCAL = "http://127.0.0.1:8399"


@pytest.fixture
def moteur(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/chantier.md", tache_md(titre="Chantier"))
    lecteur.vider_cache()
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur):
    with TestClient(api.creer_app(config, moteur), base_url=LOCAL) as c:
        yield c


@pytest.fixture
def dossier(config, tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    config.lecteur = ConfigLecteur(dossiers=[str(d)])
    lecteur.vider_cache()
    return d


def test_version_change_apres_ecriture_disque(client, dossier):
    f = dossier / "notes.md"
    f.write_text("avant\n", encoding="utf-8")
    avant = client.get("/api/lecteur/version", params={"chemin": str(f)}).json()
    f.write_text("après, modifié par un agent\n", encoding="utf-8")
    apres = client.get("/api/lecteur/version", params={"chemin": str(f)}).json()
    assert apres["mtime_ns"] != avant["mtime_ns"]


def test_version_refuse_extension_non_texte(client, dossier):
    f = dossier / "image.png"
    f.write_bytes(b"\x89PNG\r\n")
    r = client.get("/api/lecteur/version", params={"chemin": str(f)})
    assert r.status_code == 400


def test_rechargement_sans_modif_locale_renvoie_le_disque(client, dossier):
    f = dossier / "notes.md"
    f.write_text("ligne 1\n", encoding="utf-8")
    f.write_text("ligne 1 réécrite\n", encoding="utf-8")
    assert client.get("/api/lecteur/edition", params={"chemin": str(f)}).json()["contenu"] == "ligne 1 réécrite\n"


def test_fusion_modifications_disjointes_reussit(client, dossier):
    f = dossier / "notes.md"
    f.write_text("a\nb\nc\n", encoding="utf-8")
    f.write_text("a\nb\nC\n", encoding="utf-8")  # changement du disque en fin
    r = client.post("/api/lecteur/fusion", json={"chemin": str(f), "base": "a\nb\nc\n", "local": "A\nb\nc\n"}, headers=H)
    assert r.status_code == 200
    assert r.json()["statut"] == "fusion"
    assert r.json()["texte"] == "A\nb\nC\n"
    assert f.read_text(encoding="utf-8") == "a\nb\nC\n"  # la fusion n'écrit rien


def test_fusion_meme_ligne_des_deux_cotes_conflit(client, dossier):
    f = dossier / "notes.md"
    f.write_text("a\nb\n", encoding="utf-8")
    f.write_text("Y\nb\n", encoding="utf-8")
    r = client.post("/api/lecteur/fusion", json={"chemin": str(f), "base": "a\nb\n", "local": "X\nb\n"}, headers=H)
    assert r.json()["statut"] == "conflit"
    assert "texte" not in r.json()


def test_fusion_changement_identique_des_deux_cotes_reussit():
    r = lecteur_coedition.fusion("a\nb\n", "a\nZ\n", "a\nZ\n")
    assert r == {"statut": "fusion", "texte": "a\nZ\n"}


def test_fusion_sans_modification_locale_garde_le_disque():
    r = lecteur_coedition.fusion("a\nb\n", "a\nb\n", "a\nb\nc\n")
    assert r == {"statut": "fusion", "texte": "a\nb\nc\n"}


def test_fusion_modifs_qui_se_touchent_conflit():
    # Lignes voisines : Git les tient pour ambiguës, on ne tranche pas en silence
    r = lecteur_coedition.fusion("a\nb\nc\n", "A\nb\nc\n", "a\nB\nc\n")
    assert r == {"statut": "conflit"}


def test_info_editable_suit_la_garde_d_ecriture(client, vault):
    """INV-NOTE-2 : ce que l'écran propose de modifier est ce que le serveur accepte d'écrire, dans le vault compris."""
    for nom, texte, attendu in (("carnet", "x\n", True), ("memo.txt", "x\n", True), ("fiche.md", "x\n", False),
                                ("outil", "#!/bin/sh\n", False), ("page.html", "<p>x</p>", False)):
        ecrire(vault.racine, "Ressources/essai/" + nom, texte)
        info = client.get("/api/lecteur/info", params={"chemin": "Ressources/essai/" + nom}).json()
        assert info["editable"] is attendu, nom
