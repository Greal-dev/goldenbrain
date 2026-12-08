"""Commandes du composeur (`/rex …`, `/goal …`) : registre GoldenBrain et registre des commandes du harnais.

Rôle : porter la table des commandes GoldenBrain et leur exécution (ajouter une commande = une entrée à `COMMANDES`) ;
la table des commandes natives de chaque harnais (`HARNAIS`) et la reconnaissance d'un message qui en ouvre une.
Frontières : aucun HTTP (voir `api_commandes`) ; le message part par `Moteur.soumettre`, jamais par une écriture
directe dans le vault ; la tâche source ne reçoit rien ; une commande du harnais n'est jamais exécutée ici.
Invariants portés : INV-COMMANDES-1, INV-COMMANDES-2.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from . import consignes, fiches, langues, reflexes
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

# INV-COMMANDES-2 : commandes natives reconnues quand elles ouvrent le message d'un tour non interactif (essai réel
# `claude -p` 2.1.336 : /goal, /compact, /context, /review, /security-review, /init et les skills ; /model et /effort
# écartées, leur réglage ne vaut que pour le processus du tour). Nom → (clé de description, indice d'argument).
HARNAIS: dict[str, dict[str, tuple[str, str]]] = {"claude": {
    "goal": ("commandes.claude_goal", "<condition> | clear"),
    "compact": ("commandes.claude_compact", "[consignes]"),
    "context": ("commandes.claude_context", ""),
    "review": ("commandes.claude_review", ""),
    "security-review": ("commandes.claude_security_review", ""),
    "init": ("commandes.claude_init", ""),
}}
_TETE = re.compile(r"/([\w-]+)(?:\s|$)")  # même forme qu'une commande du composeur (INV-COMMANDES-1)


def _skills(harnais: str) -> list[dict]:
    """Skills perso du poste (dossiers de l'inventaire des consignes), invoqués par `/<nom>`."""
    if harnais not in HARNAIS or harnais not in consignes.SKILLS:
        return []
    base = reflexes.maison() / consignes.SKILLS[harnais]
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.iterdir()):
        if d.is_dir() and not d.name.startswith(".") and (d / "SKILL.md").is_file():
            fm = fiches.frontmatter(reflexes.lire(d / "SKILL.md"))
            out.append({"nom": str(fm.get("name") or d.name), "description": " ".join(str(fm.get("description") or "").split())})
    return out


def du_harnais(harnais: str) -> list[dict]:
    """Commandes natives du harnais puis ses skills ; vide pour un harnais sans commandes connues."""
    natives = [{"nom": n, "description": langues.t(c), "argument": a} for n, (c, a) in HARNAIS.get(harnais, {}).items()]
    vus = {c["nom"] for c in natives} | set(COMMANDES)  # une commande GoldenBrain ou native prime sur un skill homonyme
    return natives + [{**s, "argument": ""} for s in _skills(harnais) if s["nom"] not in vus]


def native(harnais: str, texte: str) -> bool:
    """INV-COMMANDES-2 : le message ouvre une commande du harnais ; il part alors seul, sans rien devant."""
    m = _TETE.match(texte)
    return bool(m) and m[1] not in COMMANDES and any(c["nom"] == m[1] for c in du_harnais(harnais))


def lister(harnais: str = "") -> list[dict]:
    gb = [{"nom": n, "description": langues.t(c.description), "confirmation": langues.t(c.confirmation),
           "groupe": "goldenbrain", "section": "GoldenBrain", "argument": ""} for n, c in COMMANDES.items()]
    return gb + [{**c, "groupe": harnais, "section": reflexes.LIBELLES.get(harnais, harnais)} for c in du_harnais(harnais)]


def executer(moteur, nom: str, source: str, texte: str) -> dict:
    if nom not in COMMANDES:
        raise NonTrouve(langues.t("serveur.commandes.inconnue", nom=nom))
    if not texte.strip():
        raise Invalide(langues.t("serveur.moteur.message_vide"))
    return COMMANDES[nom].executer(moteur, source, texte.strip())
