"""Envoi d'un fichier par Telegram (sendDocument / sendPhoto) : légende, réponse routée vers la tâche,
fichier absent, sensible ou trop lourd refusé (INV-TELEGRAM-6), tâche prise de la clé de l'agent (INV-IDENTITE-1),
CLI `orch telegram --fichier` avec chemin absolu."""

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, cli, identite_agent
from goldenbrain.moteur import Moteur
from goldenbrain.telegram_upload import UPLOAD_MAX, send_upload
from goldenbrain.vault import Invalide
from test_telegram import CHAT, relever, tg  # noqa: F401  (fixture et aide partagées)

H = {"X-Orchestrateur": "1"}


def sent(tg):  # noqa: F811
    return [e for e in tg.envoyes if e.get("methode")]


def write(path: Path, content: bytes = b"secret") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_pdf_envoye_en_document_avec_legende_et_route_de_la_reponse(config, vault, faux, tg, tmp_path):  # noqa: F811
    pdf = tmp_path / "facture.pdf"
    pdf.write_bytes(b"%PDF-1.4 essai")
    cles = []

    async def envoi(c):
        cles.append(await send_upload(c, "t1", str(pdf), "Facture Décathlon"))

    c, _ = relever(config, vault, faux, envoi)
    envoye = tg.envoyes[-1]
    assert envoye["methode"] == "sendDocument"
    assert f'name="chat_id"\r\n\r\n{CHAT}'.encode() in envoye["corps"]
    assert b'name="document"; filename="facture.pdf"' in envoye["corps"]
    assert "Facture Décathlon".encode() in envoye["corps"] and b"%PDF-1.4 essai" in envoye["corps"]
    assert c.etat["routes"][cles[0]] == "t1"  # la réponse à ce message revient à la tâche


def test_image_envoyee_en_photo(config, vault, faux, tg, tmp_path):  # noqa: F811
    image = tmp_path / "ticket.jpg"
    image.write_bytes(b"\xff\xd8jpeg")
    relever(config, vault, faux, lambda c: send_upload(c, "t1", str(image)))
    envoye = tg.envoyes[-1]
    assert envoye["methode"] == "sendPhoto"
    assert b'name="photo"; filename="ticket.jpg"' in envoye["corps"]
    assert b"caption" not in envoye["corps"]  # sans légende, aucun champ caption


def test_fichier_absent_refuse_sans_envoi(config, vault, faux, tg, tmp_path):  # noqa: F811
    with pytest.raises(Invalide):
        relever(config, vault, faux, lambda c: send_upload(c, "t1", str(tmp_path / "absent.pdf")))
    assert not [e for e in tg.envoyes if e.get("methode")]


def test_cli_fichier_envoie_le_chemin_absolu(monkeypatch, tmp_path):
    journal = []
    monkeypatch.setattr(cli, "appeler", lambda m, c, corps=None: journal.append((c, corps)))
    monkeypatch.setenv("ORCH_TACHE", "t9")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "f.pdf").write_bytes(b"%PDF")
    assert cli.main(["telegram", "--fichier", "f.pdf", "--legende", "Reçu"]) == 0
    assert journal == [("/telegram/fichier", {"tache": "t9", "chemin": str(tmp_path / "f.pdf"), "legende": "Reçu"})]


# --- INV-TELEGRAM-6 : ce qui ne sort jamais du poste ----------------------------------------------
@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    return folder


def refused(config, vault, faux, tg, path):  # noqa: F811
    with pytest.raises(Invalide):
        relever(config, vault, faux, lambda c: send_upload(c, "t1", str(path)))
    assert not sent(tg)


@pytest.mark.parametrize("relative", [
    "etat/cle_agents", "etat/telegram.jeton", "etat/sous/dossier.json", "etat/rapport.pdf", "config.toml", "config.toml.bak",
    "livrables/../etat/cle_agents"])
def test_etat_et_configuration_du_serveur_jamais_envoyes(config, vault, faux, tg, relative):  # noqa: F811
    config.chemin = config.donnees / "config.toml"
    (config.donnees / "livrables").mkdir(parents=True)
    refused(config, vault, faux, tg, write(config.donnees / relative))


def test_secrets_declares_hors_de_etat_jamais_envoyes(config, vault, faux, tg, tmp_path):  # noqa: F811
    token, speech, mail = (write(tmp_path / "coffre" / n) for n in ("jeton.txt", "voix.txt", "messagerie.txt"))
    config.telegram.jeton_fichier, config.telegram.transcription_fichier = str(token), str(speech)
    config.messagerie.mdp_fichier = str(mail)
    for path in (token, speech, mail):
        refused(config, vault, faux, tg, path)


@pytest.mark.parametrize("relative", [".ssh/id_bidon", ".config/outil/acces.json", ".netrc", "Documents/cle.pem",
                                      "Documents/coffre.kdbx", ".ssh/cle.key"])
def test_cles_et_fichiers_caches_du_compte_jamais_envoyes(config, vault, faux, tg, home, relative):  # noqa: F811
    refused(config, vault, faux, tg, write(home / relative))


@pytest.mark.skipif(os.name == "nt", reason="liens symboliques POSIX")
def test_lien_symbolique_vers_un_secret_refuse(config, vault, faux, tg, tmp_path):  # noqa: F811
    link = tmp_path / "rapport.pdf"
    link.symlink_to(write(config.donnees / "etat" / "cle_agents"))
    refused(config, vault, faux, tg, link)


@pytest.mark.skipif(not Path("/proc/self/environ").exists(), reason="Linux")
def test_environnement_du_serveur_refuse(config, vault, faux, tg):  # noqa: F811
    refused(config, vault, faux, tg, "/proc/self/environ")


def test_fichier_trop_lourd_refuse_sans_etre_lu(config, vault, faux, tg, tmp_path):  # noqa: F811
    heavy = tmp_path / "film.mp4"
    with heavy.open("wb") as f:
        f.truncate(UPLOAD_MAX + 1)  # fichier creux : la taille sans les octets
    refused(config, vault, faux, tg, heavy)


@pytest.mark.skipif(os.name == "nt", reason="nom interdit sous Windows")
def test_nom_de_fichier_sans_en_tete_injecte(config, vault, faux, tg, tmp_path):  # noqa: F811
    path = write(tmp_path / 'note"\r\nX-Injecte: oui.pdf', b"%PDF")
    relever(config, vault, faux, lambda c: send_upload(c, "t1", str(path)))
    assert b'filename="noteX-Injecte: oui.pdf"' in sent(tg)[-1]["corps"]


@pytest.mark.parametrize("relative", ["home/Documents/facture.pdf", "home/.outil/arbre/rapport.pdf", "home/.outil/arbre/carte.PNG",
                                      "donnees/tmp/t1/export.csv", "donnees/config-notes.md"])
def test_livrable_ordinaire_toujours_envoye(config, vault, faux, tg, home, tmp_path, relative):  # noqa: F811
    path = write(tmp_path / relative, b"livrable")
    relever(config, vault, faux, lambda c: send_upload(c, "t1", str(path)))
    assert b"livrable" in sent(tg)[-1]["corps"]


# --- INV-IDENTITE-1 : la tâche est celle de la clé ------------------------------------------------
@pytest.fixture
def served(config, vault, faux, tg):  # noqa: F811
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as client:
        yield client


def as_agent(config, task):
    return {**H, "X-Orch-Cle": identite_agent.emettre(config.donnees, task, 0)}


def routes_of(config):
    return json.loads((config.donnees / "etat" / "telegram.json").read_text(encoding="utf-8"))["routes"]


def test_agent_ne_recoit_ni_ne_detourne_la_reponse_d_une_autre_tache(config, served, tg, tmp_path):  # noqa: F811
    pdf = write(tmp_path / "facture.pdf", b"%PDF")
    r = served.post("/api/telegram/fichier", json={"tache": "enfant", "chemin": str(pdf)}, headers=as_agent(config, "mere"))
    assert r.status_code == 200 and routes_of(config)[r.json()] == "mere"
    r = served.post("/api/telegram/question", json={"tache": "enfant", "texte": "On y va ?"}, headers=as_agent(config, "mere"))
    assert r.status_code == 200 and set(routes_of(config).values()) == {"mere"}


def test_fichier_pour_une_tache_inconnue_refuse(config, served, tg, tmp_path):  # noqa: F811
    pdf = write(tmp_path / "facture.pdf", b"%PDF")
    assert served.post("/api/telegram/fichier", json={"tache": "absente", "chemin": str(pdf)}, headers=H).status_code == 404
    assert not sent(tg)


def test_utilisateur_designe_la_tache_de_son_choix(config, served, tg, tmp_path):  # noqa: F811
    pdf = write(tmp_path / "facture.pdf", b"%PDF")
    r = served.post("/api/telegram/fichier", json={"tache": "enfant", "chemin": str(pdf)}, headers=H)
    assert r.status_code == 200 and routes_of(config)[r.json()] == "enfant"
