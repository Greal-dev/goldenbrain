"""Liens cités dans un texte : retrouve la tâche, la note, le document ou le dossier désigné.

Un texte d'agent n'est qu'une donnée : seul un chemin qui existe devient un lien, et rien ne s'ouvre
sans un geste de l'utilisateur. Hors du cerveau et de ses miroirs, un lien reste dans le dossier
personnel ; un exécutable n'est jamais lancé, c'est son dossier qui s'ouvre.
"""
from __future__ import annotations

import os
import queue
import re
import threading
import time
from pathlib import Path
from urllib.parse import unquote

from . import plateforme
from .cerveau import Cerveau, Erreur, Introuvable

LONGUEUR_MAX = 600
NOMBRE_MAX = 200
DELAI_MIROIR_S = 1.5        # attente accordée à un miroir interrogé directement (montage distant : 7 s mesurées)
MEMOIRE_SONDE_S = 60


class _Attente(Exception):
    """Le miroir n'a pas encore répondu."""


class _Sonde:
    """Interroge les miroirs dans un fil à part : un montage figé ne bloque ni une requête ni les autres liens."""

    def __init__(self):
        self._demandes: queue.Queue = queue.Queue()
        self._reponses: dict[Path, tuple] = {}       # chemin -> (événement, [genre], instant)
        self._verrou = threading.Lock()
        self._fil: threading.Thread | None = None

    def genre(self, p: Path, racine: Path, echeance: float) -> str | None:
        """« fichier », « dossier » ou None ; lève _Attente si la réponse n'est pas venue à temps."""
        with self._verrou:
            maintenant = time.monotonic()
            for cle in [k for k, (fini, _, t) in self._reponses.items()
                        if fini.is_set() and maintenant - t > MEMOIRE_SONDE_S]:
                del self._reponses[cle]
            if p not in self._reponses:
                self._reponses[p] = (threading.Event(), [None], maintenant)
                self._demandes.put((p, racine, *self._reponses[p][:2]))
            fini, reponse, _ = self._reponses[p]
            if not self._fil:
                self._fil = threading.Thread(target=self._travail, daemon=True, name="sonde-miroirs")
                self._fil.start()
        if not fini.wait(max(0.0, echeance - time.monotonic())):
            raise _Attente
        return reponse[0]

    def _travail(self):
        while True:
            p, racine, fini, reponse = self._demandes.get()
            try:
                vrai = p.resolve()
                if _dans(vrai, racine) is not None:
                    reponse[0] = "fichier" if vrai.is_file() else "dossier" if vrai.is_dir() else None
            except (OSError, RuntimeError):
                pass
            fini.set()


_sonde = _Sonde()


def _variantes(ref: str) -> list[str]:
    """Écritures possibles d'une même référence, de la plus littérale à la plus interprétée."""
    if ref.lower().startswith("file:"):
        ref = re.sub(r"(?i)^file:(//(localhost)?(?=/))?", "", ref)
        if plateforme.WINDOWS:
            ref = re.sub(r"^/+(?=[A-Za-z]:)", "", ref)      # file:///C:/…
    v = [ref]
    for f in (lambda s: s.split("|")[0], unquote, lambda s: s.split("#")[0],
              lambda s: re.sub(r"(:\d+){1,2}$", "", s)):      # alias, %20, ancre, fichier:ligne
        v += [f(x) for x in list(v)]
    return [x for x in dict.fromkeys(s.strip() for s in v) if x and "\x00" not in x]


def _dans(p: Path, racine: Path) -> str | None:
    if p == racine:
        return ""
    return plateforme.relatif(p, racine) if racine in p.parents else None


def _du_cerveau(c: Cerveau, rel: str) -> dict | None:
    p = c.resoudre(rel)
    rel = c.rel(p)
    if p.is_dir():
        connu = rel == "" or rel in c.scanner()["niveaux"]
        return {"type": "niveau", "chemin": rel} if connu else {"type": "dossier"}
    if not p.is_file():
        return None
    if rel in c.scanner()["taches"]:
        return {"type": "tache", "chemin": rel}
    return {"type": "note", "chemin": rel} if rel.endswith(".md") else \
        {"type": "document", "chemin": rel, "source": "cerveau"}


def _du_miroir(c: Cerveau, i: int, rel: str, echeance: float | None) -> dict | None:
    """Cherche dans l'index ; le miroir lui-même n'est interrogé que pour un chemin complet (`echeance`)."""
    dossier, _, nom = rel.rpartition("/")
    if any(f[0] == nom for f in c.index.fichiers(i, dossier)):
        return {"type": "document", "chemin": rel, "source": f"miroir:{i}"}
    if rel and c.index.connu(i, rel):
        return {"type": "dossier"}
    if echeance is None:
        return None
    genre = _sonde.genre(c.miroirs[i] / rel, c.miroirs[i], echeance)
    if genre == "fichier":
        return {"type": "document", "chemin": rel, "source": f"miroir:{i}"}
    return {"type": "dossier"} if genre else None


def _absolu(c: Cerveau, texte: str, echeance: float) -> dict | None:
    p = Path(texte).expanduser()
    if not p.is_absolute():
        return None
    p = Path(os.path.normpath(p))
    for i, racine in enumerate(c.miroirs):          # avant toute lecture du disque : le miroir peut être figé
        rel = _dans(p, racine)
        if rel is None:
            rel = _dans(p, Path(c.index.miroirs[i]["racine"]).expanduser())
        if rel is not None:
            r = _du_miroir(c, i, rel, echeance)
            return r and {**r, "absolu": str(p)}
    if plateforme.partage_reseau(p) and _dans(p, c.racine) is None:
        return None
    p = p.resolve()
    rel = _dans(p, c.racine)
    if rel is not None:
        r = _du_cerveau(c, rel)
        return r and {**r, "absolu": str(p)}
    if _dans(p, Path.home().resolve()) and p.exists():
        return {"type": "dossier" if p.is_dir() else "poste", "absolu": str(p)}
    return None


def _relatif(c: Cerveau, texte: str, base: str) -> dict | None:
    """Depuis le dossier de la conversation, puis chaque dossier au-dessus, jusqu'à la racine."""
    texte = re.sub(r"^(\./)+", "", plateforme.barres(texte))
    if texte.startswith("/") or texte in ("", ".", ".."):
        return None
    dossier = base
    while True:
        rel = plateforme.normaliser(f"{dossier}/{texte}" if dossier else texte)
        if rel != ".." and not rel.startswith("../"):
            try:
                r = _du_cerveau(c, rel)
                if r:
                    return {**r, "absolu": str(c.racine / rel)}
            except Erreur:          # lien symbolique qui sort du cerveau
                pass
            for i, racine in enumerate(c.miroirs):
                r = _du_miroir(c, i, rel, None)
                if r:
                    return {**r, "absolu": str(racine / rel)}
        if not dossier:
            break
        dossier = dossier.rpartition("/")[0]
    return None


def _par_nom(c: Cerveau, texte: str) -> dict | None:
    """Nom de tâche ou de note, s'il est unique dans le cerveau."""
    if "/" in plateforme.barres(texte):
        return None
    nom = texte.removesuffix(".md")
    scan = c.scanner()
    notes = [chemin for n in scan["niveaux"].values() for chemin, _ in n["notes"]]
    trouves = [("tache", i) for i in scan["taches"] if Path(i).stem == nom] \
        + [("note", i) for i in dict.fromkeys(notes) if Path(i).stem == nom]
    if len(trouves) != 1:
        return None
    return {"type": trouves[0][0], "chemin": trouves[0][1], "absolu": str(c.racine / trouves[0][1])}


def _base(c: Cerveau, base: str) -> str:
    """Dossier de départ : celui du niveau, ou celui qui contient la tâche ou la note."""
    try:
        p = c.resoudre(base or "")
    except Erreur:
        return ""
    return c.rel(p if p.is_dir() else p.parent)


def resoudre(c: Cerveau, refs: list, base: str = "", attente: list | None = None,
             delai: float = DELAI_MIROIR_S) -> dict[str, dict]:
    """{référence: {type, chemin?, source?, absolu}} pour les seules références qui existent.

    `attente` reçoit celles dont le miroir n'a pas répondu dans le délai : à redemander plus tard.
    """
    dossier, echeance, r = _base(c, base), time.monotonic() + delai, {}
    for ref in [x for x in refs if isinstance(x, str) and 0 < len(x) <= LONGUEUR_MAX][:NOMBRE_MAX]:
        for v in _variantes(ref):
            try:
                trouve = _absolu(c, v, echeance) or _relatif(c, v, dossier) or _par_nom(c, v)
            except _Attente:
                if attente is not None and ref not in attente:
                    attente.append(ref)
                continue
            except (Erreur, OSError, ValueError, RuntimeError):
                trouve = None
            if trouve:
                r[ref] = trouve
                if attente and ref in attente:
                    attente.remove(ref)
                break
    return r


def ouvrir(c: Cerveau, ref: str, base: str = "") -> dict:
    """Ouvre sur le poste ce qu'un lien désigne ; pour un exécutable, son dossier."""
    attente: list[str] = []
    lien = resoudre(c, [ref], base, attente, delai=10).get(ref)
    if attente:
        raise Erreur("le dossier distant ne répond pas : réessayez dans un instant")
    if not lien:
        raise Introuvable(f"introuvable : {ref}")
    p = Path(lien["absolu"])
    # un miroir monté peut donner le droit d'exécution à tout fichier : seule l'extension y compte
    # sous macOS, une application est un dossier : l'ouvrir la lance
    if (p.is_file() or p.suffix.lower() in plateforme.executables()) and c.executable(p, droits=not str(lien.get("source", "")).startswith("miroir:")):
        c.lancer_ouverture(p.parent)
        return {"ok": True, "message": "Fichier exécutable : son dossier est ouvert"}
    c.lancer_ouverture(p)
    return {"ok": True, "message": "Dossier ouvert" if p.is_dir() else "Ouvert dans l’application par défaut"}
