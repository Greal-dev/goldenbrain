"""OpenCode géré par GoldenBrain : copie épinglée, téléchargée sur demande dans le dossier de données de l'utilisateur.

Rôle : dire où cette copie se trouve, la télécharger (adresse et empreinte SHA-256 de `installation/versions.txt`,
vérifiée avant d'ouvrir l'archive), n'en sortir que l'exécutable.
Frontières : bibliothèque standard seule ; ne touche ni au PATH ni à un OpenCode installé par l'utilisateur ;
ne choisit aucun modèle et ne télécharge jamais de lui-même (la demande vient de `api_opencode`).
Invariants portés : INV-OPENCODE-1, INV-PAQUET-2.
"""

from __future__ import annotations

import gzip
import hashlib
import os
import platform
import re
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

EPINGLAGE = Path(__file__).resolve().parents[2] / "installation" / "versions.txt"


class ErreurOpencode(RuntimeError):
    """`motif` : clé courte (« systeme », « empreinte », « archive »), traduite par l'appelant."""

    def __init__(self, motif: str):
        super().__init__(motif)
        self.motif = motif


def cle(plateforme: str = "", machine: str = "") -> str:
    """Clé d'épinglage de ce poste, "" si aucune copie n'est publiée pour lui."""
    plateforme, machine = plateforme or sys.platform, (machine or platform.machine()).lower()
    arm = machine in ("arm64", "aarch64")
    if not arm and machine not in ("x86_64", "amd64", "x64"):
        return ""
    if plateforme == "win32":
        return "opencode-windows-x86_64"  # Windows sur ARM exécute le x64 par émulation
    if plateforme == "darwin":
        return "opencode-macos-" + ("arm64" if arm else "x86_64")
    if plateforme.startswith("linux"):
        return "opencode-linux-" + ("aarch64" if arm else "x86_64")
    return ""


def composant(nom: str = "") -> tuple[str, str] | None:
    """(adresse, empreinte) de la copie épinglée pour ce poste."""
    nom = nom or cle()
    try:
        lignes = EPINGLAGE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for ligne in lignes:
        champs = ligne.split()
        if len(champs) == 3 and champs[0] == nom:
            return champs[1], champs[2]
    return None


def version() -> str:
    c = composant() or composant("opencode-linux-x86_64")
    m = re.search(r"/download/v([0-9.]+)/", c[0]) if c else None
    return m[1] if m else ""


def dossier_donnees() -> Path:
    """Le dossier de données de l'installation « un clic » (mêmes choix que ses lanceurs)."""
    if choisi := os.environ.get("GB_DONNEES"):
        return Path(choisi)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "GoldenBrain"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "GoldenBrain"
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "goldenbrain"


def chemin() -> Path:
    nom = "opencode.exe" if sys.platform == "win32" else "opencode"
    return dossier_donnees() / "outils" / f"opencode-{version()}" / nom


def installe() -> str:
    """Chemin de la copie gérée si elle est là, "" sinon."""
    c = chemin()
    return str(c) if c.is_file() else ""


def est_gere(executable: str) -> bool:
    return bool(executable) and Path(executable) == chemin()


def _extraire(archive: Path, url: str, dest: Path) -> None:
    """Seul le membre `opencode[.exe]` à la racine est écrit, sous un nom choisi ici (pas d'`extractall`)."""
    with archive.open("rb") as brut:
        if url.endswith(".zip"):
            with zipfile.ZipFile(brut) as z:
                if dest.name not in z.namelist():
                    raise ErreurOpencode("archive")
                with zipfile.Path(z, dest.name).open("rb") as source, dest.with_suffix(".extrait").open("wb") as sortie:
                    shutil.copyfileobj(source, sortie)
        else:
            with gzip.GzipFile(fileobj=brut) as gz, tarfile.TarFile(fileobj=gz) as t:
                membre = next((m for m in t if m.name.removeprefix("./") == dest.name and m.isfile()), None)
                if membre is None:
                    raise ErreurOpencode("archive")
                with t.extractfile(membre) as source, dest.with_suffix(".extrait").open("wb") as sortie:
                    shutil.copyfileobj(source, sortie)
    dest.with_suffix(".extrait").chmod(0o755)
    os.replace(dest.with_suffix(".extrait"), dest)


def telecharger(progres: Callable[[int, int], None] | None = None) -> Path:
    """INV-OPENCODE-1 : rend la copie gérée, téléchargée au besoin et seulement si l'empreinte concorde."""
    c = composant()
    if c is None:
        raise ErreurOpencode("systeme")
    url, attendue = c
    dest = chemin()
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    archive = dest.parent / "archive.partiel"
    try:
        empreinte, recu = hashlib.sha256(), 0
        with urllib.request.urlopen(url, timeout=120) as r, archive.open("wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while bloc := r.read(1 << 20):
                f.write(bloc)
                empreinte.update(bloc)
                recu += len(bloc)
                if progres:
                    progres(recu, total)
        if empreinte.hexdigest() != attendue:  # INV-PAQUET-2 : rien n'est ouvert ni gardé
            raise ErreurOpencode("empreinte")
        _extraire(archive, url, dest)
    finally:
        archive.unlink(missing_ok=True)
        dest.with_suffix(".extrait").unlink(missing_ok=True)
    return dest
