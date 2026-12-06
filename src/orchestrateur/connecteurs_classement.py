"""Classement des outils d'un connecteur : `lecture` ou `ecriture` (un outil inconnu compte comme écriture).

Rôle : dire, à partir du seul NOM d'un outil déclaré par un serveur, s'il ne peut que lire ; et appliquer
la surcharge que la personne a posée à l'écran. Un nom est découpé en jetons (sur `_ - . :` et aux
changements de casse), et chaque jeton est comparé à un verbe : un verbe d'écriture l'emporte toujours
(« get_and_delete », « list_then_send », « readonly_delete » sont écriture). Sans verbe de lecture reconnu,
le nom est inconnu, donc écriture.
Frontières : aucune lecture de la réponse du serveur ici (sa description, ses annotations `readOnlyHint` ne
sont pas consultées : elles ne pourraient qu'aggraver, et la sonde ne les rend pas) ; aucune écriture au
registre (`connecteurs_registre.classer`). Un nom hors `[A-Za-z0-9_.:-]` est écriture (jamais lu comme lecture).
Invariants portés : INV-CONN-3 (noms non fiables ; classement posé par la personne seule, jamais par un agent).
"""

from __future__ import annotations

import re

LECTURE = "lecture"
ECRITURE = "ecriture"
CLASSES = (LECTURE, ECRITURE)
# Verbes de lecture reconnus et verbes d'écriture : un jeton d'écriture l'emporte toujours.
VERBES_LECTURE = frozenset({"get", "list", "search", "read", "fetch", "describe", "query", "find", "show",
                            "view", "lookup", "retrieve", "count", "status", "info", "check", "inspect"})
VERBES_ECRITURE = frozenset({"create", "update", "delete", "remove", "send", "post", "put", "patch", "write",
                             "share", "move", "trash", "edit", "add", "set", "insert", "upsert", "drop",
                             "reply", "forward", "publish", "submit", "approve", "pay", "transfer", "execute",
                             "exec", "run", "call", "invoke", "modify", "rename", "revoke", "grant", "archive",
                             "purge", "clear", "restore", "label", "unshare", "mark", "copy", "save", "import",
                             "upload", "commit", "push", "merge", "close", "book", "order", "invite"})
NOM_OUTIL = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_SEPARATEURS = re.compile(r"[_\-.:]+")
_CASSE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def jetons(nom: str) -> list[str]:
    """Jetons minuscules d'un nom : découpage sur `_ - . :`, puis sur les changements de casse (`getUser`)."""
    decoupe = _CASSE.sub("_", nom)
    return [j.lower() for j in _SEPARATEURS.split(decoupe) if j]


def classer(nom: str) -> str:
    """Classement par défaut d'un outil d'après son nom seul."""
    if not NOM_OUTIL.fullmatch(nom):
        return ECRITURE
    mots = jetons(nom)
    if not mots or any(m in VERBES_ECRITURE for m in mots):
        return ECRITURE
    if any(m in VERBES_LECTURE for m in mots):
        return LECTURE
    return ECRITURE  # inconnu : traité comme écriture


def effectif(nom: str, surcharges: dict[str, str]) -> str:
    """Le classement qui s'applique : celui que la personne a posé pour ce nom, sinon celui du nom.

    Une surcharge n'est jamais lue pour un nom qui n'est pas celui posé : un outil renommé ou nouveau
    retombe sur le classement par défaut, donc en écriture s'il est inconnu.
    """
    classe = surcharges.get(nom)
    return classe if classe in CLASSES else classer(nom)
