"""Édition des `.md` et `.txt` hors vault : écriture atomique, contrôle de version (INV-NOTE-2), garde-fous du lecteur."""

import sys

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, lecteur
from goldenbrain.config_lecteur import ConfigLecteur
from goldenbrain.moteur import Moteur
from conftest import ecrire, tache_md

H = {"X-Orchestrateur": "1"}
LOCAL = "http://127.0.0.1:8399"


@pytest.fixture
def moteur(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/chantier.md", tache_md(titre="Chantier"))
    ecrire(racine, "Projets/C1-Alpha/notes/rapport.md", "---\ntype: note\n---\n\n# Rapport\n")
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


def test_ecriture_hors_vault_reussit(client, dossier):
    f = dossier / "notes.md"
    f.write_text("# Titre\n", encoding="utf-8")
    v = client.get("/api/lecteur/edition", params={"chemin": str(f)}).json()
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "# Nouveau\n", "mtime_ns": v["mtime_ns"]}, headers=H)
    assert r.status_code == 200
    assert f.read_text(encoding="utf-8") == "# Nouveau\n"
    assert r.json()["contenu"] == "# Nouveau\n"


def test_version_changee_renvoie_409_sans_rien_ecrire(client, dossier):
    f = dossier / "notes.txt"
    f.write_text("avant\n", encoding="utf-8")
    v = client.get("/api/lecteur/edition", params={"chemin": str(f)}).json()
    f.write_text("modifié ailleurs\n", encoding="utf-8")
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "mien\n", "mtime_ns": v["mtime_ns"]}, headers=H)
    assert r.status_code == 409
    assert r.json()["courante"]["contenu"] == "modifié ailleurs\n"
    assert f.read_text(encoding="utf-8") == "modifié ailleurs\n"


def test_hors_racine_refuse_403(client, dossier, tmp_path):
    dehors = tmp_path / "dehors.md"
    dehors.write_text("secret\n", encoding="utf-8")
    r = client.put("/api/lecteur/edition", json={"chemin": str(dehors), "contenu": "x", "mtime_ns": "1"}, headers=H)
    assert r.status_code == 403
    assert dehors.read_text(encoding="utf-8") == "secret\n"


def test_png_refuse_400(client, dossier):
    f = dossier / "image.png"
    f.write_bytes(b"\x89PNG\r\n")
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "x", "mtime_ns": str(f.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 400
    assert f.read_bytes() == b"\x89PNG\r\n"


def test_note_du_vault_refusee_400(client, racine):
    chemin = racine / "Projets/C1-Alpha/notes/rapport.md"
    r = client.put("/api/lecteur/edition", json={"chemin": str(chemin), "contenu": "x", "mtime_ns": str(chemin.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 400
    assert "# Rapport" in chemin.read_text(encoding="utf-8")


def test_crlf_et_bom_conserves(client, dossier):
    f = dossier / "crlf.txt"
    f.write_bytes("﻿un\r\ndeux\r\n".encode("utf-8"))
    v = client.get("/api/lecteur/edition", params={"chemin": str(f)}).json()
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "un\ntrois\n", "mtime_ns": v["mtime_ns"]}, headers=H)
    assert r.status_code == 200
    assert f.read_bytes() == "﻿un\r\ntrois\r\n".encode("utf-8")


def test_agent_ne_peut_pas_ecrire_403(client, dossier):
    f = dossier / "agent.md"
    f.write_text("a\n", encoding="utf-8")
    entetes = {**H, "x-orch-tache": "2026-01-01-tache"}
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "b", "mtime_ns": str(f.stat().st_mtime_ns)}, headers=entetes)
    assert r.status_code == 403
    assert f.read_text(encoding="utf-8") == "a\n"


def test_sans_suffixe_texte_editable(client, dossier):
    f = dossier / "Notes - 2nd cerveau & formation"
    f.write_text("# Notes\n", encoding="utf-8")
    v = client.get("/api/lecteur/edition", params={"chemin": str(f)})
    assert v.status_code == 200
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "# Notes modifiées\n", "mtime_ns": v.json()["mtime_ns"]}, headers=H)
    assert r.status_code == 200
    assert f.read_text(encoding="utf-8") == "# Notes modifiées\n"


def test_sans_suffixe_binaire_refuse_400(client, dossier):
    f = dossier / "programme"
    f.write_bytes(b"\x7fELF\x00\x01\x02")
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "x", "mtime_ns": str(f.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 400
    assert f.read_bytes() == b"\x7fELF\x00\x01\x02"


def test_sans_suffixe_shebang_refuse_400(client, dossier):
    f = dossier / "outil"
    f.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "x", "mtime_ns": str(f.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 400
    assert f.read_text(encoding="utf-8") == "#!/bin/sh\necho ok\n"


def test_sans_suffixe_elf_sans_octet_nul_refuse_400(client, dossier):
    f = dossier / "charge"
    f.write_bytes(b"\x7fELFxyz\n")
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "x", "mtime_ns": str(f.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 400
    assert f.read_bytes() == b"\x7fELFxyz\n"


@pytest.mark.skipif(sys.platform == "win32", reason="bit d'exécution sans sens sous Windows")
def test_sans_suffixe_executable_texte_refuse_400(client, dossier):
    f = dossier / "lanceur"
    f.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    f.chmod(0o755)
    r = client.put("/api/lecteur/edition", json={"chemin": str(f), "contenu": "x", "mtime_ns": str(f.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 400
    assert f.read_text(encoding="utf-8") == "#!/bin/sh\necho ok\n"


def test_sans_suffixe_hors_racine_refuse_403(client, dossier, tmp_path):
    dehors = tmp_path / "sans-suffixe"
    dehors.write_text("secret\n", encoding="utf-8")
    r = client.put("/api/lecteur/edition", json={"chemin": str(dehors), "contenu": "x", "mtime_ns": str(dehors.stat().st_mtime_ns)}, headers=H)
    assert r.status_code == 403
    assert dehors.read_text(encoding="utf-8") == "secret\n"
