"""Commandes du composeur (`/rex …`) : registre nom → description → exécuteur.

Rôle : porter la table des commandes et leur exécution ; ajouter une commande = ajouter une entrée à `COMMANDES`.
Frontières : aucun HTTP (voir `api_commandes`) ; le message part par `Moteur.soumettre`, jamais par une écriture
directe dans le vault ; la tâche source ne reçoit rien.
Invariants portés : INV-COMMANDES-1.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import langues
from .vault import Conflit, Invalide, NonTrouve


@dataclass(frozen=True)
class Commande:
    description: str  # clé de langue, localisée à la lecture
    confirmation: str  # clé de langue : phrase affichée après l'envoi
    executer: Callable  # (moteur, source, texte) -> dict


def _rex(moteur, source: str, texte: str) -> dict:
    cible = moteur.config.commandes.rex_tache.strip()
    try:
        fiche = moteur.vault.tache(cible) if cible else None
    except NonTrouve:
        fiche = None
    if fiche is None:
        raise Conflit(langues.t("serveur.commandes.rex_non_regle"))
    origine = moteur.vault.tache(source)
    moteur.soumettre(fiche.id, langues.t("serveur.commandes.rex_message", id=origine.id, titre=origine.titre, texte=texte),
                     humain=True)  # même voie qu'un message ordinaire : il lance l'agent de la tâche cible
    return {"tache": fiche.id, "titre": fiche.titre}


# INV-COMMANDES-1 : table unique, sans `elif` ; la liste de l'interface en est dérivée.
COMMANDES: dict[str, Commande] = {"rex": Commande("commandes.rex_description", "commandes.rex_confirmation", _rex)}


def lister() -> list[dict]:
    return [{"nom": n, "description": langues.t(c.description), "confirmation": langues.t(c.confirmation)} for n, c in COMMANDES.items()]


def executer(moteur, nom: str, source: str, texte: str) -> dict:
    if nom not in COMMANDES:
        raise NonTrouve(langues.t("serveur.commandes.inconnue", nom=nom))
    if not texte.strip():
        raise Invalide(langues.t("serveur.moteur.message_vide"))
    return COMMANDES[nom].executer(moteur, source, texte.strip())
