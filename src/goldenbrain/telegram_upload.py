"""Envoi d'un fichier (PDF, image) sur Telegram : sendDocument, ou sendPhoto pour une image, en multipart,
avec légende ; la réponse à ce message est routée vers la tâche. Un fichier de l'agent ops est marqué `/ops`
et va à la discussion qui l'a demandé (INV-OPS-3). Hors de telegram.py, plein à 500 lignes.
Frontières : appelé par api_telegram (POST /telegram/fichier) ; lit l'état et le client du Connecteur.
INV-TELEGRAM-1 : une seule discussion autorisée ; INV-TELEGRAM-6 : ni secret, ni fichier trop lourd, ni nom brut dans
l'en-tête ; INV-VAULT-2 : l'état est sauvé par Connecteur._sauver."""

from __future__ import annotations

import json
import urllib.request
import uuid
from pathlib import Path

from . import langues, mail_imap, telegram_ops
from .telegram import Connecteur, ErreurTelegram, dans_un_fil, masquer
from .vault import Invalide

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
CAPTION_MAX = 1024  # plafond de légende de Telegram
UPLOAD_MAX = 50 * 1024 * 1024  # plafond d'envoi d'un bot Telegram
# Un agent travaille parfois dans un dossier caché du compte : ses documents en sortent, le reste non.
DOCUMENT_SUFFIXES = PHOTO_SUFFIXES | {".pdf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".md", ".html", ".csv"}
KEY_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".kdbx", ".gpg"}
SYSTEM_ROOTS = {"proc", "sys", "dev", "run"}


def is_sensitive(config, real: Path) -> bool:
    """INV-TELEGRAM-6 : `real` (liens et « .. » résolus) porte-t-il un secret du serveur ou du compte ?
    Garde contre l'envoi direct ; un agent qui recopie le secret ailleurs la contourne."""
    suffix = real.suffix.lower()
    declared = {Path(f).resolve() for f in (config.telegram.jeton_fichier, config.telegram.transcription_fichier,
                                            mail_imap.compte(config).fichier_mdp) if f}
    settings = Path(config.chemin).resolve().parent if config.chemin else config.donnees.resolve()
    return (real.is_relative_to((config.donnees / "etat").resolve()) or real in declared
            or (real.parent == settings and real.name.lower().startswith("config.toml"))
            or suffix in KEY_SUFFIXES or (real.parts[0] == "/" and real.parts[1] in SYSTEM_ROOTS)
            or (suffix not in DOCUMENT_SUFFIXES and any(part.startswith(".") for part in real.parts)))


async def send_upload(conn: Connecteur, task: str, path: str, caption: str = "") -> str:
    """Envoie le fichier à la discussion de la tâche ; rend la clé du message envoyé."""
    if not (conn.cfg.actif and conn.cfg.discussions):
        raise Invalide(langues.t("serveur.telegram.desactive"))
    file_path = Path(path)
    if not file_path.is_file():
        raise Invalide(langues.t("serveur.telegram.fichier_absent", chemin=path))
    real = file_path.resolve()  # contrôlé puis lu : un lien ne change pas de cible entre les deux
    if is_sensitive(conn.config, real):
        raise Invalide(langues.t("serveur.telegram.fichier_sensible", chemin=path))
    if real.stat().st_size > UPLOAD_MAX:
        raise Invalide(langues.t("serveur.telegram.fichier_lourd", max=UPLOAD_MAX // 1024 ** 2))
    if telegram_ops.is_ops(conn, task):
        caption = telegram_ops.mark(caption).strip()  # INV-OPS-3
    if len(caption) > CAPTION_MAX:
        raise Invalide(langues.t("serveur.telegram.legende_longue"))
    chat = telegram_ops.destination(conn, task)
    method, field = ("sendPhoto", "photo") if file_path.suffix.lower() in PHOTO_SUFFIXES else ("sendDocument", "document")
    fields = {"chat_id": chat, **({"caption": caption} if caption else {})}
    result = await dans_un_fil(_post_upload, conn.client(), method, fields, real, field, file_path.name)
    key = f"{chat}:{result['message_id']}"
    conn.etat["routes"][key] = task
    telegram_ops.spoken(conn, task)
    conn._sauver()
    return key


def _post_upload(client, method: str, fields: dict, file_path: Path, field: str, name: str):
    """Appel multipart : les champs en texte, le fichier au champ `field`. Même contrôle de réponse que Client.appel."""
    boundary = uuid.uuid4().hex
    body = b"".join(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\"\r\n\r\n{value}\r\n".encode("utf-8")
                    for key, value in fields.items())
    file_name = "".join(ch for ch in name if ch.isprintable() and ch != '"')  # aucun saut de ligne dans l'en-tête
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
