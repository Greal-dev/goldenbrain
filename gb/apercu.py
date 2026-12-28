"""Aperçu des documents : texte brut borné, bureautique convertie en PDF (mise en cache hors du cerveau)."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import threading
import time
from pathlib import Path

from . import plateforme
from .cerveau import Erreur

BUREAUTIQUE = {".docx", ".doc", ".odt", ".rtf", ".pptx", ".ppt", ".odp", ".xlsx", ".xls", ".ods"}
TAILLE_TEXTE = 500_000
COTE_PAGE = 1600
_pages = threading.BoundedSemaphore(2)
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


def pdf(p: Path, dossier_etat: Path, delai_s: int = 120, isole: bool = False) -> Path:
    """PDF d'aperçu d'un document bureautique, converti par LibreOffice et gardé en cache."""
    if p.suffix.lower() not in BUREAUTIQUE:
        raise Erreur("aperçu non disponible pour ce type de fichier")
    convertisseur = plateforme.trouver("soffice") or shutil.which("libreoffice")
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
        barriere = _sans_reseau()
        if isole and not barriere:
            raise Erreur("aperçu impossible à distance : la conversion ne peut pas être coupée du réseau")
        travail = cache / f"travail-{cle}"
        travail.mkdir(exist_ok=True)
        source = travail / ("document" + p.suffix.lower())
        shutil.copyfile(p, source)                       # jamais de conversion dans le cerveau
        profil = dossier_etat / "soffice-profil"         # profil distinct de celui de l'utilisateur
        try:
            r = plateforme.run([*barriere, convertisseur, f"-env:UserInstallation={profil.absolute().as_uri()}", "--headless",
                                "--convert-to", "pdf", "--outdir", str(travail), str(source)],
                               capture_output=True, text=True, timeout=delai_s, stdin=subprocess.DEVNULL)
            produit = travail / "document.pdf"
            if r.returncode != 0 or not produit.exists():
                raise Erreur("la conversion en PDF a échoué")
            plateforme.remplacer(produit, cible)
        except subprocess.TimeoutExpired:
            raise Erreur("la conversion en PDF a dépassé le délai")
        finally:
            shutil.rmtree(travail, ignore_errors=True)
    return cible


def _sans_reseau() -> tuple[str, ...]:
    """Un document peut citer une image distante : la conversion se fait sans réseau, si le système le permet.

    Essayé à chaque conversion : un échec passager ne vaut pas pour les suivantes.
    """
    essai = ("unshare", "--map-current-user", "--net")
    try:
        return essai if plateforme.run([*essai, "true"], capture_output=True, timeout=5).returncode == 0 else ()
    except (OSError, subprocess.TimeoutExpired):
        return ()


def pages(p: Path, dossier_etat: Path, isole: bool = False) -> tuple[Path, int]:
    """(PDF, nombre de pages) : un navigateur de téléphone n'affiche pas un PDF, il en montre les pages."""
    if p.suffix.lower() != ".pdf":
        p = pdf(p, dossier_etat, isole=isole)
    r = _poppler("pdfinfo", str(p))
    n = next((l.split(":", 1)[1].strip() for l in r.decode("utf-8", "replace").splitlines()
              if l.startswith("Pages:")), "")
    if not n.isdigit():
        raise Erreur("PDF illisible")
    return p, int(n)


def page(p: Path, n: int, dossier_etat: Path, isole: bool = False) -> bytes:
    """Image de la page `n` (à partir de 1) ; son grand côté est borné, donc sa mémoire aussi."""
    p, total = pages(p, dossier_etat, isole)
    if not 1 <= n <= total:
        raise Erreur("page inexistante")
    return _poppler("pdftoppm", "-png", "-f", str(n), "-l", str(n), "-scale-to", str(COTE_PAGE), str(p))


def _poppler(*commande: str) -> bytes:
    if shutil.which("prlimit"):         # un PDF piégé n'épuise ni la mémoire ni le processeur du poste
        commande = ("prlimit", "--as=1500000000", "--cpu=20", *commande)
    try:
        with _pages:
            r = plateforme.run(commande, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
    except OSError:
        raise Erreur("poppler-utils est absent : aperçu des PDF indisponible sur téléphone")
    except subprocess.TimeoutExpired:
        raise Erreur("aperçu trop long à préparer")
    if r.returncode or not r.stdout:
        raise Erreur("PDF illisible ou protégé par un mot de passe")
    return r.stdout


def purger(dossier_etat: Path, jours: int):
    cache = dossier_etat / "apercus"
    if cache.is_dir():
        seuil = time.time() - jours * 86400
        for f in cache.iterdir():
            if f.stat().st_mtime < seuil:
                f.unlink(missing_ok=True) if f.is_file() else shutil.rmtree(f, ignore_errors=True)
