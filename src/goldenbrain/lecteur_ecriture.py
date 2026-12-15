"""Édition d'un fichier `.md` ou `.txt` sous une racine du lecteur, hors du vault compris (tranche 2 de l'explorateur).

Rôle : lire le texte entier d'un fichier pour l'éditeur (fins de ligne et BOM rendus par `notes.vers_client`) ; écrire le
texte reçu si le fichier n'a pas changé depuis la lecture (`mtime_ns`), atomiquement, fins de ligne et BOM d'origine rendus
par `notes.depuis_client`.
Frontières : chemins jugés par `lecteur.resoudre` (racines, `..`, liens symboliques) ; aucun frontmatter lu ni réécrit ; une
note `.md` du vault s'édite par l'éditeur de notes (contrôle d'index de `notes`), elle est refusée ici ; ne crée rien.
Invariants portés : INV-LECTEUR-1 (écriture seulement sous une racine autorisée), INV-NOTE-2 (texte exact reçu, contrôle de
version, écriture atomique, 409 avec la version courante et rien écrit).
"""

from __future__ import annotations

import os
import threading
from pathlib import Path

from . import fiches, langues, lecteur, notes
from .vault import Conflit, Invalide

EXTENSIONS = ("md", "txt")
MAX_SIZE = lecteur.PAGE * 4  # 1 Mo : au-delà, l'éditeur ne tient pas le fichier entier ; une écriture partielle le tronquerait
_WRITE_LOCK = threading.Lock()  # contrôle de version puis remplacement : pas d'entrelacement entre deux écritures locales


class VersionConflict(Conflit):
    """Fichier modifié depuis la lecture : 409, la version courante jointe (INV-NOTE-2)."""

    def __init__(self, message: str, current: dict):
        super().__init__(message)
        self.current = current


def _program_header(p: Path) -> bool:
    """Un programme se reconnaît à son en-tête : script (#!) ou binaire ELF (INV-RESULTAT-1). Illisible → refusé."""
    try:
        with p.open("rb") as f:
            header = f.read(4)
    except OSError:
        return True
    return header.startswith(b"#!") or header == b"\x7fELF"


def _plain_text_without_suffix(engine, p: Path, remote: bool) -> bool:
    """Un fichier sans suffixe s'édite s'il est du texte pour le lecteur, hors programme (bit d'exécution, en-tête) ; INV-NOTE-2 s'applique."""
    i = lecteur.info(engine, str(p), remote)  # même classement que l'affichage : binaire ou hors registre → application
    if i["mode"] != "lecteur" or i["genre"] != "texte" or i["executable"]:  # bit d'exécution : programme (INV-RESULTAT-1)
        return False
    return not _program_header(p)


def _target(engine, path: str, remote: bool) -> Path:
    p = lecteur.resoudre(engine, path, remote)  # garde-fous de lecture : 400 / 403 / 404 avant tout le reste
    ext = p.suffix.lower().lstrip(".")
    if ext not in EXTENSIONS and not (not ext and _plain_text_without_suffix(engine, p, remote)):
        raise Invalide(langues.t("serveur.edition.extension", nom=p.name))
    if p.suffix.lower() == ".md" and p.is_relative_to(Path(engine.vault.racine).resolve()):
        raise Invalide(langues.t("serveur.edition.note_du_vault", nom=p.name))
    return p


def editable(engine, path: str, remote: bool) -> bool:
    """Ce que l'écran propose de modifier et suit en direct est jugé par la garde d'écriture elle-même (INV-NOTE-2) :
    une liste d'extensions recopiée dans l'interface avait divergé."""
    try:
        _target(engine, path, remote)
    except Invalide:
        return False
    return True


def _text(p: Path) -> str:
    """Texte UTF-8 strict : un fichier qui n'en est pas (octet nul, codage étranger) n'est ni montré ni réécrit."""
    octets = p.read_bytes()
    if b"\x00" in octets:
        raise Invalide(langues.t("serveur.edition.pas_texte", nom=p.name))
    try:
        return octets.decode("utf-8")
    except UnicodeDecodeError as e:
        raise Invalide(langues.t("serveur.edition.pas_texte", nom=p.name)) from e


def load(engine, path: str, remote: bool = False) -> dict:
    """Le fichier entier, prêt pour l'éditeur, avec sa version (`mtime_ns`) à renvoyer à l'écriture."""
    p = _target(engine, path, remote)
    st = p.stat()
    if st.st_size > MAX_SIZE:
        raise Invalide(langues.t("serveur.edition.trop_grand", nom=p.name))
    content, eol, bom = notes.vers_client(_text(p))
    return {"nom": p.name, "chemin": str(p), "ext": p.suffix.lower().lstrip("."), "contenu": content, "fin": eol,
            "bom": bom, "taille": st.st_size, "mtime_ns": str(st.st_mtime_ns)}


def write(engine, path: str, content: str, mtime_ns: str, remote: bool = False) -> dict:
    """Écrit `content` si le fichier porte encore `mtime_ns` ; sinon 409 avec la version courante, rien n'est écrit."""
    p = _target(engine, path, remote)
    if len(content) > MAX_SIZE:
        raise Invalide(langues.t("serveur.edition.trop_grand", nom=p.name))
    with _WRITE_LOCK:
        st = p.stat()
        if str(st.st_mtime_ns) != str(mtime_ns):
            raise VersionConflict(langues.t("serveur.edition.changee_ailleurs"), load(engine, path, remote))
        _, eol, bom = notes.vers_client(_text(p))  # fins de ligne et BOM du fichier tel qu'il est
        try:
            new_text = notes.depuis_client(content, eol, bom)
            new_text.encode("utf-8")  # un texte non encodable (surrogate) ne part pas sur le disque
        except UnicodeEncodeError as e:
            raise Invalide(langues.t("serveur.edition.pas_texte", nom=p.name)) from e
        try:
            fiches.ecrire_atomique(p, new_text)  # INV-VAULT-2 : temporaire puis os.replace
            if p.stat().st_mtime_ns <= st.st_mtime_ns:
                # INV-NOTE-2 : horloge grossière : deux écritures rapprochées garderaient la même date, le conflit passerait.
                os.utime(p, ns=(st.st_mtime_ns + 1,) * 2)
        except PermissionError as e:
            raise Conflit(langues.t("serveur.edition.verrouille", nom=p.name)) from e
    return load(engine, path, remote)
