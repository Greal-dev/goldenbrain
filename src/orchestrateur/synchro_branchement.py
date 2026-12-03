"""Brancher / débrancher un poste sur le clone du dépôt de configuration.

Rôle : remplacer chaque dossier du registre par un lien vers le clone (lien symbolique ; jonction `mklink /J`
sous Windows, sans droits d'administrateur), chaque fichier de consignes par une ligne d'import (harnais qui
sait importer) ou par un renvoi à l'agrégat commun + spécifique (lien, ou copie gérée sous Windows) ; avant
tout remplacement, intégrer l'existant dans le clone (rien n'est perdu : une différence devient un conflit)
et le déplacer dans une sauvegarde horodatée. Entretien à chaque passe ; débrancher rend des copies locales
indépendantes (contenu courant du clone).
Frontières : n'appelle pas git (`synchro_config` committe) ; écrit l'état reçu, jamais le fichier d'état.
Invariants portés : INV-SYNCCFG-1.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import shutil
import subprocess
from pathlib import Path

from . import synchro_registre as reg

SYSTEME = os.name  # remplacé dans les essais pour simuler Windows
MARQUE = "<!-- GoldenBrain : "
ENTETE_IMPORT = MARQUE + "consignes synchronisées entre vos postes. Modifiez les fichiers importés ci-dessous. -->"
ENTETE_AGREGE = MARQUE + "fichier régénéré (consignes communes + spécifiques). Modifiez {commun} ou {specifique}. -->"


def _maintenant() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _h(donnees: bytes) -> str:
    return hashlib.sha1(donnees).hexdigest()


def _lire(p: Path) -> bytes | None:
    try:
        return p.read_bytes()
    except OSError:
        return None


def _ecrire(p: Path, donnees: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.synchro")
    tmp.write_bytes(donnees)
    os.replace(tmp, p)


# --- liens -------------------------------------------------------------------------------------------
def lier_dossier(lien: Path, cible: Path) -> None:
    lien.parent.mkdir(parents=True, exist_ok=True)
    if SYSTEME == "nt":  # jonction : aucun droit d'administrateur requis, contrairement au lien symbolique
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(lien), str(cible)], capture_output=True)
        if r.returncode:
            raise OSError(r.stderr.decode("utf-8", "replace").strip() or "mklink /J")
    else:
        os.symlink(cible, lien, target_is_directory=True)


def retirer_lien(p: Path) -> None:
    try:
        os.unlink(p)
    except (IsADirectoryError, PermissionError):
        os.rmdir(p)  # jonction Windows


def pointe(lien: Path, cible: Path) -> bool:
    return reg.est_lien(lien) and os.path.realpath(lien) == os.path.realpath(cible)


def _conflit(e: dict, rel: str, genre: str, **extra) -> None:
    e["conflits"][rel] = {"genre": genre, "depuis": _maintenant(), **extra}


# --- textes de consignes -------------------------------------------------------------------------------
def texte_import(h: str, clone: Path) -> bytes:
    # INV-SYNCCFG-1 : Claude Code arrête un import au premier espace non échappé, sans le signaler.
    c = clone.as_posix().replace(" ", "\\ ")
    return f"{ENTETE_IMPORT}\n@{c}/{reg.COMMUNES}\n@{c}/{reg.specifique(h)}\n".encode("utf-8")


def contenu(h: str, clone: Path) -> bytes:
    """Commun + spécifique, sans en-tête : ce qu'un harnais doit lire, et ce que « débrancher » rend."""
    parties = [(_lire(clone / x) or b"").strip() for x in (reg.COMMUNES, reg.specifique(h))]
    return b"\n\n".join(x for x in parties if x) + b"\n"


def agregat(h: str, clone: Path) -> bytes:
    entete = ENTETE_AGREGE.format(commun=(clone / reg.COMMUNES).as_posix(),
                                  specifique=(clone / reg.specifique(h)).as_posix())
    return entete.encode("utf-8") + b"\n" + contenu(h, clone)


def _gere(donnees: bytes | None) -> bool:
    return bool(donnees) and donnees.startswith(MARQUE.encode("utf-8"))


# --- intégration de l'existant -----------------------------------------------------------------------
def _integrer_fichier(source: Path, rel: str, clone: Path, sauve: Path, e: dict) -> None:
    """Copie dans le clone ce qui y manque ; une version différente devient un conflit « intégration »."""
    cible, donnees = clone / rel, source.read_bytes()
    actuel = _lire(cible)
    if actuel is None or not actuel.strip():
        _ecrire(cible, donnees)
        shutil.copymode(source, cible)  # un hook garde son droit d'exécution
    elif actuel != donnees:
        _conflit(e, rel, "integration", sauvegarde=str(sauve))


def _deplacer(p: Path, sauvegarde: Path, maison: Path) -> Path:
    try:
        dest = sauvegarde / p.relative_to(maison)
    except ValueError:
        dest = sauvegarde / p.name
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(dest))
    return dest


def brancher_dossier(depot: str, p: Path, clone: Path, sauvegarde: Path, e: dict, maison: Path) -> None:
    c = clone / depot
    if pointe(p, c):
        return
    c.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(p):
        try:
            dest_base = sauvegarde / p.relative_to(maison)
        except ValueError:
            dest_base = sauvegarde / p.name
        fichiers, liens = reg.parcourir(p) if p.is_dir() else ({}, {})
        for rel, f in fichiers.items():
            _integrer_fichier(f, f"{depot}/{rel}", clone, dest_base / rel, e)
        for rel, lien in liens.items():  # INV-SYNCCFG-1 : skill installé par lien → même lien dans le clone
            if not os.path.lexists(c / rel):
                lier_dossier(c / rel, Path(os.path.realpath(lien)))
        _deplacer(p, sauvegarde, maison)
    lier_dossier(p, c)
    e["branchements"].append({"poste": str(p), "depot": depot, "genre": "lien"})


def brancher_consignes(h: str, f: Path, mode: str, clone: Path, sauvegarde: Path, e: dict, maison: Path) -> None:
    spec = clone / reg.specifique(h)
    actuel = _lire(f)
    if actuel is not None and not _gere(actuel) and not reg.est_lien(f):
        _integrer_fichier(f, reg.specifique(h), clone, sauvegarde / f.relative_to(maison), e)
    if not spec.exists():
        _ecrire(spec, b"")
    if os.path.lexists(f):
        if _gere(actuel) or reg.est_lien(f):
            retirer_lien(f) if reg.est_lien(f) else f.unlink()
        else:
            _deplacer(f, sauvegarde, maison)
    genre = _renvoyer(h, f, mode, clone, e)
    e["branchements"].append({"poste": str(f), "depot": reg.specifique(h), "genre": genre, "harnais": h})


def _renvoyer(h: str, f: Path, mode: str, clone: Path, e: dict) -> str:
    if mode == "import":
        _ecrire(f, texte_import(h, clone))
        return "import"
    g = clone / reg.GENERE / f"{h}.md"
    donnees = agregat(h, clone)
    _ecrire(g, donnees)
    e["genere"][h] = _h(donnees)
    f.parent.mkdir(parents=True, exist_ok=True)
    if SYSTEME != "nt":
        os.symlink(g, f)
        return "agrege_lien"
    _ecrire(f, donnees)  # Windows : un lien de fichier exige des droits ; copie gérée, réécrite à chaque passe
    return "agrege_copie"


def brancher(e: dict, maison: Path, clone: Path, sauvegardes: Path) -> None:
    sauvegarde = sauvegardes / dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    e.update(branche=True, sauvegarde=str(sauvegarde))
    e["branchements"] = []
    if not (clone / reg.COMMUNES).exists():
        _ecrire(clone / reg.COMMUNES, b"")
    for depot, p in reg.dossiers(maison, clone):
        brancher_dossier(depot, p, clone, sauvegarde, e, maison)
    for h, f, mode in reg.consignes(maison):
        brancher_consignes(h, f, mode, clone, sauvegarde, e, maison)


def entretenir(e: dict, maison: Path, clone: Path, sauvegardes: Path) -> None:
    """Chaque passe : dossiers apparus depuis (mémoire d'un nouveau projet, assistant installé) branchés à leur
    tour ; lignes ajoutées au fichier d'import reprises dans le spécifique ; agrégats régénérés, sauf s'ils ont
    été modifiés sur place (conflit « agrégat » : rien n'est écrasé)."""
    sauvegarde = Path(e.get("sauvegarde") or sauvegardes / "entretien")
    connus = {b["poste"] for b in e["branchements"]}
    for depot, p in reg.dossiers(maison, clone):
        if not pointe(p, clone / depot):
            e["branchements"] = [b for b in e["branchements"] if b["poste"] != str(p)]
            brancher_dossier(depot, p, clone, sauvegarde, e, maison)
    for h, f, mode in reg.consignes(maison):
        if str(f) not in connus:
            brancher_consignes(h, f, mode, clone, sauvegarde, e, maison)
        elif mode == "import":
            _entretenir_import(h, f, clone)
        else:
            _entretenir_agregat(h, f, clone, e)


def _entretenir_import(h: str, f: Path, clone: Path) -> None:
    attendu, actuel = texte_import(h, clone), _lire(f)
    if actuel == attendu:
        return
    gardees = set(attendu.decode("utf-8").splitlines())
    gardees |= {x.replace("\\ ", " ") for x in gardees}  # imports d'avant l'échappement : remplacés, pas repris
    ajout = [x for x in (actuel or b"").decode("utf-8", "replace").splitlines() if x.strip() and x not in gardees]
    if ajout:  # écrit dans le fichier global par un outil : rejoint le spécifique du harnais
        spec = clone / reg.specifique(h)
        avant = (_lire(spec) or b"").rstrip()
        _ecrire(spec, (avant + b"\n\n" if avant else b"") + "\n".join(ajout).encode("utf-8") + b"\n")
    _ecrire(f, attendu)


def _entretenir_agregat(h: str, f: Path, clone: Path, e: dict) -> None:
    rel = f"{reg.GENERE}/{h}.md"
    if rel in e["conflits"]:
        return
    g = clone / reg.GENERE / f"{h}.md"
    # Ce que le harnais lit : la cible du lien, ou le fichier qu'un outil a remplacé (écriture atomique).
    lu = f if os.path.lexists(f) and not pointe(f, g) else g
    actuel = _lire(lu)
    if actuel is not None and e["genere"].get(h) and _h(actuel) != e["genere"][h]:
        _conflit(e, rel, "agrege", harnais=h, poste=str(lu))
        return
    donnees = agregat(h, clone)
    if actuel != donnees:
        _ecrire(g, donnees)
    e["genere"][h] = _h(donnees)
    if SYSTEME != "nt" and not pointe(f, g):
        if os.path.lexists(f):
            retirer_lien(f) if reg.est_lien(f) else f.unlink()
        os.symlink(g, f)
    elif SYSTEME == "nt" and _lire(f) != donnees:
        _ecrire(f, donnees)


def garder_agregat(h: str, f: Path, source: Path, clone: Path, e: dict, poste: bool) -> None:
    """Conflit d'agrégat : « poste » — le texte modifié devient le spécifique (moins l'en-tête et le commun) ;
    « autre » — l'agrégat est régénéré."""
    g = clone / reg.GENERE / f"{h}.md"
    if poste:
        texte = (_lire(source) or b"").decode("utf-8", "replace")
        lignes = texte.splitlines()
        if lignes and lignes[0].startswith(MARQUE):
            lignes = lignes[1:]
        corps, commun = "\n".join(lignes).strip(), (_lire(clone / reg.COMMUNES) or b"").decode("utf-8").strip()
        if commun and corps.startswith(commun):
            corps = corps[len(commun):].strip()
        _ecrire(clone / reg.specifique(h), corps.encode("utf-8") + b"\n")
    e["genere"].pop(h, None)
    if os.path.lexists(f) and not pointe(f, g):
        f.unlink()
    _entretenir_agregat(h, f, clone, e)


def debrancher(e: dict, clone: Path) -> None:
    """Copies locales indépendantes, contenu courant du clone ; les sauvegardes restent."""
    for b in e.get("branchements", []):
        p = Path(b["poste"])
        if b["genre"] == "lien":
            if reg.est_lien(p):
                retirer_lien(p)
            if (clone / b["depot"]).is_dir() and not os.path.lexists(p):
                shutil.copytree(clone / b["depot"], p, symlinks=True)
        else:
            if reg.est_lien(p):
                retirer_lien(p)
            _ecrire(p, contenu(b["harnais"], clone))
    e.update(branche=False, branchements=[], genere={})
