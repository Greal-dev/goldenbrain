"""Classement des outils d'un connecteur : `lecture` ou `ecriture` (un outil inconnu compte comme écriture).

Rôle : dire, à partir du seul NOM d'un outil déclaré par un serveur, s'il ne peut que lire ; et appliquer
la surcharge que la personne a posée à l'écran. Un nom est découpé en jetons (sur `_ - . :` et aux
changements de casse). Liste blanche : il n'est « lecture » que si CHAQUE jeton est connu (un verbe de lecture,
un nom courant, un nombre) et qu'au moins un est un verbe de lecture. Un seul jeton inconnu suffit à le
rendre écriture : « cancel_status », « notify_and_get », « fetch_and_deploy », « readonly_delete » sont
écriture, sans qu'il faille nommer tous les verbes d'écriture possibles (une liste noire en oublie toujours).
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
VERBES_LECTURE = frozenset({"get", "list", "search", "read", "fetch", "describe", "query", "find", "show",
                            "view", "lookup", "retrieve", "count", "status", "info", "check", "inspect"})
# Noms courants et mots de liaison qui n'agissent pas : ils accompagnent un verbe de lecture sans rien changer.
# Aucun verbe d'écriture usuel (« label », « comment », « order », « share »… n'y figurent qu'au pluriel ou pas
# du tout ; un test garde la liste) ; ni « and », « then », « or », « in » : ils signalent deux gestes ou un
# enregistrement (« check_in »). Un nom absent d'ici n'est pas interdit : il reste écriture jusqu'à ce que la
# personne le pose en lecture à l'écran.
_NOMS = ("user account profile file folder directory item page table column row message thread draft event "
         "calendar drive document doc content permission revision version issue repo repository project task "
         "channel team member contact image text key value field property attribute entry category history "
         "result summary detail tool resource schema setting config name id path url size type mail email "
         "inbox database collection product customer invoice transaction balance board card sheet spreadsheet "
         "slide form response attachment notification workspace organization org branch pr").split()
_PLURIELS = {n[:-1] + "ies" if n.endswith("y") else n + "s" for n in _NOMS}
MOTS_NEUTRES = frozenset(_NOMS) | _PLURIELS | frozenset(
    {"labels", "comments", "tags", "logs", "records", "notes", "orders", "payments", "commits", "data",
     "metadata", "by", "for", "of", "all", "my", "me", "current", "recent", "shared", "latest", "own",
     "first", "last"})
NOM_OUTIL = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
_SEPARATEURS = re.compile(r"[_\-.:]+")
_CASSE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NOMBRE = re.compile(r"v?[0-9]{1,4}")


def jetons(nom: str) -> list[str]:
    """Jetons minuscules d'un nom : découpage sur `_ - . :`, puis sur les changements de casse (`getUser`)."""
    decoupe = _CASSE.sub("_", nom)
    return [j.lower() for j in _SEPARATEURS.split(decoupe) if j]


def classer(nom: str) -> str:
    """Classement par défaut d'un outil d'après son nom seul."""
    if not NOM_OUTIL.fullmatch(nom):
        return ECRITURE
    mots = jetons(nom)
    if not any(m in VERBES_LECTURE for m in mots):
        return ECRITURE
    # INV-CONN-3 : un seul jeton hors du vocabulaire connu suffit à ne pas présumer la lecture.
    connu = all(m in VERBES_LECTURE or m in MOTS_NEUTRES or _NOMBRE.fullmatch(m) for m in mots)
    return LECTURE if connu else ECRITURE


def effectif(nom: str, surcharges: dict[str, str]) -> str:
    """Le classement qui s'applique : celui que la personne a posé pour ce nom, sinon celui du nom.

    Une surcharge n'est jamais lue pour un nom qui n'est pas celui posé : un outil renommé ou nouveau
    retombe sur le classement par défaut, donc en écriture s'il est inconnu.
    """
    classe = surcharges.get(nom)
    return classe if classe in CLASSES else classer(nom)
