"""Migration des demandes et traces du corps des tâches vers le journal compagnon (ontologie v3, étape 3).

Rôle : pour chaque tâche qui porte encore les sections `## Demandes` et `## Traces` dans son corps,
archiver l'original, créer `<projet>/journal/<tâche>.md` (demandes compactées, doublons retirés),
retirer ces sections du corps et poser la clé `journal:` de la fiche. Dry-run par défaut.
Une tâche déjà migrée dont le corps a repris des lignes (code antérieur au journal) est complétée :
ces lignes rejoignent le journal existant, archivé lui aussi.
Frontières : ne touche qu'aux tâches (`taches/*.md`) et à `Archives/` ; ne migre rien d'autre (lignes,
notes et livrables restent dans le corps). Ne lit pas les journaux pour une lecture d'ensemble.
Ordre de sécurité : archive (copie octet pour octet) → journal → tâche ; la tâche est réécrite en
dernier, si bien qu'une interruption laisse l'original intact dans le corps (voir le rapport).
Retour arrière : `--retour` recolle le journal dans le corps et retire la clé `journal:`.
En-têtes : `--entetes` pose le frontmatter des journaux créés sans lui (ajout seul, rien d'autre).
Invariants : INV-NIVEAUX-1 (le journal sort de la lecture d'office), INV-VAULT-1 (le texte hors
sections migrées est restitué tel quel), INV-VAULT-2 (écritures atomiques via `fiches`).
Usage : python scripts/migrer_journal.py <racine-vault> [--appliquer] [--archives NOM]
        [--retour | --entetes]
"""

from __future__ import annotations

import argparse
import datetime
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from goldenbrain import fiches, logbook, niveaux  # noqa: E402

ARCHIVES = "Archives"
_TITRE = re.compile(r'^titre:\s*"?(.+?)"?\s*$', re.MULTILINE)
_MIGRATED_ON = re.compile(r"^Original : \[\[Archives/migration-journal-(\d{4}-\d{2}-\d{2})/", re.MULTILINE)
_DATED_LINE = re.compile(r"^- (\d{4}-\d{2}-\d{2})\b", re.MULTILINE)


def taches(racine: Path) -> list[Path]:
    """Tâches du vault, dans l'ordre de chemin ; ni Archives ni dossiers cachés.

    Un dossier caché (`.claude/worktrees`) abrite des copies du vault tenues par d'autres agents :
    la passe du 2026-12-11 en avait modifié 70 fiches.
    """
    return sorted(
        p
        for p in racine.rglob("*.md")
        if p.parent.name == "taches"
        and not any(part == ARCHIVES or part.startswith(".") for part in p.relative_to(racine).parts)
    )


def _titre(texte: str, defaut: str) -> str:
    m = _TITRE.search(texte.split("\n## ", 1)[0])
    if m:
        return m.group(1).strip()
    for ligne in texte.splitlines():
        if ligne.startswith("# "):
            return ligne[2:].strip()
    return defaut


def _a_des_sections(texte: str) -> bool:
    entetes = set(texte.splitlines())
    return any(f"## {s}" in entetes for s in logbook.SECTIONS)


def _rel(racine: Path, chemin: Path) -> str:
    """Chemin vault sans extension, tel qu'il s'écrit dans un lien `[[...]]`."""
    return chemin.relative_to(racine).with_suffix("").as_posix()


def migrer_tache(racine: Path, tache: Path, dossier_archive: str, appliquer: bool) -> str:
    """Migre une tâche ; renvoie le compte rendu d'une ligne. N'écrit que si `appliquer`."""
    nom = tache.relative_to(racine).as_posix()
    texte = fiches.lire(tache)
    if not _a_des_sections(texte):
        return f"ignorée (sans section à migrer) : {nom}"
    journal = logbook.log_path(tache)
    journal_avant = fiches.lire(journal) if journal.exists() else None
    archive = racine / ARCHIVES / dossier_archive / tache.relative_to(racine)
    origine = _rel(racine, archive)
    nb_demandes = len(logbook.section_lines(texte, "Demandes"))
    nb_traces = len(logbook.section_lines(texte, "Traces"))
    texte_journal = journal_avant or logbook.new_log(
        _titre(texte, tache.stem), tache.stem, datetime.date.today(), origin=origine
    )
    for section in logbook.SECTIONS:
        for ligne in logbook.section_lines(texte, section):
            texte_journal = logbook.add_log_line(texte_journal, section, ligne)
    texte_tache = logbook.strip_sections(texte)
    texte_tache = fiches.modifier_cles(
        texte_tache, {logbook.KEY: logbook.wikilink(_rel(racine, journal))}
    )
    bilan = (
        f"{nom} : {nb_demandes} demande(s) et {nb_traces} trace(s) → "
        f"{journal.relative_to(racine).as_posix()}"
    )
    if not appliquer:
        return ("à migrer, " if journal_avant is None else "à compléter, ") + bilan
    originaux = {archive: texte}
    if journal_avant is not None:
        originaux[racine / ARCHIVES / dossier_archive / journal.relative_to(racine)] = journal_avant
    for copie in originaux:
        if copie.exists():
            raise FileExistsError(f"archive déjà présente, rien écrit : {copie}")
    for copie, original in originaux.items():  # copie octet pour octet avant toute modification
        copie.parent.mkdir(parents=True, exist_ok=True)
        fiches.ecrire_atomique(copie, original)
    journal.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(journal, texte_journal)
    niveaux.write_task(tache, texte_tache)
    return ("migrée, " if journal_avant is None else "complétée, ") + bilan


def retour_tache(racine: Path, tache: Path, appliquer: bool) -> str:
    """Recolle le journal dans le corps de la tâche et retire la clé `journal:` (retour arrière)."""
    nom = tache.relative_to(racine).as_posix()
    journal = logbook.log_path(tache)
    if not journal.exists():
        return f"ignorée (pas de journal) : {nom}"
    if not appliquer:
        return f"à recoller : {nom}"
    texte_journal = fiches.lire(journal)
    texte = fiches.modifier_cles(fiches.lire(tache), {logbook.KEY: None})
    for section in logbook.SECTIONS:
        for ligne in logbook.section_lines(texte_journal, section):
            # dans la section que le corps porterait déjà : les lecteurs s'arrêtent à la première
            texte = fiches.ajouter_a_section(texte, section, ligne)
    niveaux.write_task(tache, texte)
    journal.unlink()
    return f"recollée : {nom}"


def _created(log_text: str, default: datetime.date) -> datetime.date:
    """Création d'un journal sans en-tête : jour de sa migration, sinon de sa première ligne datée."""
    m = _MIGRATED_ON.search(log_text) or _DATED_LINE.search(log_text)
    return datetime.date.fromisoformat(m.group(1)) if m else default


def add_header(racine: Path, tache: Path, appliquer: bool) -> str:
    """Pose le frontmatter d'un journal qui n'en a pas ; le texte présent est restitué octet pour octet."""
    path = logbook.log_path(tache)
    nom = path.relative_to(racine).as_posix()
    if not path.exists():
        return f"ignorée (pas de journal) : {nom}"
    before = fiches.lire(path)
    after = logbook.with_header(before, _created(before, datetime.date.today()))
    if after == before:
        return f"ignoré (en-tête déjà présent) : {nom}"
    if not appliquer:
        return f"en-tête à poser : {nom}"
    fiches.ecrire_atomique(path, after)
    return f"en-tête posé : {nom}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("racine", type=Path, help="racine du vault")
    parser.add_argument("--appliquer", action="store_true", help="écrit (sans cette option : dry-run)")
    parser.add_argument("--archives", default=f"migration-journal-{datetime.date.today():%Y-%m-%d}")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--retour", action="store_true", help="retour arrière : recoller les journaux")
    mode.add_argument("--entetes", action="store_true", help="poser le frontmatter des journaux sans en-tête")
    args = parser.parse_args(argv)
    racine = args.racine.resolve()
    for tache in taches(racine):
        if args.retour:
            print(retour_tache(racine, tache, args.appliquer))
        elif args.entetes:
            print(add_header(racine, tache, args.appliquer))
        else:
            print(migrer_tache(racine, tache, args.archives, args.appliquer))
    return 0


if __name__ == "__main__":
    sys.exit(main())
