"""Tâches urgentes : la marque `urgent: <date ISO>` du frontmatter, et la liste que lit le bandeau permanent.

Rôle : poser ou retirer la clé seule, lister les tâches urgentes encore ouvertes.
Frontières : aucune route (`api_urgence`), aucun statut posé ici (« Terminé » passe par le geste humain existant) ;
`updated` n'est pas rafraîchi : une marque d'attention n'est pas une modification de la tâche.
Invariants portés : INV-URGENT-1 (marque humaine seule, bandeau jusqu'au clic), INV-VAULT-1 (édition ligne à ligne).
"""

from __future__ import annotations

import datetime as dt

from . import fiches, statuts

CLE = "urgent"


def marquee(t) -> str:
    return str(t.fm.get(CLE) or "")


def _poser(vault, ident: str, valeur: str | None) -> None:
    t = vault.tache(ident)
    texte = fiches.lire(t.chemin)
    nouveau = fiches.modifier_cles(texte, {CLE: valeur})
    if nouveau != texte:
        vault._index = None
        fiches.ecrire_atomique(t.chemin, nouveau)


def marquer(vault, ident: str, maintenant=dt.datetime.now) -> None:
    """Idempotent : une tâche déjà urgente garde sa date d'origine (son rang dans le bandeau)."""
    if not marquee(vault.tache(ident)):
        _poser(vault, ident, maintenant().isoformat(timespec="seconds"))


def detacher(vault, ident: str) -> None:
    _poser(vault, ident, None)


def liste(vault, state_of=None) -> list[dict]:
    """Urgentes encore ouvertes, la plus ancienne d'abord ; une tâche close ou supprimée n'y figure plus (INV-URGENT-1).
    Chaque ligne porte le statut montré (`statut8`) et l'état d'exécution (`etat_execution`, lu du moteur) : le bandeau les affiche."""
    ouvertes = vault.cfg.statuts_ouverts
    urgentes = sorted((marquee(t), t.id, t) for t in vault.index()[0].values() if marquee(t) and t.statut in ouvertes)
    return [{"id": i, "titre": t.titre, "depuis": depuis, "statut": t.statut,
             "statut8": statuts.affiche(t.statut, t.fm, vault.retour),
             "etat_execution": state_of(i) if state_of else "inactif"} for depuis, i, t in urgentes]
