"""Barre IA du lecteur appliquée au fichier ouvert (tranche 4 de l'explorateur).

Rôle : pour un .md ou un .txt hors vault ouvert sur le poste, demander au modèle du rôle `notes` une retouche du texte
(reformuler, réorganiser, résumer, consigne libre) et rendre la proposition avec le texte complet qui en résulterait.
Frontières : aucune écriture ici ; l'application passe par `lecteur_ecriture.write` (PUT /api/lecteur/edition : contrôle
`mtime_ns`, écriture atomique) sur geste explicite « Appliquer ». La frontmatter d'un .md n'est ni soumise au modèle ni
réécrite autrement que telle quelle ; une tâche ne se crée pas d'ici (c'est la barre de Notes).
Invariants portés : INV-LECTEUR-IA-1 (proposition seulement, écriture au geste humain, poste seul), INV-NOTECHAT-1
(mêmes consignes et même forme de réponse que la barre de Notes), INV-NOTE-2 (écriture par le chemin de l'éditeur).
"""

from __future__ import annotations

from . import langues, notes_chat
from .notes_ia import executer, extraire
from .vault import Invalide

ACTIONS = tuple(notes_chat.RETOUCHES)  # reformuler, reorganiser, resumer, libre : jamais de tâche depuis le lecteur


def split_front(ext: str, content: str) -> tuple[str, str]:
    """(frontmatter, corps) : seule la frontmatter d'un .md est mise à part ; un .txt entier est le corps."""
    m = notes_chat.FRONT.match(content) if ext == "md" else None
    return (m.group(0), content[m.end():]) if m else ("", content)


async def proposer(engine, doc: dict, action: str, instruction: str = "") -> dict:
    """Proposition de retouche de `doc` (sortie de `lecteur_ecriture.load`) ; `nouveau` est le texte complet résultant."""
    if action not in ACTIONS:
        raise Invalide(langues.t("serveur.notes_chat.action_attendue"))
    instruction = (instruction or "").strip()
    header, corps = split_front(doc["ext"], doc["contenu"])
    if not corps.strip():
        raise Invalide(langues.t("serveur.notes_chat.note_vide"))
    if len(corps) > notes_chat.TAILLE_MAX:
        raise Invalide(langues.t("serveur.notes_chat.note_trop_longue", n=len(corps), max=notes_chat.TAILLE_MAX))
    if action == "libre" and not instruction:
        raise Invalide(langues.t("serveur.notes_chat.consigne_attendue"))
    message = notes_chat.RETOUCHES[action] + " Rends seulement le texte résultant, entre <proposition> et </proposition>."
    if instruction and action != "libre":
        message += f"\n\nPrécision de l'utilisateur : {instruction}"
    if action == "libre":
        message += f"\n\nConsigne de l'utilisateur : {instruction}"
    message += f"\n\nFichier « {doc['nom']} » :\n<texte>\n{corps}\n</texte>"
    r = await executer(engine, f"lecteur-ia-{action}", message, notes_chat.CONSIGNE)
    final = r.pop("final")
    # `contenu` et `mtime_ns` : la version lue, que l'application (et l'annulation) comparent au disque (INV-NOTE-2).
    out = {"action": action, **r, "contenu": doc["contenu"], "mtime_ns": doc["mtime_ns"]}
    if r["erreur"]:
        return out
    prop = extraire(final)
    if not prop:
        return {**out, "erreur": langues.t("serveur.notes_ia.reponse_vide")}
    fin = "\n" if doc["contenu"].endswith("\n") else ""
    return {**out, "original": corps, "proposition": prop, "nouveau": header + prop + fin}
