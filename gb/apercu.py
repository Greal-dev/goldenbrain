"""Aperçu des documents : texte brut borné, bureautique convertie en PDF (mise en cache hors du cerveau)."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .cerveau import Erreur

BUREAUTIQUE = {".docx", ".doc", ".odt", ".rtf", ".pptx", ".ppt", ".odp", ".xlsx", ".xls", ".ods"}
TAILLE_TEXTE = 500_000
_verrou = threading.Lock()     # une conversion à la fois : LibreOffice est gourmand


def texte(p: Path) -> dict:
    """Début du fichier, lu comme du texte. Refuse un fichier manifestement binaire."""
    with open(p, "rb") as f:
        brut = f.read(TAILLE_TEXTE + 1)
    if b"\x00" in brut[:4000]:
        raise Erreur("ce fichier n'est pas du texte")
    return {"texte": brut[:TAILLE_TEXTE].decode("utf-8", errors="replace"), "tronque": len(brut) > TAILLE_TEXTE,
            "mtime": jeton(brut)}


def jeton(donnees: bytes) -> str:
    return hashlib.sha1(donnees).hexdigest()[:16]


def pdf(p: Path, dossier_etat: Path, delai_s: int = 120) -> Path:
    """PDF d'aperçu d'un document bureautique, converti par LibreOffice et gardé en cache."""
    if p.suffix.lower() not in BUREAUTIQUE:
        raise Erreur("aperçu non disponible pour ce type de fichier")
    convertisseur = shutil.which("soffice") or shutil.which("libreoffice")
    if not convertisseur:
        raise Erreur("LibreOffice est absent : aperçu bureautique indisponible")
    st = p.stat()
    cle = hashlib.sha1(f"{p}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:20]
    cache = dossier_etat / "apercus"
    cache.mkdir(parents=True, exist_ok=True)
    cible = cache / f"{cle}.pdf"
    if cible.exists():
        return cible
    with _verrou:
        if cible.exists():
            return cible
        travail = cache / f"travail-{cle}"
        travail.mkdir(exist_ok=True)
        source = travail / ("document" + p.suffix.lower())
        shutil.copyfile(p, source)                       # jamais de conversion dans le cerveau
        profil = dossier_etat / "soffice-profil"         # profil distinct de celui de l'utilisateur
        try:
            r = subprocess.run([convertisseur, f"-env:UserInstallation=file://{profil}", "--headless",
                                "--convert-to", "pdf", "--outdir", str(travail), str(source)],
                               capture_output=True, text=True, timeout=delai_s, stdin=subprocess.DEVNULL)
            produit = travail / "document.pdf"
            if r.returncode != 0 or not produit.exists():
                raise Erreur("la conversion en PDF a échoué")
            produit.replace(cible)
        except subprocess.TimeoutExpired:
            raise Erreur("la conversion en PDF a dépassé le délai")
        finally:
            shutil.rmtree(travail, ignore_errors=True)
    return cible


def purger(dossier_etat: Path, jours: int):
    cache = dossier_etat / "apercus"
    if cache.is_dir():
        seuil = time.time() - jours * 86400
        for f in cache.iterdir():
            if f.stat().st_mtime < seuil:
                f.unlink(missing_ok=True) if f.is_file() else shutil.rmtree(f, ignore_errors=True)
