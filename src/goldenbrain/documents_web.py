"""Documents liés — liens internet : lesquels sont des espaces de travail (SharePoint, OneDrive, Drive, Notion…), leur
titre lisible et leur domaine.

Rôle : une règle simple et testée, sans liste spéculative : hôte d'un espace de travail connu, pas de page de connexion ni
de recherche, pas de ressource statique, et une URL réduite à son chemin (la requête et le fragment, où vivent les jetons
d'accès, sont retirés ; seul `?id=` de Google Drive est conservé, car c'est l'identifiant du fichier).
Frontières : fonctions pures, aucune E/S ; ne décide pas de ce qui est enregistré (c'est `documents.py`).
Invariants portés : INV-DOCS-1 (liens web ; aucun jeton ni code à usage unique n'est affiché ni stocké).
"""

from __future__ import annotations

import os
import re
from urllib.parse import unquote, urlsplit, urlunsplit

# Hôtes et domaines d'espaces de travail ; un sous-domaine (`x.sharepoint.com`) est reconnu.
HOSTS = ("sharepoint.com", "onedrive.live.com", "1drv.ms", "docs.google.com", "drive.google.com",
         "notion.so", "notion.site", "atlassian.net", "github.com")
NOISE_SEGMENTS = {"login", "signin", "sign-in", "logon", "oauth", "oauth2", "auth", "search", "logout"}
NOISE_EXTENSIONS = {"js", "css", "png", "jpg", "jpeg", "gif", "svg", "woff", "woff2", "ico", "map"}
GENERIQUES = {"edit", "view", "preview", "open", "overview", "d", "r", "g", "s", "p", "blob", "tree"}
_URL = re.compile(r"https?://[^\s<>\"'`()\[\]{}]+")
_WITH_ID = "drive.google.com"  # le seul paramètre conservé : `open?id=<identifiant du fichier>`


def est_lien(brut) -> bool:
    return isinstance(brut, str) and brut.strip().lower().startswith(("http://", "https://"))


def normaliser(brut) -> str | None:
    """URL retenue, normalisée (hôte en minuscules, sans requête, sans fragment, sans identifiants) ; None si elle
    n'est pas un espace de travail, est une page de connexion ou de recherche, ou une ressource statique."""
    if not isinstance(brut, str):
        return None
    try:
        parts = urlsplit(brut.strip())
        host = parts.hostname or ""
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host:
        return None
    if not any(host == h or host.endswith("." + h) for h in HOSTS):
        return None
    segments = [unquote(s) for s in parts.path.split("/") if s]
    if NOISE_SEGMENTS & {s.lower().split(".")[0] for s in segments}:  # `login.aspx` vaut `login`
        return None
    if segments and "." in segments[-1] and segments[-1].rsplit(".", 1)[1].lower() in NOISE_EXTENSIONS:
        return None
    request = ""
    if host == _WITH_ID and (ident := next((v for k, v in _parameters(parts.query) if k == "id"), "")):
        request = f"id={ident}"
    return urlunsplit((parts.scheme, host, parts.path or "/", request, ""))


def _parameters(request: str) -> list[tuple[str, str]]:
    out = []
    for piece in request.split("&"):
        k, _, v = piece.partition("=")
        if k:
            out.append((unquote(k), unquote(v)))
    return out


def domaine(url: str) -> str:
    return urlsplit(url).hostname or ""


def title(url: str) -> str:
    """Nom lisible : le dernier segment du chemin décodé (nom de fichier SharePoint), sinon hôte et chemin."""
    parts = urlsplit(url)
    segments = [unquote(s) for s in parts.path.split("/") if s]
    for s in reversed(segments):
        if s.lower() not in GENERIQUES:
            return s
    return "/".join([parts.hostname or "", *segments])


def extract(text: str | None) -> list[str]:
    """Liens retenus cités dans un texte (Markdown compris), sans doublon, dans l'ordre d'apparition."""
    sortie: list[str] = []
    for m in _URL.finditer(text or ""):
        u = normaliser(m.group(0).rstrip(".,;:!?"))
        if u and u not in sortie:
            sortie.append(u)
    return sortie


def stocke(path: str) -> str:
    """Forme stockée d'un chemin ou d'un lien : un lien est gardé tel quel, un chemin est normalisé."""
    return path if est_lien(path) else os.path.normpath(path)
