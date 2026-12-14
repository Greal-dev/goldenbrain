"""Fiche absente ≠ question : relance automatique bornée, puis `bloque` motivé ; fiche répétée : tour clos.

Rôle : juger la fin d'un tour réussi qui ne rend aucun bloc `<fiche>` (texte libre, ou résultat vide) :
la première fois, redemander la fiche (le moteur resoumet `MESSAGE`) ; la seconde, bloquer la tâche avec
un motif lisible. Compter ces cas (`public`). Garder le texte entier du tour (`Rendered`) et reconnaître
la même fiche rendue sans fin sous un but hors de portée (le crochet de fin du harnais relance l'agent).
Frontières : ne touche ni au vault ni à la file (le moteur applique le verdict) ; un tour arrêté à la main
ou en échec n'est jamais jugé ici.
Invariants portés : INV-EXEC-12 (au plus une relance de fiche par tâche et par panne ; jamais de retour
vers l'utilisateur sur une simple fiche manquante), INV-CASES-1 (la règle des cases est dite dans la relance),
INV-BUT-4 (un but hors de portée ne retient pas le tour).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from . import fiches, langues
from .vault import ErreurOrch

log = logging.getLogger(__name__)

MESSAGE = ("[GoldenBrain — fiche manquante] Ton dernier message ne se termine pas par un bloc <fiche> lisible : "
           "le bloc s'encadre des balises <fiche> et </fiche>, pas d'un bloc de code (``` ) ; la ligne `statut:` "
           "doit valoir exactement en_cours, en_attente ou terminee (jamais cloture, validé "
           "ni plusieurs valeurs). Ne refais pas le travail : rends seulement le bloc <fiche> final (statut, "
           "fait, resultat, essai, situation, reste, prochain_pas, sous_taches). Découpe ton travail en cases dans "
           "sous_taches : une case vide interdit terminee, toutes cochées valent terminee. terminee = ton travail est "
           "fait, l'utilisateur le valide ; en_attente = l'utilisateur seul peut te répondre, avec une "
           "question dans prochain_pas ; en_cours = tu continues ou tu attends une machine ou un autre agent.")
MOTIF = "fiche absente ou statut illisible après relance : l'agent n'a pas rendu de bloc <fiche> valide"

REPEATS_MAX = 3  # INV-BUT-4 : sur les journaux réels, aucun tour sain ne rend trois fois de suite la même fiche
REPEATED = f"même fiche répétée {REPEATS_MAX} fois sans rien de nouveau : le but n'est pas atteint"


@dataclass
class Rendered:
    """Ce que l'agent a rendu pendant un tour : textes entiers, et fiches identiques d'affilée (INV-BUT-4)."""
    texts: list[str] = field(default_factory=list)
    sheet: tuple | None = None
    repeats: int = 0

    def note(self, text: str) -> bool:
        """Retient un message ; vrai quand la même fiche lisible revient `REPEATS_MAX` fois sans outil entre elles."""
        self.texts.append(text)
        status = fiches.declaration(text)
        sheet = (status, fiches.analyser_rendu(text)) if status else None
        self.repeats = 0 if sheet is None else self.repeats + 1 if sheet == self.sheet else 1
        self.sheet = sheet
        return self.stuck

    def progress(self) -> None:
        """Un outil a servi : l'agent avance, ses fiches passées ne comptent plus."""
        self.sheet, self.repeats = None, 0

    @property
    def stuck(self) -> bool:
        return self.repeats >= REPEATS_MAX

    @property
    def text(self) -> str:
        """Tout le tour, comme l'adaptateur Claude : un mot après la fiche ne la fait pas perdre."""
        return "\n\n".join(self.texts)

    @property
    def preview(self) -> str:
        return self.texts[-1][-300:] if self.texts else ""


class RelanceFiche:
    def __init__(self):
        self.relancees: set[str] = set()  # tâches déjà relancées, tant que leur fiche manque
        self.compte = {"absentes": 0, "relancees": 0, "bloquees": 0}

    def juger(self, ident: str, final: str | None) -> str | None:
        """None (fiche présente et lisible), `relancer` ou `bloquer`. INV-FINTOUR-1 : une fiche dont la ligne
        `statut:` est absente ou illisible vaut une fiche absente : relancée, jamais lue comme « Bloqué »."""
        if final is not None and fiches.analyser_rendu(final) is not None and fiches.declaration(final):
            self.relancees.discard(ident)
            return None
        self.compte["absentes"] += 1
        if ident in self.relancees:
            self.relancees.discard(ident)
            self.compte["bloquees"] += 1
            return "bloquer"
        self.relancees.add(ident)
        self.compte["relancees"] += 1
        return "relancer"

    def public(self) -> dict:
        return dict(self.compte)


def redemander(moteur, ident: str) -> None:
    """Remet dans la file de la tâche la demande de fiche ; un refus de la file se journalise."""
    try:
        moteur.soumettre(ident, MESSAGE)
    except ErreurOrch as e:
        log.warning("relance de fiche de %s impossible : %s", ident, e)


def report_repeats(moteur, ident: str, harnais: str, tour) -> None:
    """Tour clos sur une fiche répétée : l'incident dit que le but n'est pas atteint (INV-BUT-4). À appeler après
    la clôture des incidents d'un tour abouti, qui l'effacerait."""
    if tour and tour.rendered.stuck and not tour.arrete:
        moteur.incidents.noter(ident, harnais, REPEATED, langues.t("serveur.incidents.repetition_action"))
