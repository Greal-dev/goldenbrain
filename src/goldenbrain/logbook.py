"""Journal d'une tâche (N3) : fichier compagnon `<projet>/journal/<tâche>.md` qui porte les demandes
et les traces, sorti du corps de la tâche.

Rôle : calculer le texte du journal (en-tête, ajout d'une ligne compacté, retrait des sections du
corps) et situer son fichier, frère du dossier `taches/`. Frontières : ne lit ni n'écrit de fichier
(le texte entre et sort) ; la pose sur disque et la clé `journal:` de la fiche restent au Vault.
Invariants portés : INV-NIVEAUX-1 (le journal n'est jamais lu d'office : ce module ne fournit aucune
lecture d'ensemble) ; INV-VAULT-1 (seules les sections nommées sont retirées ou ajoutées, le reste
du texte n'est pas touché).
"""

from __future__ import annotations

import datetime
import re
from pathlib import Path

from goldenbrain import fiches

KEY = "journal"  # clé gérée de la fiche de la tâche : lien vers le journal
FOLDER = "journal"
TYPE = "journal-tache"  # type déclaré par l'ontologie du vault, où `type` et `created` sont obligatoires
SECTIONS = ("Demandes", "Traces")
# Une demande compactée tient en une ligne lisible ; le détail reste dans la tâche d'origine.
DEMAND_MAX = 200
_DEMAND = re.compile(r"^- (\d{4}-\d{2}-\d{2}) — (.*)$")
# Une section s'arrête au prochain titre de niveau 2 ou à un bloc géré par le code.
_FIN_SECTION = re.compile(r"^(## |<!-- orchestrateur:)")


def log_path(task_path: Path) -> Path:
    """Fichier du journal d'une tâche : `<parent de taches>/journal/<même nom>`."""
    return task_path.parent.parent / FOLDER / task_path.name


def wikilink(rel: str) -> str:
    """Lien vault (sans extension) vers un fichier, tel qu'il s'écrit dans la fiche."""
    return f"[[{rel}]]"


def with_header(log_text: str, created: datetime.date) -> str:
    """Journal précédé de son frontmatter ; un texte qui en porte déjà un est rendu tel quel (INV-VAULT-1)."""
    if fiches.decouper(log_text)[0] is not None:
        return log_text
    eol = fiches.fin_de_ligne(log_text)
    return eol.join(["---", f"type: {TYPE}", f"created: {created:%Y-%m-%d}", "---", "", log_text])


def new_log(title: str, stem: str, created: datetime.date, origin: str | None = None) -> str:
    """En-tête d'un journal neuf ; `origin` garde la trace de l'original archivé (migration)."""
    title_text = " ".join(str(title).split())
    lines = [f"# Journal — {title_text}", "", f"Tâche : {wikilink(stem)}"]
    if origin:
        lines.append(f"Original : {wikilink(origin)}")
    return with_header("\n".join(lines) + "\n", created)


def _cut(line: str, size: int) -> str:
    return line if len(line) <= size else line[: size - 1].rstrip() + "…"


def _key(line: str) -> tuple[str, str] | str:
    # Une demande est identifiée par sa date et le début de son titre (avant « : ») : la répétition
    # d'une même demande à la même date, constatée dans les tâches, ne s'ajoute pas deux fois.
    m = _DEMAND.match(line)
    return (m.group(1), m.group(2).split(" : ", 1)[0][:30]) if m else line


def section_lines(text: str, title: str) -> list[str]:
    """Lignes de liste d'une section `## title` (vide si absente)."""
    lines = text.splitlines()
    try:
        start = lines.index(f"## {title}")
    except ValueError:
        return []
    out = []
    for line in lines[start + 1:]:
        if _FIN_SECTION.match(line):
            break
        if line.startswith("- "):
            out.append(line)
    return out


def add_log_line(log_text: str, section: str, line: str) -> str:
    """Ajoute une ligne à une section du journal, sans doublon ; les demandes sont compactées."""
    if section not in SECTIONS:
        raise ValueError(f"section de journal inconnue : {section}")
    line = " ".join(line.split())
    if section == "Demandes":
        line = _cut(line, DEMAND_MAX)
    seen = {_key(x) for x in section_lines(log_text, section)}
    if _key(line) in seen:
        return log_text
    return fiches.ajouter_a_section(log_text, section, line)


def remove_section(text: str, title: str) -> str:
    """Retire la section `## title` (titre, lignes et lignes vides qui la suivent), rien d'autre."""
    lines = text.splitlines(keepends=True)
    header = f"## {title}"
    for i, line in enumerate(lines):
        if line.rstrip("\r\n") == header:
            end = i + 1
            while end < len(lines) and not _FIN_SECTION.match(lines[end]):
                end += 1
            return "".join(lines[:i] + lines[end:])
    return text


def strip_sections(task_text: str) -> str:
    """Texte de la tâche sans ses sections de journal (le corps garde le reste)."""
    for title in SECTIONS:
        task_text = remove_section(task_text, title)
    return task_text
