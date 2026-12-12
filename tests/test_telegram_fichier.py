"""Envoi d'un fichier par Telegram (sendDocument / sendPhoto) : légende, réponse routée vers la tâche,
fichier absent refusé, CLI `orch telegram --fichier` avec chemin absolu."""

import pytest

from goldenbrain import cli
from goldenbrain.telegram_upload import send_upload
from goldenbrain.vault import Invalide
from test_telegram import CHAT, relever, tg  # noqa: F401  (fixture et aide partagées)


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
