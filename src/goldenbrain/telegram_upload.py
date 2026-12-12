"""Envoi d'un fichier (PDF, image) sur Telegram : sendDocument, ou sendPhoto pour une image, en multipart,
avec légende ; la réponse à ce message est routée vers la tâche. Hors de telegram.py, plein à 500 lignes.
Frontières : appelé par api_telegram (POST /telegram/fichier) ; lit l'état et le client du Connecteur.
INV-TELEGRAM-1 : une seule discussion autorisée ; INV-VAULT-2 : l'état est sauvé par Connecteur._sauver."""

from __future__ import annotations

import json
import urllib.request
import uuid
from pathlib import Path

from . import langues
from .telegram import Connecteur, ErreurTelegram, dans_un_fil, masquer
from .vault import Invalide

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
CAPTION_MAX = 1024  # plafond de légende de Telegram


async def send_upload(conn: Connecteur, task: str, path: str, caption: str = "") -> str:
    """Envoie le fichier à la première discussion autorisée ; rend la clé du message envoyé."""
    if not (conn.cfg.actif and conn.cfg.discussions):
        raise Invalide(langues.t("serveur.telegram.desactive"))
    file_path = Path(path)
    if not file_path.is_file():
        raise Invalide(langues.t("serveur.telegram.fichier_absent", chemin=path))
    if len(caption) > CAPTION_MAX:
        raise Invalide(langues.t("serveur.telegram.legende_longue"))
    chat = str(conn.cfg.discussions[0])
    method, field = ("sendPhoto", "photo") if file_path.suffix.lower() in PHOTO_SUFFIXES else ("sendDocument", "document")
    fields = {"chat_id": chat, **({"caption": caption} if caption else {})}
    result = await dans_un_fil(_post_upload, conn.client(), method, fields, file_path, field)
    key = f"{chat}:{result['message_id']}"
    conn.etat["routes"][key] = task
    conn._sauver()
    return key


def _post_upload(client, method: str, fields: dict, file_path: Path, field: str):
    """Appel multipart : les champs en texte, le fichier au champ `field`. Même contrôle de réponse que Client.appel."""
    boundary = uuid.uuid4().hex
    body = b"".join(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
                    for name, value in fields.items())
    file_name = file_path.name.replace('"', "")
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{file_name}\"\r\n"
             "Content-Type: application/octet-stream\r\n\r\n").encode("utf-8")
    body += file_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode("utf-8")
    req = urllib.request.Request(f"{client.api}/bot{client.jeton}/{method}", data=body,
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        reply = json.loads(client._ouvrir(req, 120).decode("utf-8"))
    except ValueError:
        raise ErreurTelegram(langues.t("serveur.telegram.reponse_illisible", methode=method)) from None
    if not reply.get("ok"):
        raise ErreurTelegram(masquer(f"{method} : {reply.get('description', 'refus')}", client.jeton))
    return reply.get("result")
