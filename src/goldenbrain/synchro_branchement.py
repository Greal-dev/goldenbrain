"""Brancher / débrancher un poste sur le clone du dépôt de configuration.

Rôle : remplacer chaque dossier du registre par un lien vers le clone (lien symbolique ; jonction `mklink /J`
sous Windows, sans droits d'administrateur) — sauf `skills/`, vrai dossier du poste qui porte un lien par skill
du clone —, chaque fichier de consignes par une ligne d'import (harnais qui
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


def _libre(sauvegarde: Path, p: Path, maison: Path) -> Path:
    """Place de `p` dans la sauvegarde, jamais déjà prise : un déplacement n'écrase ni n'imbrique rien."""
    try:
        base = sauvegarde / p.relative_to(maison)
    except ValueError:
        base = sauvegarde / p.name
    dest, n = base, 1
    while os.path.lexists(dest):
        n += 1
        dest = base.with_name(f"{base.name}-{n}")
    return dest


def _deplacer(p: Path, sauvegarde: Path, maison: Path) -> Path:
    dest = _libre(sauvegarde, p, maison)
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(p), str(dest))
    return dest


def _integrer_dossier(p: Path, depot: str, clone: Path, sauve: Path, e: dict) -> None:
    fichiers, liens = reg.parcourir(p) if p.is_dir() else ({}, {})
    for rel, f in fichiers.items():
        _integrer_fichier(f, f"{depot}/{rel}", clone, sauve / rel, e)
    for rel, lien in liens.items():  # INV-SYNCCFG-1 : installé par lien → même lien dans le clone
        if not os.path.lexists(clone / depot / rel):
            lier_dossier(clone / depot / rel, Path(os.path.realpath(lien)))


def brancher_dossier(depot: str, p: Path, clone: Path, sauvegarde: Path, e: dict, maison: Path) -> None:
    c = clone / depot
    if pointe(p, c):
        return
    c.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(p):
        _integrer_dossier(p, depot, clone, _libre(sauvegarde, p, maison), e)
        _deplacer(p, sauvegarde, maison)
    lier_dossier(p, c)
    e["branchements"].append({"poste": str(p), "depot": depot, "genre": "lien"})


# --- skills : un lien par skill ------------------------------------------------------------------------
def _postes_skills(maison: Path, clone: Path) -> list[Path]:
    return [p for depot, p in reg.dossiers(maison, clone) if depot == reg.SKILLS]


def _integrer_skill(d: Path, voulus: dict, clone: Path, sauvegarde: Path, e: dict, maison: Path,
                    deplacer: bool) -> None:
    """Skill du poste → clone (absent : ajouté ; différent : conflit ; installé par lien : même lien), puis mis
    de côté dans la sauvegarde pour laisser sa place au lien."""
    rel = voulus.get(d.name) or reg.nouveau_skill(clone, d.name)
    c = clone / rel
    if reg.est_lien(c) and not c.exists():  # lien mort du clone : la version du poste le remplace
        retirer_lien(c)
    if reg.est_lien(d):
        if d.is_dir() and not os.path.lexists(c):
            lier_dossier(c, Path(os.path.realpath(d)))
    elif not reg.est_lien(c):  # jamais d'écriture à travers un lien : le contenu est tenu par un autre dépôt
        _integrer_dossier(d, rel, clone, _libre(sauvegarde, d, maison) if deplacer else d, e)
    if deplacer:
        _deplacer(d, sauvegarde, maison)


def _reprendre_locaux(source: Path, p: Path) -> None:
    """Ce que les assistants posent eux-mêmes et qui ne se relie pas : copié dans le nouveau dossier du poste."""
    for nom in (*reg.SKILLS_DU_POSTE, ".system"):
        if (source / nom).is_dir() and not os.path.lexists(p / nom):
            shutil.copytree(source / nom, p / nom, symlinks=True)


def _integrer_skills(p: Path, clone: Path, sauvegarde: Path, e: dict, maison: Path) -> None:
    """`p` devient un vrai dossier et ses skills qui ne sont pas des liens vers le clone y sont intégrés. Le reste
    (`synced/`, `.system`, fichiers, dossiers sans `SKILL.md`) ne bouge pas."""
    source, deplacer, ancien = p, True, None
    if reg.est_lien(p):
        if pointe(p, clone / reg.SKILLS):  # ancien branchement du dossier entier
            retirer_lien(p)
            ancien = clone / reg.SKILLS
        else:  # dossier lié ailleurs : le lien part en sauvegarde, sa cible reste intacte
            source, deplacer = Path(os.path.realpath(p)), False
            _deplacer(p, sauvegarde, maison)
    p.mkdir(parents=True, exist_ok=True)
    if source != p or ancien:
        _reprendre_locaux(ancien or source, p)
    if not source.is_dir():
        return
    racine, reel = clone / reg.SKILLS, Path(os.path.realpath(clone))
    for d in sorted(source.iterdir()):
        if not reg.nom_relie(d.name):
            continue
        if reg.est_lien(d) and (reg.vise_dans(d, racine) or Path(os.path.realpath(d)).is_relative_to(reel)):
            continue
        voulus = reg.skills_clone(clone)
        homonyme = d.name in voulus and (d.is_dir() or reg.est_lien(d))
        if homonyme or (d / "SKILL.md").is_file():
            _integrer_skill(d, voulus, clone, sauvegarde, e, maison, deplacer)


def lier_skills(maison: Path, clone: Path) -> None:
    """INV-SYNCCFG-1 : un lien par skill du clone ; un skill retiré du clone (ou changé de dossier) perd le sien.
    Ne retire que des liens : jamais un dossier du poste."""
    voulus, racine = reg.skills_clone(clone), clone / reg.SKILLS
    cibles = {nom: os.path.normcase(os.path.abspath(clone / rel)) for nom, rel in voulus.items()}
    for p in _postes_skills(maison, clone):
        if reg.est_lien(p) or not p.is_dir():
            continue
        for d in sorted(p.iterdir()):
            perime = reg.vise_dans(d, racine) and reg.cible_directe(d) != cibles.get(d.name)
            mort = d.name in voulus and reg.est_lien(d) and not d.exists()
            if perime or mort:
                retirer_lien(d)
        for nom, rel in voulus.items():
            if not os.path.lexists(p / nom):
                lier_dossier(p / nom, clone / rel)


def relier_skills(e: dict, maison: Path, clone: Path, sauvegarde: Path) -> None:
    postes = _postes_skills(maison, clone)
    for p in postes:  # tous intégrés avant le premier lien : un skill apporté par l'un se relie aussi chez l'autre
        _integrer_skills(p, clone, sauvegarde, e, maison)
    lier_skills(maison, clone)
    noms = {str(p) for p in postes}
    e["branchements"] = [b for b in e["branchements"] if b["poste"] not in noms]
    e["branchements"] += [{"poste": str(p), "depot": reg.SKILLS, "genre": "skills"} for p in postes]


def _rendre_skills(p: Path, clone: Path) -> None:
    for d in sorted(p.iterdir()) if p.is_dir() else []:
        if reg.vise_dans(d, clone / reg.SKILLS):
            retirer_lien(d)
    for nom, rel in reg.skills_clone(clone).items():
        c, d = clone / rel, p / nom
        if os.path.lexists(d):
            continue
        if reg.est_lien(c):  # skill installé par lien : il le reste
            d.parent.mkdir(parents=True, exist_ok=True)
            lier_dossier(d, Path(os.path.realpath(c)))
        else:
            shutil.copytree(c, d, symlinks=True)


def brancher_consignes(h: str, f: Path, mode: str, clone: Path, sauvegarde: Path, e: dict, maison: Path) -> None:
    spec = clone / reg.specifique(h)
    actuel = _lire(f)
    if not spec.exists():
        _ecrire(spec, b"")
    if mode == "import" and actuel is not None and not reg.est_lien(f):
        # INV-SYNCCFG-1 : le fichier global de l'utilisateur est gardé tel quel ; seules ses lignes d'import s'y ajoutent
        _entretenir_import(h, f, clone)
        e["branchements"].append({"poste": str(f), "depot": reg.specifique(h), "genre": "import", "harnais": h})
        return
    if actuel is not None and not _gere(actuel) and not reg.est_lien(f):
        _integrer_fichier(f, reg.specifique(h), clone, sauvegarde / f.relative_to(maison), e)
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
        if depot != reg.SKILLS:
            brancher_dossier(depot, p, clone, sauvegarde, e, maison)
    relier_skills(e, maison, clone, sauvegarde)
    for h, f, mode in reg.consignes(maison):
        brancher_consignes(h, f, mode, clone, sauvegarde, e, maison)


def entretenir(e: dict, maison: Path, clone: Path, sauvegardes: Path) -> None:
    """Chaque passe : dossiers apparus depuis (mémoire d'un nouveau projet, assistant installé) branchés à leur
    tour ; liens de skills remis d'aplomb ; lignes d'import du fichier global garanties, le reste laissé tel quel ;
    agrégats régénérés, sauf s'ils ont été modifiés sur place (conflit « agrégat » : rien n'est écrasé)."""
    sauvegarde = Path(e.get("sauvegarde") or sauvegardes / "entretien")
    connus = {b["poste"] for b in e["branchements"]}
    for depot, p in reg.dossiers(maison, clone):
        if depot != reg.SKILLS and not pointe(p, clone / depot):
            e["branchements"] = [b for b in e["branchements"] if b["poste"] != str(p)]
            brancher_dossier(depot, p, clone, sauvegarde, e, maison)
    relier_skills(e, maison, clone, sauvegarde)
    for h, f, mode in reg.consignes(maison):
        if str(f) not in connus:
            brancher_consignes(h, f, mode, clone, sauvegarde, e, maison)
        elif mode == "import":
            _entretenir_import(h, f, clone)
        else:
            _entretenir_agregat(h, f, clone, e)


def _unescaped(line: str) -> str:
    return line.replace("\\ ", " ")


def _old_import(line: str, clone: Path) -> bool:
    """Import posé par GoldenBrain vers l'ancien nom du commun (`consignes/communes.md`), avant la migration."""
    return _unescaped(line) == f"@{clone.as_posix()}/{reg.LEGACY_SHARED}"


def _entretenir_import(h: str, f: Path, clone: Path) -> None:
    """Le fichier global appartient à l'utilisateur : la passe n'y garantit que ses lignes d'import. Une ligne
    d'import présente (échappée ou non) : fichier intouché. Une ligne manquante : ajoutée à la fin, rien d'autre.
    Migration (INV-SYNCCFG-1) : l'import de l'ancien commun, devenu introuvable, cède sa place au nouveau au même
    rang ; c'est la seule ligne retirée. Le reste ne rejoint jamais le spécifique."""
    actuel = _lire(f)
    if actuel is None:
        _ecrire(f, texte_import(h, clone))
        return
    imports = [x for x in texte_import(h, clone).decode("utf-8").splitlines() if x.startswith("@")]
    text = actuel.decode("utf-8", "replace")
    lines = text.splitlines()
    present = {_unescaped(x) for x in lines}
    missing = [x for x in imports if _unescaped(x) not in present]
    perimes = [x for x in lines if _old_import(x, clone)] if not (clone / reg.LEGACY_SHARED).exists() else []
    if not missing and not perimes:
        return
    if not perimes:
        if text and not text.endswith("\n"):
            text += "\n"
        _ecrire(f, (text + "\n".join(missing) + "\n").encode("utf-8"))
        return
    fresh: list[str] = []
    for x in lines:
        if x in perimes:
            if imports[0] in missing and imports[0] not in fresh:  # le commun prend le rang de l'ancien import
                fresh.append(imports[0])
            continue
        fresh.append(x)
    already = {_unescaped(x) for x in fresh}
    fresh += [x for x in missing if _unescaped(x) not in already]
    _ecrire(f, ("\n".join(fresh) + "\n").encode("utf-8"))


def _disconnect_import(p: Path, h: str, clone: Path) -> None:
    """Retire seulement les lignes d'import (et l'en-tête) posées par GoldenBrain, anciennes comprises ; le reste
    du fichier reste."""
    actuel = _lire(p)
    if actuel is None:
        return
    placed = {_unescaped(x) for x in texte_import(h, clone).decode("utf-8").splitlines()}
    lines = actuel.decode("utf-8", "replace").splitlines()
    kept = [x for x in lines if _unescaped(x) not in placed and not _old_import(x, clone)]
    if len(kept) != len(lines):
        _ecrire(p, ("\n".join(kept) + "\n").encode("utf-8") if kept else b"")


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
        if b["genre"] == "skills":
            _rendre_skills(p, clone)
        elif b["genre"] == "lien":
            if reg.est_lien(p):
                retirer_lien(p)
            if (clone / b["depot"]).is_dir() and not os.path.lexists(p):
                shutil.copytree(clone / b["depot"], p, symlinks=True)
        elif b["genre"] == "import" and not reg.est_lien(p):
            _disconnect_import(p, b["harnais"], clone)
        else:
            if reg.est_lien(p):
                retirer_lien(p)
            _ecrire(p, contenu(b["harnais"], clone))
    e.update(branche=False, branchements=[], genere={})
