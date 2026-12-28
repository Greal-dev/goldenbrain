"""Dossiers du poste auxquels renvoient les tâches : lecture seule, secrets masqués.

Un chemin du dossier personnel écrit dans une tâche rend visible ce qu'il désigne : un dossier, avec ses
sous-dossiers ; pour un fichier, le dossier qui le contient, sans ses sous-dossiers. Le dossier personnel lui-même n'est jamais une racine. Les chemins échangés
sont relatifs au dossier personnel.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from . import plateforme
from .cerveau import Cerveau, Interdit, Introuvable

SOURCE = "poste"
MASQUES = ("*.kdbx", "*.kdb", "*.key", "*.pem", "*.p12", "*.pfx", "*.jks", "*.keystore", "*.ovpn", "*.gpg", "*.asc",
           "*.ppk", "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*", "*.env", "*.env.*", "cookies*", "*.tfstate*",
           "*.sqlite-wal", "*service-account*", "*.kdbx.*")
_MOTS = r"mots?[^a-z]*de[^a-z]*passe|passwords?|passwd|passphrases?"
_SENSIBLE = re.compile(rf"{_MOTS}|secret(?!a(?:ire|riat))|credential|token|jeton|(?:^|[^a-z])mdp(?:[^a-z]|$)")
_SENSIBLE_NOTE = re.compile(rf"(?:^|[^a-z])(?:{_MOTS})(?:[^a-z]|$)|^(?:secrets?|credentials?|tokens?|jetons?)\.md$")
# « Tokens-API » en contient, « Optimisation-Tokens » en parle
_DOSSIER = re.compile(rf"(?:^|[^a-z])(?:{_MOTS}|secrets?|credentials?|mdp)(?:[^a-z]|$)"
                      r"|^(?:(?:mes|my|api)[^a-z]*)?(?:tokens?|jetons?)(?:[^a-z]|$)")
# formats reconnaissables sans ambiguïté : clé privée, jetons à préfixe
SECRET = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY|AGE-SECRET-KEY-1[A-Z0-9]{20,}|\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}"
                    rb"|github_pat_[A-Za-z0-9_]{30,}|glpat-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{35}"
                    rb"|GOCSPX-[A-Za-z0-9_-]{20,}|ya29\.[A-Za-z0-9_-]{30,}|hf_[A-Za-z0-9]{30,}|npm_[A-Za-z0-9]{30,}"
                    rb"|xox[abprs]-[A-Za-z0-9-]{10,}|sk_live_[A-Za-z0-9]{20,}|tskey-[A-Za-z0-9-]{16,}"
                    rb"|\d{8,10}:AA[A-Za-z0-9_-]{32,})")
# le même relevé dans un texte à caviarder ; une clé privée y disparaît en entier
_SECRET_TEXTE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)|"
                           + SECRET.pattern.decode(), re.ASCII)
TECHNIQUES = {"node_modules", "__pycache__", "site-packages", "venv", "vendor"}      # inutiles à une recherche
LISTE_MAX = 2000
CONTENU_MAX = 5_000_000
DUREE_RACINES_S = 30
DELAI_RECHERCHE_S = 6

_CHEMIN = re.compile(r"(?:file://)?((?:~|/(?:home|Users)/[^/\s`\"'<>|()\[\]]+)/[^`\"'<>|\n)\]»*]+?)(?=[`\"'<>|\n)\]»*]|\s(?:~|/home|/Users)/|$)")
_CHEMIN_WINDOWS = re.compile(r"(?:file:///?)?((?:~|[A-Za-z]:[\\/]Users[\\/][^\\/\s`\"'<>|()\[\]]+)[\\/][^`\"'<>|\n)\]»*]+?)"
                             r"(?=[`\"'<>|\n)\]»*]|\s(?:file:///?)?(?:~[\\/]|[A-Za-z]:[\\/])|$)", re.I)


def cites(texte: str) -> tuple[str, ...]:
    """Chemins du dossier personnel écrits dans un texte, bruts."""
    return tuple(dict.fromkeys(m.strip() for m in (_CHEMIN_WINDOWS if plateforme.WINDOWS else _CHEMIN).findall(texte)))


def cache(rel: str) -> bool:
    """Un segment du chemin commence par un point."""
    return any(s.startswith(".") and s != "." for s in plateforme.barres(str(rel)).split("/"))


def masque(rel: str, dossier: bool = False) -> bool:
    """Le chemin désigne, ou traverse, un élément caché ou un emplacement de secrets reconnu à son nom.

    Une note (.md) parle souvent de secrets sans en porter : seuls les noms les plus nets la masquent.
    """
    if cache(rel):
        return True
    segments = [unicodedata.normalize("NFKC", s).lower() for s in plateforme.barres(str(rel)).split("/") if s not in ("", ".")]
    if not segments:
        return False
    nom = segments[-1]
    if any(_DOSSIER.search(s) for s in segments[:None if dossier else -1]):
        return True
    if dossier:
        return False
    return bool((_SENSIBLE_NOTE if nom.endswith(".md") else _SENSIBLE).search(nom)) \
        or any(fnmatch.fnmatchcase(nom, m) for m in MASQUES)


def porte_un_secret(donnees: bytes) -> bool:
    return bool(SECRET.search(donnees) or (b"\0" in donnees and SECRET.search(donnees.replace(b"\0", b""))))


def caviarder(d):
    """La même réponse, clés et jetons reconnaissables retirés."""
    if isinstance(d, str):
        return _SECRET_TEXTE.sub("[clé masquée]", d)
    if isinstance(d, dict):
        return {caviarder(k): caviarder(v) for k, v in d.items()}
    if isinstance(d, (list, tuple)):
        return [caviarder(v) for v in d]
    return d


def refuser_secret(p: Path):
    """Le nom ne dit pas tout : un fichier qui porte une clé ou un jeton reconnaissable ne sort pas du poste."""
    with open(p, "rb") as f:
        if porte_un_secret(f.read(CONTENU_MAX)):
            raise Interdit("ce fichier contient une clé ou un jeton : il ne se lit que sur l'ordinateur")


def _dans(p: Path, racine: Path) -> bool:
    return p == racine or racine in p.parents


def _parcourir(racine: Path, profond: bool, sauf: Path, fin: float):
    """Fichiers non cachés sous `racine`, sans le cerveau ; rend None si le délai est dépassé."""
    if not profond:
        try:
            yield from (e.path for e in os.scandir(racine) if e.is_file(follow_symlinks=False))
        except OSError:
            pass
        return
    if shutil.which("rg"):          # parcours parallèle : 2 s pour 400 000 fichiers, contre plus de 20 s
        exclus = [f"!**/{t}/**" for t in sorted(TECHNIQUES)]
        if racine in sauf.parents:
            exclus.append(f"!/{sauf.relative_to(racine).as_posix()}/**")
        commande = ["rg", "--files", "--null", "--no-ignore", "--no-messages", "--no-config"]
        try:
            r = plateforme.run(commande + [a for m in exclus for a in ("-g", m)], cwd=racine, capture_output=True,
                               timeout=max(0.1, fin - time.monotonic()))
            sortie, coupe = r.stdout, False
        except subprocess.TimeoutExpired as e:
            sortie, coupe = e.stdout or b"", True
        yield from (f"{racine}/{n}" for n in os.fsdecode(sortie).split("\0")[:-1])
        if coupe:
            yield None
        return
    for dossier, sous, fichiers in os.walk(racine):
        if time.monotonic() > fin:
            yield None
            return
        sous[:] = [s for s in sous if s not in TECHNIQUES and not masque(s, True) and Path(dossier, s) != sauf]
        yield from (os.path.join(dossier, n) for n in fichiers)


class Poste:
    cites = staticmethod(cites)

    def __init__(self, cerveau: Cerveau):
        self.cerveau = cerveau
        self._racines: tuple[float, dict[Path, bool]] = (0.0, {})
        self._verrou = threading.Lock()

    @property
    def maison(self) -> Path:
        return Path.home().resolve()

    def _designe(self, brut: str) -> tuple[Path, bool] | None:
        """(dossier, avec ses sous-dossiers) d'un chemin cité, si ce qu'il nomme existe ; jamais un ancêtre."""
        brut = plateforme.barres(brut)
        for ref in dict.fromkeys((brut, unquote(brut))):
            ref = re.sub(r"#.*$", "", ref)
            for i in [len(ref)] + [i for i in range(len(ref) - 1, 1, -1) if ref[i] in " /"]:
                p = Path(os.path.normpath(os.path.expanduser(re.sub(r"[ .,;:]*$|(:\d+){1,2}$", "", ref[:i], count=1))))
                if any(_dans(p, m) or _dans(p, Path(self.cerveau.index.miroirs[n]["racine"]).expanduser())
                       for n, m in enumerate(self.cerveau.miroirs)):
                    return None                     # déjà visible, et un montage distant peut être figé
                try:
                    if not p.exists():
                        continue
                    if ref[i:i + 1] == "/" and ref[i + 1:].strip(" .,;:"):
                        break                       # le dossier existe, pas ce qui est cité dedans
                    p = p.resolve()
                    return (p, True) if p.is_dir() else (p.parent, False)
                except OSError:
                    return None
        return None

    def racines(self) -> dict[Path, bool]:
        """{dossier cité: avec ses sous-dossiers}, sans ceux qu'un autre contient déjà."""
        with self._verrou:
            quand, liste = self._racines
            if quand and time.monotonic() - quand < DUREE_RACINES_S:
                return liste
            maison, trouves = self.maison, {}
            for brut in self.cerveau.chemins_cites():
                p, profond = self._designe(brut) or (None, False)
                if p and maison in p.parents and not masque(plateforme.relatif(p, maison), dossier=True) \
                        and not _dans(p, self.cerveau.racine):
                    trouves[p] = trouves.get(p, False) or profond
            liste = {p: trouves[p] for p in sorted(trouves, key=lambda p: str(p).lower())
                     if not any(trouves.get(q) for q in p.parents)}
            self._racines = (time.monotonic(), liste)
            return liste

    def _visible(self, p: Path) -> bool:
        racines = self.racines()
        return p in racines or any(racines.get(q) for q in p.parents) or (p.parent in racines and not p.is_dir())

    def rel(self, p: Path) -> str:
        return plateforme.relatif(p, self.maison)

    def _resoudre(self, rel: str) -> Path:
        absent = Introuvable(f"introuvable : {rel}")
        if not isinstance(rel, str) or "\x00" in rel or plateforme.recu(rel) is None \
                or cache(plateforme.normaliser(rel)):
            raise absent
        try:
            p = (self.maison / plateforme.barres(rel).lstrip("/")).resolve()
        except (OSError, RuntimeError):
            raise absent
        if not self._visible(p) or any(masque(x, p.is_dir()) for x in (self.rel(p), plateforme.normaliser(rel))):
            raise absent
        return p

    def visible(self, absolu: str) -> Path:
        """Chemin absolu, s'il est dans un dossier cité et n'est pas masqué."""
        try:
            return self._resoudre(plateforme.relatif(absolu, self.maison))
        except ValueError:          # Windows : autre lecteur que celui du dossier personnel
            raise Introuvable(f"introuvable : {absolu}")

    def fichier(self, rel: str) -> Path:
        p = self._resoudre(rel)
        if not p.is_file():
            raise Introuvable(f"introuvable : {rel}")
        refuser_secret(p)
        return p

    def lister(self, rel: str = "") -> dict:
        rel = (rel or "").strip("/")
        if not rel:
            return {"chemin": "", "parent": None, "documents": [], "masques": 0, "tronque": False,
                    "dossiers": [{"nom": p.name, "chemin": self.rel(p)} for p in self.racines()]}
        d = self._resoudre(rel)
        if not d.is_dir():
            raise Introuvable(f"introuvable : {rel}")
        dossiers, documents, masques, tronque = [], [], 0, False
        racines = self.racines()
        profond = racines.get(d, True)
        try:
            entrees = sorted(os.scandir(d), key=lambda e: e.name.lower())
        except OSError:
            raise Introuvable(f"dossier illisible : {rel}")
        ici = self.rel(d)
        for e in entrees:
            if len(dossiers) + len(documents) >= LISTE_MAX:
                tronque = True
                break
            chemin = f"{ici}/{e.name}"
            try:
                est_dossier = e.is_dir()
                if not profond and est_dossier:
                    continue
                if e.is_symlink():
                    self._resoudre(chemin)          # un lien qui sort des dossiers cités est masqué
                if masque(e.name, est_dossier):
                    masques += 1
                elif est_dossier:
                    dossiers.append({"nom": e.name, "chemin": chemin})
                elif e.is_file():
                    st = e.stat()
                    documents.append({"nom": e.name, "chemin": chemin, "source": SOURCE, "taille": st.st_size,
                                      "modifie": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
            except (OSError, Introuvable):
                masques += 1
        parent = "" if d in racines else self.rel(d.parent)
        return {"chemin": ici, "parent": parent, "dossiers": dossiers, "documents": documents,
                "masques": masques, "tronque": tronque}

    def rechercher(self, q: str, limite: int = 60) -> dict:
        """Fichiers dont le nom porte tous les mots : dossiers cités, cerveau, miroirs (par leur index)."""
        cle = lambda s: unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()
        mots = cle(q or "").split()
        if len("".join(mots)) < 2:
            return {"documents": [], "partiel": False}
        trouves, partiel, fin = [], False, time.monotonic() + DELAI_RECHERCHE_S
        cer = self.cerveau

        def garder(nom: str, chemin: str, source: str):
            n = cle(nom) if not nom.isascii() else nom.lower()
            if all(m in n for m in mots) and not masque(chemin):
                trouves.append({"nom": nom, "chemin": chemin, "source": source,
                                "dossier": chemin.rpartition("/")[0]})
        for i in range(len(cer.miroirs)):
            for dossier, fichiers in list(cer.index.dossiers(i).items()):
                for f in fichiers:
                    garder(f[0], f"{dossier}/{f[0]}".strip("/"), f"miroir:{i}")
        for racine, profond, base, source in [(cer.racine, True, cer.racine, "cerveau")] + [
                (r, p, self.maison, SOURCE) for r, p in self.racines().items()]:
            for p in _parcourir(racine, profond, cer.racine, fin):
                if p is None:
                    partiel = True
                    break
                chemin = plateforme.relatif(p, base)
                garder(chemin.rpartition("/")[2], chemin, source)
        trouves.sort(key=lambda d: (len(d["nom"]), d["nom"].lower(), d["chemin"]))
        return {"documents": trouves[:limite], "partiel": partiel or len(trouves) > limite}
