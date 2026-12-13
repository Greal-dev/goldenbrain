"""Consignes et skills des assistants IA du poste : inventaire, lecture, écriture gardée, tâche « Optimiser ».

Rôle : recenser les fichiers de consignes (globaux de chaque assistant détecté, règles de Claude, ceux du dossier
`depot:` de chaque projet) et les skills perso (`SKILL.md`, références, scripts) ; lire un fichier ; l'écrire après
une copie de secours horodatée ; rédiger titre et mission de la tâche d'optimisation.
Frontières : ne lit ni n'écrit que les fichiers de l'inventaire (relu à chaque liste, retenu 30 s pour l'ouverture) ; aucune route ici
(`api_consignes.py`) ; ne lance rien (le moteur crée et lance la tâche) ; les skills de plugins tiers
(`plugin:…`, hors des dossiers `skills/` perso) n'y entrent pas.
Invariants portés : INV-CONSIGNES-1, INV-CONSIGNES-2.
"""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path

from . import arbre, depot, fiches, langues, reflexes, synchro_config
from .vault import ErreurOrch, Invalide

MAX_OCTETS = 1_000_000  # au-delà : lecture seule, texte tronqué
MAX_FICHIERS = 300  # par skill : un dossier démesuré (données, dépendances) ne fige pas l'écran
SKILLS = {"claude": ".claude/skills", "codex": ".codex/skills"}
REGLES = {"claude": ".claude/rules"}
IGNORES = {".git", "node_modules", "__pycache__", ".venv", "venv"}
SECRET = re.compile(r"^\.env|token|secret|^credentials", re.I)


class Refus(ErreurOrch):
    code = 403


def secret(nom: str) -> bool:
    return bool(SECRET.search(nom))


def _dans(p: Path, racine: Path) -> bool:
    """INV-CONSIGNES-1 : chemin résolu (liens suivis) sous la racine résolue ; un lien sortant n'y est pas."""
    try:
        return p.resolve().is_relative_to(racine.resolve())
    except (OSError, RuntimeError):
        return False


# Racines déjà résolues pendant UN inventaire (vidé à son début) : une racine n'est résolue qu'une fois au lieu
# d'une fois par fichier. Hors inventaire (gestes), `_dans` résout toujours : INV-CONSIGNES-1 relu au geste.
_resolved_roots: dict[str, Path] = {}


def _fiche(p: Path, base: Path, racine: Path | None = None) -> dict:
    """`rel` depuis `base` ; `racine` (défaut : `base`) borne la cible résolue d'un lien."""
    racine = racine or base
    try:
        taille = p.stat().st_size
    except OSError:
        taille = 0
    try:
        key = str(racine)
        # local : un autre fil peut vider le cache entre la lecture et l'usage
        root = _resolved_roots.get(key) or _resolved_roots.setdefault(key, racine.resolve())
        sortant = not p.resolve().is_relative_to(root)
    except (OSError, RuntimeError):
        sortant = True  # même repli que `_dans` : un chemin qu'on ne sait pas résoudre n'est pas tenu pour sûr
    return {"chemin": str(p), "rel": p.relative_to(base).as_posix(), "taille": taille, "racine": str(racine),
            "secret": secret(p.name), "sortant": sortant}


def _arbre_skill(dossier: Path) -> list[Path]:
    """Fichiers du skill, sans suivre les sous-dossiers en lien symbolique (ils pourraient sortir de la racine)."""
    out = []
    for d, sous, noms in os.walk(dossier, followlinks=False):
        sous[:] = sorted(x for x in sous if x not in IGNORES)
        out += [Path(d) / n for n in sorted(noms)]
        if len(out) >= MAX_FICHIERS:
            return out[:MAX_FICHIERS]
    return out


def _famille(dossier: Path) -> str:
    """INV-CONSIGNES-2 : famille d'un skill exposé par la synchro, lue au chemin résolu `…/skills/<famille>/<nom>` ;
    vide pour un skill du poste seul (dossier réel, ou lien hors d'un tel rangement)."""
    if not (dossier.is_symlink() or dossier.is_junction()):
        return ""
    cible = dossier.resolve()
    if cible.parent.parent.name != "skills":
        return ""
    if (c := synchro_config.courante()) and c.actif() and not _dans(cible, c.dossier):
        return ""
    return cible.parent.name


def _catalogue(skills: Path, memo: dict) -> dict[str, tuple[str, str]]:
    """INV-CONSIGNES-2 : `skills/CATALOGUE.md` du clone, lignes de tableau `| `nom` | rôle | déclencheur | … |`."""
    if skills not in memo:
        lignes = reflexes.lire(skills / "CATALOGUE.md").splitlines() if (skills / "CATALOGUE.md").is_file() else []
        memo[skills] = {}
        for ligne in lignes:
            c = [x.strip() for x in ligne.strip().strip("|").split("|")]
            if ligne.startswith("|") and len(c) >= 3 and c[0].startswith("`") and c[0].endswith("`"):
                memo[skills][c[0].strip("`")] = (c[1], "" if c[2] in {"—", "-"} else c[2])
    return memo[skills]


def _skill(dossier: Path, memo: dict) -> dict:
    # INV-CONSIGNES-1 : un dossier de skill en lien symbolique est une installation voulue ; sa cible résolue
    # devient la racine de CE skill (`_dans` résout `dossier`) ; un lien intérieur qui en sort reste refusé.
    fichiers = [_fiche(f, dossier) for f in _arbre_skill(dossier)]
    fm = fiches.frontmatter(reflexes.lire(dossier / "SKILL.md"))
    famille, description = _famille(dossier), str(fm.get("description") or "")
    role, declencheur = (_catalogue(dossier.resolve().parent.parent, memo).get(dossier.name) if famille else None) or ("", "")
    return {"nom": str(fm.get("name") or dossier.name), "description": description, "famille": famille,
            "synchro": bool(famille), "role": role or description, "declencheur": declencheur,
            "dossier": str(dossier), "fichiers": fichiers}


def _projets(vault) -> list[dict]:
    """Projets dont le `depot:` (ou la table des projets externes) désigne un dossier qui porte des consignes."""
    noms = list(dict.fromkeys(p for _, _, p in reflexes.CIBLES.values()))
    s = arbre.structure(vault, vault.index())
    out = []
    for n in s.noeuds.values():
        if n.type != "conteneur":
            continue
        try:
            fm = vault._lire_meta(vault.racine / n.id / vault.cfg.contexte)[0]
        except OSError:
            fm = {}
        d, _ = depot._chercher(vault, [(n.id, fm)], "")  # INV-DEPOT-1 : même lecture que le dossier de travail
        if d and (fichiers := [Path(d) / x for x in noms if (Path(d) / x).is_file()]):
            out.append({"conteneur": n.id, "titre": n.titre, "racine": d,
                        "fichiers": [_fiche(f, Path(d)) for f in fichiers]})
    return sorted(out, key=lambda x: x["titre"].casefold())


INVENTORY_TTL_S = 30
_inventory_memo: dict = {}


def inventaire(vault) -> dict:
    """Toujours relu sur le disque : un skill ajouté ou retiré hors de l'application se voit à la lecture suivante.
    Retenu INVENTORY_TTL_S secondes pour `trouver` seulement (ouvrir un fichier ne relit pas tous les skills)."""
    inv = _fresh_inventory(vault)
    _inventory_memo[_memo_key(vault)] = (time.monotonic(), inv)
    return inv


def _memo_key(vault) -> tuple[str, str]:
    return str(vault.racine), str(reflexes.maison())


def _recent_inventory(vault) -> dict | None:
    hit = _inventory_memo.get(_memo_key(vault))
    return hit[1] if hit and time.monotonic() - hit[0] < INVENTORY_TTL_S else None


def _fresh_inventory(vault) -> dict:
    _resolved_roots.clear()
    m = reflexes.maison()
    assistants, skills, memo = [], [], {}
    for h, (conf, glob, _) in reflexes.CIBLES.items():
        racine = m / conf
        if not racine.is_dir():
            continue
        # INV-CONSIGNES-1 : le fichier global est sa propre racine (un lien vers des dotfiles est voulu) ;
        # les règles restent bornées au dossier de l'assistant.
        fichiers = [_fiche(m / glob, racine, m / glob)] if (m / glob).is_file() else []
        if h in REGLES and (m / REGLES[h]).is_dir():
            # INV-SYNCCFG-1 : un dossier de règles branché renvoie au clone ; sa cible devient sa racine.
            fichiers += [_fiche(f, racine, m / REGLES[h]) for f in sorted((m / REGLES[h]).rglob("*.md"))]
        assistants.append({"id": h, "libelle": reflexes.LIBELLES[h], "racine": str(racine), "fichiers": fichiers})
        if h in SKILLS and (base := m / SKILLS[h]).is_dir():
            skills += [{"harnais": h, "libelle": reflexes.LIBELLES[h], "racine": str(base), **_skill(d, memo)}
                       for d in sorted(base.iterdir()) if d.is_dir() and not d.name.startswith(".")]
    if (s := synchro_config.courante()) and s.actif() and (d := s.dossier / "consignes").is_dir():  # INV-SYNCCFG-1 : sources communes
        assistants.append({"id": "synchro", "libelle": langues.t("serveur.consignes.depot_config"), "racine": str(d),
                           "fichiers": [_fiche(f, d) for f in sorted(d.glob("*.md"))]})
    return {"assistants": assistants, "projets": _projets(vault), "skills": skills}


def _fichiers(inv: dict):
    """(fiche, racine) de chaque fichier recensé ; chaque fiche porte la racine qui borne sa cible."""
    for g in inv["assistants"] + inv["projets"] + inv["skills"]:
        yield from ((f, Path(f["racine"])) for f in g["fichiers"])


def trouver(vault, chemin: str, inv: dict | None = None) -> tuple[Path, dict, Path]:
    """INV-CONSIGNES-1 : seul un fichier de l'inventaire est accessible ; tout autre chemin → 403."""
    brut = str(chemin or "")
    if not brut or "\x00" in brut or ".." in Path(brut.replace("\\", "/")).parts:
        raise Invalide(langues.t("serveur.consignes.chemin_invalide"))
    # Inventaire récent d'abord ; un fichier qui n'y est pas, ou plus sur le disque, se juge sur un inventaire relu.
    # La cible du lien et le nom secret restent contrôlés au geste (`_garder`).
    recent = None if inv else _recent_inventory(vault)
    for f, racine in _fichiers(recent) if recent else ():
        if f["chemin"] == brut and Path(brut).is_file():
            return Path(brut), f, racine
    for f, racine in _fichiers(inv or inventaire(vault)):
        if f["chemin"] == brut:
            return Path(brut), f, racine
    raise Refus(langues.t("serveur.consignes.hors_inventaire"))


def _garder(p: Path, f: dict, racine: Path) -> None:
    if f["secret"]:
        raise Refus(langues.t("serveur.consignes.secret"))
    if f["sortant"] or not _dans(p, racine):  # relu au geste : un lien posé depuis l'inventaire n'y échappe pas
        raise Refus(langues.t("serveur.consignes.sortant"))


def lire(vault, chemin: str) -> dict:
    p, f, racine = trouver(vault, chemin)
    _garder(p, f, racine)
    with p.open("rb") as fh:
        brut = fh.read(MAX_OCTETS + 1)
    motif, texte = "", ""
    if b"\x00" in brut[:8192]:
        motif = "binaire"
    elif len(brut) > MAX_OCTETS:
        motif, texte = "volumineux", brut[:MAX_OCTETS].decode("utf-8", "replace")
    else:
        try:
            texte = brut.decode("utf-8")
        except UnicodeDecodeError:
            motif = "binaire"
    return {"chemin": f["chemin"], "rel": f["rel"], "texte": texte, "lecture_seule": bool(motif),
            "motif": langues.t(f"serveur.consignes.{motif}") if motif else ""}


def ecrire(vault, chemin: str, texte: str, donnees: Path) -> dict:
    """Copie de secours horodatée dans `<donnees>/etat/consignes-sauvegardes/`, puis écriture atomique."""
    lu = lire(vault, chemin)
    if lu["lecture_seule"]:
        raise Refus(lu["motif"])
    if len(texte.encode("utf-8")) > MAX_OCTETS:
        raise Invalide(langues.t("serveur.consignes.volumineux"))
    cible = Path(chemin).resolve()  # un lien interne reste un lien : on écrit sa cible
    avant = cible.read_bytes()
    if b"\r\n" in avant:  # la zone de texte rend des « \n » : le fichier garde ses fins de ligne Windows
        texte = texte.replace("\r\n", "\n").replace("\n", "\r\n")
    dossier = donnees / "etat" / "consignes-sauvegardes"
    dossier.mkdir(parents=True, exist_ok=True)
    copie = dossier / f"{datetime.now():%Y%m%d-%H%M%S-%f}-{cible.parent.name}-{cible.name}"
    copie.write_bytes(avant)
    fiches.ecrire_atomique(cible, texte)
    return {**lire(vault, chemin), "sauvegarde": str(copie)}


def optimisation(vault, chemin: str) -> dict:
    """Titre, description et mission de la tâche « Optimiser » d'un skill (son dossier) ou d'un fichier recensé."""
    inv = inventaire(vault)
    skill = next((s for s in inv["skills"] if s["dossier"] == chemin), None)
    if skill:
        genre, nom = "skill", skill["nom"]
    else:
        p, f, racine = trouver(vault, chemin, inv)
        _garder(p, f, racine)
        genre, nom = "fichier", f["rel"]
    return {"titre": langues.t(f"serveur.consignes.titre_{genre}", nom=nom),
            "description": langues.t("serveur.consignes.description", chemin=chemin),
            "mission": langues.t(f"serveur.consignes.mission_{genre}", nom=nom, chemin=chemin)}
