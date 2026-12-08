"""Nouveautés d'une version publiée : `CHANGELOG.md`, note de version, commande `gh release create`.

Rôle : appelé par la CI au moment de publier une version verte vers le dépôt public.
  journal  : ajoute en tête de `CHANGELOG.md` la section de la version (entrées de `depuis..jusqua`),
             écrit la note de version à part et imprime le numéro de version ;
  message  : imprime le message du commit unique poussé sur le dépôt public : sujet `vVERSION : thème`, une ligne
             `Nouveauté:` par entrée de `depuis..jusqua` (à défaut les titres des enregistrements couverts) ;
             avec `--changelog`, écrit aussi le `CHANGELOG.md` de la même version, à poser dans ce commit ;
  preparer : ce que la CI publie, en un appel : version et arbre (`--ref` + `CHANGELOG.md`) imprimés,
             message et journal écrits ; plage retrouvée depuis la tête publique `--public` ;
             code 3 si rien n'a changé ; aucune référence déplacée (la CI fait le commit) ;
  release  : imprime la commande `gh release create` de cette version ; ne l'exécute qu'avec `--envoyer`.
Frontières : n'envoie rien sans `--envoyer` (publication externe = accord écrit de l'utilisateur) ; ne pousse rien ;
les entrées viennent de `orchestrateur.nouveautes` (INV-NOUV-1).
"""

import argparse
import datetime as dt
import subprocess
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "src"))

from orchestrateur import nouveautes  # noqa: E402


def _publication(a):
    precedent = Path(a.precedent).read_text(encoding="utf-8") if a.precedent else ""
    jour = dt.date.fromisoformat(a.jour) if a.jour else dt.date.today()
    return nouveautes.publication(Path(a.depot), a.depuis or None, a.jusqua, precedent, jour)


def journal(a) -> int:
    p = _publication(a)
    Path(a.sortie).write_text(p["changelog"], encoding="utf-8")
    if a.notes:
        Path(a.notes).write_text(p["notes"], encoding="utf-8")
    print(p["version"])
    return 0


def message(a) -> int:
    p = _publication(a)
    if a.changelog:
        Path(a.changelog).write_text(p["changelog"], encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")  # message de commit : sous Windows la sortie serait en cp1252 (accents illisibles)
    sys.stdout.write(p["message"])
    return 0


def release(a) -> int:
    commande = ["gh", "release", "create", f"v{a.version}", "--repo", a.depot_distant, "--target", a.cible,
                "--title", f"GoldenBrain {a.version}", "--notes-file", a.notes]
    if not a.envoyer:
        print(" ".join(commande))
        return 0
    return subprocess.run(commande).returncode


def preparer(a: argparse.Namespace) -> int:
    jour = dt.date.fromisoformat(a.jour) if a.jour else dt.date.today()
    p = nouveautes.preparer_publication(Path(a.depot), a.ref, a.public or None, jour)
    if p is None:
        return 3
    Path(a.message_sortie).write_text(p["message"], encoding="utf-8")
    Path(a.changelog_sortie).write_text(p["changelog"], encoding="utf-8")
    if a.notes:
        Path(a.notes).write_text(p["notes"], encoding="utf-8")
    print(p["version"], p["arbre"])
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sous = p.add_subparsers(dest="action", required=True)
    j = sous.add_parser("journal", help="mettre CHANGELOG.md à jour pour une version")
    j.add_argument("--depot", default=str(RACINE), help="dépôt git où lire l'historique")
    j.add_argument("--depuis", default="", help="dernière version publiée (vide : tout l'historique)")
    j.add_argument("--jusqua", default="HEAD", help="version à publier")
    j.add_argument("--precedent", help="CHANGELOG.md de la version publiée précédente")
    j.add_argument("--sortie", default="CHANGELOG.md")
    j.add_argument("--notes", help="fichier où écrire la note de version (Release GitHub)")
    j.add_argument("--jour", help="date de la version, AAAA-MM-JJ (défaut : aujourd'hui)")
    m = sous.add_parser("message", help="message du commit public : sujet « vVERSION : thème » et lignes « Nouveauté: »")
    m.add_argument("--depot", default=str(RACINE), help="dépôt git où lire l'historique")
    m.add_argument("--depuis", default="", help="dernière version publiée (vide : tout l'historique)")
    m.add_argument("--jusqua", default="HEAD")
    m.add_argument("--precedent", help="CHANGELOG.md de la version publiée précédente (fixe le numéro)")
    m.add_argument("--changelog", help="fichier où écrire le CHANGELOG.md de cette version")
    m.add_argument("--jour", help="AAAA-MM-JJ (défaut : aujourd'hui)")
    r = sous.add_parser("release", help="note de version GitHub (gh release create)")
    r.add_argument("--version", required=True)
    r.add_argument("--depot-distant", required=True, help="propriétaire/dépôt sur GitHub")
    r.add_argument("--cible", required=True, help="enregistrement publié (empreinte)")
    r.add_argument("--notes", required=True, help="fichier écrit par `journal --notes`")
    r.add_argument("--envoyer", action="store_true", help="exécuter réellement (sinon : afficher la commande)")
    q = sous.add_parser("preparer", help="version, arbre, message et journal du commit public")
    q.add_argument("--depot", default=str(RACINE), help="dépôt git où lire l'historique")
    q.add_argument("--ref", default="HEAD", help="version à publier (mvp)")
    q.add_argument("--public", default="", help="tête du dépôt public (vide au premier envoi)")
    q.add_argument("--jour", help="date de la version (AAAA-MM-JJ), défaut aujourd'hui")
    q.add_argument("--message-sortie", required=True, help="fichier où écrire le message du commit")
    q.add_argument("--changelog-sortie", required=True, help="fichier où écrire CHANGELOG.md")
    q.add_argument("--notes", help="fichier où écrire la note de version")
    a = p.parse_args()
    return {"journal": journal, "message": message, "preparer": preparer, "release": release}[a.action](a)


if __name__ == "__main__":
    sys.exit(main())
