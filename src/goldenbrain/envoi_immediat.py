"""« Envoyer maintenant » : interrompre le tour qui tourne et repartir aussitôt avec le message.

Rôle : réception du message humain (`POST /taches/{id}/messages`, option `maintenant`) ; sans
tour en cours, ou sans l'option, c'est l'envoi ordinaire (`Moteur.soumettre`).
Frontières : arrête par `Moteur.arreter` (jamais un second chemin d'arrêt), soumet par
`Moteur.soumettre` ; aucune écriture vault directe ; pas de HTTP hors de `recevoir`.
Invariants portés : INV-ENVOI-1 (interruption sur geste humain seulement, message jamais perdu,
file conservée derrière, même conversation), INV-EXEC-5, INV-NATIF-1, INV-SESSION-1, INV-REMOTE-1, INV-LECON-1
(message humain signalé à la leçon à chaud après sa mise en file), INV-DIRE-1 (un message d'agent identique
à la même tâche dans la fenêtre `DUPLICATE_WINDOW_S` n'est livré qu'une fois : le client peut le renvoyer
après un délai, sans que la tâche le reçoive deux fois).
"""

from __future__ import annotations

import asyncio
import logging
import time

from . import api_executeurs, distant, executant, identite_agent, langues
from .vault import ErreurOrch, Invalide
from .verrou import Occupee

log = logging.getLogger(__name__)
DELAI_ARRET_S = 30  # au-delà, le message part dès que l'ancien tour aura rendu la main
DUPLICATE_WINDOW_S = 120  # INV-DIRE-1 : au-delà, un même message est une nouvelle livraison voulue


class Interdit(ErreurOrch):
    code = 403


async def recevoir(moteur, ident: str, c, request) -> dict:
    """Route des messages : envoi ordinaire, ou immédiat si `c.maintenant`."""
    c = identite_agent.signer(request, c)  # INV-IDENTITE-1
    agent = bool(c.de or request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE))
    if action := distant.commande(c.texte):  # INV-REMOTE-1 : commande du poste, jamais un message à l'agent
        if agent:
            raise Interdit(langues.t("serveur.distant.humain_seul"))
        return await moteur.natif.distants.traiter(ident, action)
    emetteur = c.de or request.headers.get("x-orch-tache") or ""
    key = (ident, emetteur, c.texte.strip()) if emetteur else None
    if key and _already_delivered(moteur, key):  # INV-DIRE-1 : le client a renvoyé un message déjà livré
        log.info("message de %s à %s ignoré : doublon d'un envoi récent", emetteur, ident)
        return {"etat_execution": moteur.etat_de(ident)}
    statut, interrompt = moteur.vault.tache(ident).statut, bool(c.maintenant) and ident in moteur.tours
    if not c.maintenant:
        etat = moteur.soumettre(ident, c.texte, c.de, c.sauts,  # INV-EXEC-11 : humain sans `de`
                                c.harnais, c.modele, humain=not c.de)
    # INV-ENVOI-1, INV-EXEC-5 : interrompre le travail d'un agent est un geste humain ; un agent reçoit 403.
    elif agent:
        raise Interdit(langues.t("serveur.envoi_immediat.humain_seul"))
    else:
        etat = await envoyer_maintenant(moteur, ident, c.texte, c.harnais, c.modele)
    if key:
        _remember(moteur, key)
    if not agent and (lecons := getattr(moteur, "lecons", None)):  # INV-LECON-1 : après la mise en file, jamais avant
        try:
            lecons.message_humain(ident, c.texte, interrompt, statut)
        except Exception:  # noqa: BLE001 — une leçon manquée n'empêche jamais l'envoi
            log.exception("leçon à chaud de %s", ident)
    return {"etat_execution": etat}


def _already_delivered(moteur, key: tuple[str, str, str]) -> bool:
    """INV-DIRE-1 : vrai si la clé (tâche, émetteur, texte) a été livrée dans la fenêtre."""
    recent = _recent(moteur)
    now = time.monotonic()
    for k in [k for k, t in recent.items() if now - t > DUPLICATE_WINDOW_S]:
        del recent[k]  # purge : la mémoire reste bornée aux envois de la fenêtre
    return key in recent


def _remember(moteur, key: tuple[str, str, str]) -> None:
    _recent(moteur)[key] = time.monotonic()


def _recent(moteur) -> dict:
    if not hasattr(moteur, "recent_sends"):
        moteur.recent_sends = {}
    return moteur.recent_sends


async def envoyer_maintenant(moteur, ident: str, texte: str, harnais: str | None = None,
                             modele: str | None = None) -> str:
    executant.exiger_ia(moteur.vault.tache(ident))  # refus AVANT l'arrêt : rien n'est coupé pour rien
    if not texte or not texte.strip():
        raise Invalide(langues.t("serveur.moteur.message_vide"))
    if moteur.natif.ouvert(ident):  # INV-NATIF-1 : l'utilisateur tient la conversation au terminal
        raise Occupee(moteur.occupation(ident))
    if ident not in moteur.tours:  # aucun tour : « Envoyer maintenant » ≡ « Envoyer »
        return moteur.soumettre(ident, texte, harnais=harnais, modele=modele, humain=True)
    suite = list(moteur.files[ident])  # INV-ENVOI-1 : `arreter` vide la file ; elle repart derrière
    boucle = moteur.boucles.get(ident)
    try:
        await moteur.arreter(ident)  # même chemin que « Arrêter » : arbre de processus tué
    except Exception as e:  # arrêt en échec : le message part quand même, jamais perdu
        log.warning("envoi immédiat : arrêt de %s en échec : %s", ident, e)
    if boucle and not boucle.done():
        await asyncio.wait({boucle}, timeout=DELAI_ARRET_S)
    texte = langues.t("serveur.envoi_immediat.mention") + "\n" + texte
    etat = moteur.soumettre(ident, texte, harnais=harnais, modele=modele, humain=True)
    moteur.files[ident].extend(suite)
    moteur._sauver_actifs()  # INV-EXEC-9 : la file restaurée survit à un redémarrage
    moteur.interrompus.pop(ident, None)  # le tour qui suit tient lieu de « Relancer »
    if boucle and not boucle.done():  # ancien tour pas encore rendu : relayer dès sa fin
        asyncio.get_running_loop().create_task(_apres(moteur, ident, boucle))
    return etat


async def _apres(moteur, ident: str, boucle: asyncio.Task) -> None:
    await asyncio.wait({boucle})
    moteur.interrompus.pop(ident, None)
    if moteur.files[ident]:
        moteur.etats[ident] = "en_file"  # l'ancienne boucle a laissé « interrompu » en sortant
        moteur._lancer_boucle(ident)
