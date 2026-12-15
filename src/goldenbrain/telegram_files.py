"""Fichiers reçus de Telegram : nom rendu sûr et écriture atomique des octets.

Rôle : ce que le connecteur doit faire avant de ranger une pièce dans le dossier de réception.
Frontières : aucun appel réseau, aucune connaissance du vault ; le chemin est choisi par l'appelant.
Invariants portés : INV-VAULT-2 (écriture atomique), INV-TELEGRAM-1 (un nom venu de l'extérieur
ne sort jamais de son dossier).
"""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path


def write_bytes(path: Path, data: bytes) -> None:
    # INV-VAULT-2 : temporaire dans le même dossier puis os.replace.
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".orch-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def safe_name(name: str) -> str:
    """Nom de fichier venu de Telegram, rendu sûr (aucun séparateur, aucun `..`)."""
    return re.sub(r"[^\w.\-]+", "-", name).strip(".-")[:80] or "piece"
