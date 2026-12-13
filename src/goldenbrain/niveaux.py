"""Niveaux de lecture d'une tâche (N1 « synthèse ») : calcul et pose du bloc géré.

Rôle : produire, depuis la fiche et les lignes d'une tâche, les lignes du bloc N1 (état, situation,
reste, prochain pas, compte des lignes, liens `alimente`) et les écrire dans la tâche.
Frontières : ne lit ni n'écrit de fichier (le texte entre et sort) ; la pose d'un texte sur disque
reste au Vault. Ne calcule rien d'autre que ce bloc : ni N0, ni N3 (journal, étape suivante).
Invariants portés : INV-NIVEAUX-2 (le N1 est régénéré par le code à chaque écriture de la tâche,
jamais édité à la main ; il ne contient que des faits déjà présents dans la fiche).
"""

from __future__ import annotations

from goldenbrain import fiches

# Une ligne de synthèse reste lisible d'un coup d'œil : au-delà, on tronque (le N2 garde le détail).
MAX_LENGTH = 240
EMPTY = "—"


def _short(text: str) -> str:
    text = " ".join(str(text or "").split()) or EMPTY
    return text if len(text) <= MAX_LENGTH else text[: MAX_LENGTH - 1].rstrip() + "…"


def _liens(fm: dict, key: str) -> str:
    value = fm.get(key)
    if not value:
        return EMPTY
    if isinstance(value, str):
        value = [value]
    return ", ".join(str(v).strip() for v in value) or EMPTY


def lines_n1(text: str) -> list[str]:
    """Lignes du bloc N1 d'après le texte complet d'une tâche (frontmatter, fiche, lignes)."""
    fm = fiches.frontmatter(text)
    fiche = fiches.lire_fiche(text)
    open_count = [line for line in fiche["lignes"] if not line["fait"]]
    done = len(fiche["lignes"]) - len(open_count)
    return [
        f"- État : {fm.get('statut') or EMPTY} · maj {fm.get('updated') or EMPTY}",
        f"- Situation : {_short(fiche['situation'])}",
        f"- Reste : {_short(fiche['reste'])}",
        f"- Prochain pas : {_short(fiche['prochain_pas'])}",
        f"- Lignes : {len(open_count)} ouvertes ; {done} faites",
        f"- Liens : alimente {_liens(fm, 'alimente')}",
    ]


def apply(text: str) -> str:
    """Régénère le bloc N1 de `texte` (placé après le H1) ; le reste du texte ne bouge pas."""
    return fiches.write_synthesis(text, lines_n1(text))


def remove(text: str) -> str:
    """Retour arrière : retire le bloc N1, rien d'autre."""
    return fiches.write_synthesis(text, [])


def write_task(path, text: str) -> None:
    """Pose le texte d'une tâche avec son N1 régénéré (point d'écriture unique des tâches)."""
    fiches.ecrire_atomique(path, apply(text))
