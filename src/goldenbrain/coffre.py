"""Secrets du poste : lus dans une variable d'environnement ou un fichier du dossier de données.

Rôle : `lire(variable, fichier)` rend le secret (vide s'il manque) ; `proteger(texte, fichier)` l'écrit :
chiffré par DPAPI (portée de l'utilisateur, ctypes) sous Windows, sinon fichier aux droits 0600.
Frontières : ne journalise ni n'affiche jamais un secret ; la variable d'environnement garde la priorité.
Invariants portés : INV-TELEGRAM-2 (un secret n'est jamais écrit en clair dans le dépôt ni journalisé).
"""

from __future__ import annotations

import ctypes
import os
import stat
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


class _Blob(ctypes.Structure):
    _fields_ = [("taille", ctypes.c_uint32), ("donnees", ctypes.POINTER(ctypes.c_char))]


def _dpapi(donnees: bytes, chiffrer: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32  # type: ignore[attr-defined]
    tampon = ctypes.create_string_buffer(donnees, len(donnees))
    entree, sortie = _Blob(len(donnees), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char))), _Blob()
    fonction = crypt32.CryptProtectData if chiffrer else crypt32.CryptUnprotectData
    # 0x1 = CRYPTPROTECT_UI_FORBIDDEN : jamais de boîte de dialogue dans un serveur.
    if not fonction(ctypes.byref(entree), None, None, None, None, 0x1, ctypes.byref(sortie)):
        raise OSError("DPAPI : opération refusée")
    try:
        return ctypes.string_at(sortie.donnees, sortie.taille)
    finally:
        kernel32.LocalFree(sortie.donnees)


def lire(variable: str, fichier: Path | None) -> tuple[str, str]:
    """(secret, source) ; source = "variable" | "fichier" | "" (absent ou illisible)."""
    if variable and (valeur := os.environ.get(variable, "").strip()):
        return valeur, "variable"
    if fichier and fichier.is_file():
        try:
            brut = fichier.read_bytes()
            return (_dpapi(brut, False) if WINDOWS else brut).decode("utf-8").strip(), "fichier"
        except (OSError, UnicodeDecodeError):
            return "", ""  # fichier d'un autre utilisateur ou corrompu : comme absent
    return "", ""


def dossier_prive(dossier: Path) -> bool:
    """Crée le dossier en 0700 et le remet en 0700 s'il est plus ouvert ; vrai si des droits ont été corrigés.

    Les secrets d'un dossier lisible par les autres utilisateurs ne le sont pas moins par leurs noms.
    """
    dossier.mkdir(parents=True, exist_ok=True, mode=0o700)
    if WINDOWS or not stat.S_IMODE(dossier.stat().st_mode) & 0o077:
        return False
    os.chmod(dossier, 0o700)
    return True


def fsync_dossier(dossier: Path) -> None:
    """Rend durable le renommage ou la suppression d'un fichier de ce dossier (fsync du dossier).

    Sans effet là où le système n'ouvre pas un dossier (Windows) : la donnée reste écrite et fsyncée.
    """
    try:
        fd = os.open(dossier, os.O_RDONLY, 0o600)  # mode de création : sans effet en lecture seule
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def proteger(texte: str, fichier: Path) -> None:
    """Écrit le secret (DPAPI sous Windows, sinon 0600) ; vide = efface le fichier (INV-TELEGRAM-2).

    Durable : le contenu est fsyncé avant le renommage, le dossier après (INV-CONN-2, arrêt brutal).
    """
    if not texte.strip():
        fichier.unlink(missing_ok=True)
        return
    fichier.parent.mkdir(parents=True, exist_ok=True)
    tmp = fichier.with_name(fichier.name + ".tmp")
    octets = texte.strip().encode("utf-8")
    if WINDOWS:
        with open(tmp, "wb") as f:
            f.write(_dpapi(octets, True))
            f.flush()
            os.fsync(f.fileno())
    else:
        # Droits 0600 dès la création : jamais lisible par un autre utilisateur, même un instant.
        tmp.unlink(missing_ok=True)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(octets)
            f.flush()
            os.fsync(f.fileno())
    os.replace(tmp, fichier)
    fsync_dossier(fichier.parent)
