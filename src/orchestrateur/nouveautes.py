"""Journal des nouveautés : entrées grand public tirées de l'historique git, `CHANGELOG.md`, « Quoi de neuf ».

Rôle : extraire d'un intervalle d'enregistrements les nouveautés lisibles par tous, les ranger en une section
de version dans `CHANGELOG.md`, et dire ce qu'apporte une mise à jour en attente (avis « Quoi de neuf »).
Frontières : `git` par liste d'arguments (`mise_a_jour._git`) ; n'écrit aucun fichier (le script
`scripts/nouveautes.py` écrit, la CI publie) ; seul `preparer_publication` ajoute des objets à la base
git (un blob et des arbres, aucune référence) ; ne contacte aucun service.
Invariants portés : INV-NOUV-1 (source des entrées : ligne `Nouveauté:` d'un message d'enregistrement, à
défaut le titre d'un enregistrement qui change le guide ; jamais une fusion ; aucune entrée ne porte un
motif de `.sensible`, INV-PUB-1 ; le message du commit public dit ce qui change : sujet `vVERSION : thème`,
corps des lignes `Nouveauté:`, à défaut des titres des enregistrements couverts).
"""

from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
from pathlib import Path

from . import langues
from .mise_a_jour import DELAI_GIT_S, _git
from .vault import ErreurOrch

FICHIER = "CHANGELOG.md"
GUIDE = "docs/GUIDE.md"
MARQUE = re.compile(r"^\s*nouveaut[ée]s?\s*:\s*(.+?)\s*$", re.I | re.M)
TITRE_VERSION = re.compile(r"^## Version (\S+)\s*$", re.M)
JARGON = re.compile(r"\s*\((?:[^()]*\b(?:INV|WCAG|US|lot)\b[^()]*)\)")  # renvois internes, pas pour le public
ENTETE = ("# Nouveautés de GoldenBrain\n\n"
          "Ce journal est tenu automatiquement : chaque version publiée y ajoute ce qu'elle change pour vous, "
          "la plus récente en tête.\n")
SEP_CHAMP, SEP_ENREG = "\x1f", "\x1e"
PLAFOND = 40  # au-delà, l'avis renvoie au journal complet
PLAFOND_TITRES = 15  # titres de repli dans le message public
LONGUEUR_THEME = 60


def motifs_sensibles(depot: Path) -> list[re.Pattern]:
    """INV-PUB-1 : motifs personnels de `.sensible` (non suivi), mêmes règles que la porte."""
    f = Path(depot) / ".sensible"
    if not f.is_file():
        return []
    lignes = (l.strip() for l in f.read_text(encoding="utf-8").splitlines())
    return [re.compile(l, re.I) for l in lignes if l and not l.startswith("#")]


def _propre(phrase: str) -> str:
    phrase = JARGON.sub("", phrase).strip().rstrip(".")
    return phrase[:1].upper() + phrase[1:]


def entrees(depot: Path, depuis: str | None, jusqua: str) -> list[str]:
    """INV-NOUV-1 : nouveautés de `depuis..jusqua` (tout l'historique si `depuis` est vide), dans l'ordre."""
    plage = f"{depuis}..{jusqua}" if depuis else jusqua
    brut = _git(depot, "log", "--no-merges", "--reverse", f"--format=%H{SEP_CHAMP}%s{SEP_CHAMP}%b{SEP_ENREG}", plage)
    guide = set(_git(depot, "log", "--no-merges", "--format=%H", plage, "--", GUIDE).split())
    sensibles = motifs_sensibles(depot)
    vues: list[str] = []
    for enreg in brut.split(SEP_ENREG):
        if not enreg.strip():
            continue
        sha, sujet, corps = (enreg.strip("\n").split(SEP_CHAMP) + ["", ""])[:3]
        marquees = MARQUE.findall(corps)
        candidates = marquees or ([sujet] if sha in guide else [])
        for c in map(_propre, candidates):
            if c and c not in vues and not any(m.search(c) for m in sensibles):
                vues.append(c)
    return vues


def titres(depot: Path, depuis: str | None, jusqua: str) -> list[str]:
    """Repli du message public : titres (hors fusions) des enregistrements couverts, nettoyés comme les entrées."""
    plage = f"{depuis}..{jusqua}" if depuis else jusqua
    sensibles = motifs_sensibles(depot)
    vus: list[str] = []
    for sujet in _git(depot, "log", "--no-merges", "--reverse", "--format=%s", plage).splitlines():
        t = _propre(sujet)
        if t and t not in vus and not any(m.search(t) for m in sensibles):
            vus.append(t)
    return vus[:PLAFOND_TITRES]


def versions(texte: str) -> list[str]:
    return TITRE_VERSION.findall(texte or "")


def prochaine_version(texte: str, jour: dt.date) -> str:
    """Version datée (AAAA.MM.JJ) ; une deuxième publication du même jour prend le suffixe .2, etc."""
    base, deja = jour.strftime("%Y.%m.%d"), set(versions(texte))
    if base not in deja:
        return base
    n = 2
    while f"{base}.{n}" in deja:
        n += 1
    return f"{base}.{n}"


def section(version: str, items: list[str]) -> str:
    corps = "\n".join(f"- {e}" for e in items) or "- Corrections et améliorations internes."
    return f"## Version {version}\n\n{corps}\n"


def ajouter(texte: str, sec: str) -> str:
    """Pose `sec` en tête des versions, sous l'en-tête (créé s'il manque)."""
    texte = texte or ENTETE
    m = TITRE_VERSION.search(texte)
    if not m:
        return texte.rstrip("\n") + "\n\n" + sec
    return texte[:m.start()] + sec + "\n" + texte[m.start():]


def sections(texte: str) -> list[dict]:
    """[{version, entrees}] dans l'ordre du fichier (la plus récente d'abord)."""
    titres = list(TITRE_VERSION.finditer(texte or ""))
    res = []
    for i, m in enumerate(titres):
        fin = titres[i + 1].start() if i + 1 < len(titres) else len(texte)
        items = [l[2:].strip() for l in texte[m.end():fin].splitlines() if l.startswith("- ")]
        res.append({"version": m.group(1), "entrees": items})
    return res


def _fichier_a(depot: Path, ref: str) -> str | None:
    try:
        return _git(depot, "show", f"{ref}:{FICHIER}")
    except ErreurOrch:
        return None


def quoi_de_neuf(depot: Path, ref: str) -> list[dict]:
    """Ce qu'apporte `ref` par rapport à HEAD : les versions de son journal absentes du journal local,
    sinon (dépôt sans journal) les entrées de l'historique HEAD..ref. Jamais d'exception : l'avis de mise
    à jour ne doit pas tomber pour une nouveauté illisible."""
    try:
        distant = _fichier_a(depot, ref)
        if distant is not None:
            locales = set(versions(_fichier_a(depot, "HEAD") or ""))
            res = [s for s in sections(distant) if s["version"] not in locales]
        else:
            items = entrees(depot, "HEAD", ref)
            res = [{"version": None, "entrees": items}] if items else []
    except ErreurOrch:
        return []
    reste = PLAFOND
    for s in res:
        s["entrees"], reste = s["entrees"][:max(reste, 0)], reste - len(s["entrees"])
    return [s for s in res if s["entrees"]]


def theme(items: list[str]) -> str:
    """Thème du sujet public : la nouveauté la plus récente (coupée au mot), « +N » si d'autres la suivent."""
    if not items:
        return "corrections et améliorations internes"
    t = items[-1]
    if len(t) > LONGUEUR_THEME:
        t = t[:LONGUEUR_THEME].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return t + (f" (+{len(items) - 1})" if len(items) > 1 else "")


def publication(depot: Path, depuis: str | None, jusqua: str, precedent: str, jour: dt.date) -> dict:
    """Ce que la CI publie pour une version : numéro, message du commit public, `CHANGELOG.md`, note de version.
    Le message et le journal partagent les mêmes entrées et le même numéro (INV-NOUV-1) ; tout est filtré par
    `.sensible` (INV-PUB-1), message entier compris. N'écrit rien."""
    items = entrees(depot, depuis, jusqua)
    version = prochaine_version(precedent, jour)
    sec = section(version, items)
    if items:
        corps = [f"Nouveauté: {e}" for e in items]
    else:
        corps = ["Changements :", *(f"- {t}" for t in titres(depot, depuis, jusqua))]
    sensibles = motifs_sensibles(depot)
    lignes = [f"v{version} : {theme(items)}", "", *corps, "", f"Journal complet : {FICHIER}"]
    message = "\n".join(l for l in lignes if not any(m.search(l) for m in sensibles)) + "\n"
    return {"version": version, "message": message, "changelog": ajouter(precedent, sec),
            "notes": sec.split("\n", 2)[2] + "\nJournal complet : CHANGELOG.md\n"}


def _git_octets(depot: Path, *args: str, entree: bytes = b"") -> bytes:
    """`git` en octets (objets bruts, listes `-z`) : `_git` ne parle qu'en texte."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    r = subprocess.run(["git", "-C", str(depot), *args], input=entree, capture_output=True,
                       timeout=DELAI_GIT_S, env=env)
    if r.returncode:
        raise ErreurOrch(langues.t("serveur.mise_a_jour.git_echec", commande=args[0]))
    return r.stdout


def _arbre_avec_journal(depot: Path, ref: str, journal: str | None) -> str:
    """Arbre de `ref` dont la racine porte `journal` comme `CHANGELOG.md` (retiré si None)."""
    nom = FICHIER.encode("utf-8")
    racine = [e for e in _git_octets(depot, "ls-tree", "-z", ref).split(b"\0")
              if e and e.split(b"\t", 1)[1] != nom]
    if journal is not None:
        blob = _git_octets(depot, "hash-object", "-w", "--stdin",
                           entree=journal.encode("utf-8")).decode().strip()
        racine.append(b"100644 blob " + blob.encode() + b"\t" + nom)
    liste = b"".join(e + b"\0" for e in racine)
    return _git_octets(depot, "mktree", "-z", entree=liste).decode().strip()


def preparer_publication(depot: Path, ref: str, public: str | None, jour: dt.date) -> dict | None:
    """Ce que la CI publie : version, message, journal, notes et arbre (`ref` + `CHANGELOG.md`).

    `public` est la tête du dépôt public (None au premier envoi). Le dernier enregistrement
    publié est celui de `ref` dont l'arbre égale l'arbre public sans journal (INV-NOUV-1) ;
    None si rien n'a changé depuis. Aucune référence n'est déplacée : la CI fait le commit.
    """
    precedent = (_fichier_a(depot, public) if public else None) or ""
    depuis = None
    if public:
        publie = _arbre_avec_journal(depot, public, None)
        if publie == _arbre_avec_journal(depot, ref, None):
            return None
        for ligne in _git(depot, "log", "--format=%H %T", ref).splitlines():
            sha, arbre = ligne.split()
            if arbre == publie:
                depuis = sha
                break
    p = publication(depot, depuis, ref, precedent, jour)
    return {**p, "arbre": _arbre_avec_journal(depot, ref, p["changelog"])}
