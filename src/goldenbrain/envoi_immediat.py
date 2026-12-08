"""« Envoyer maintenant » : interrompre le tour qui tourne et repartir aussitôt avec le message.

Rôle : réception du message humain (`POST /taches/{id}/messages`, option `maintenant`) ; sans
tour en cours, ou sans l'option, c'est l'envoi ordinaire (`Moteur.soumettre`).
Frontières : arrête par `Moteur.arreter` (jamais un second chemin d'arrêt), soumet par
`Moteur.soumettre` ; aucune écriture vault directe ; pas de HTTP hors de `recevoir`.
Invariants portés : INV-ENVOI-1 (interruption sur geste humain seulement, message jamais perdu,
file conservée derrière, même conversation), INV-EXEC-5, INV-NATIF-1, INV-SESSION-1, INV-REMOTE-1, INV-LECON-1
(message humain signalé à la leçon à chaud après sa mise en file).
"""

from __future__ import annotations

import asyncio
import logging

from . import api_executeurs, distant, executant, identite_agent, langues
from .vault import ErreurOrch, Invalide
from .verrou import Occupee

log = logging.getLogger(__name__)
DELAI_ARRET_S = 30  # au-delà, le message part dès que l'ancien tour aura rendu la main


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
    statut, interrompt = moteur.vault.tache(ident).statut, bool(c.maintenant) and ident in moteur.tours
    if not c.maintenant:
        etat = moteur.soumettre(ident, c.texte, c.de, c.sauts,  # INV-EXEC-11 : humain sans `de`
                                c.harnais, c.modele, humain=not c.de)
    # INV-ENVOI-1, INV-EXEC-5 : interrompre le travail d'un agent est un geste humain ; un agent reçoit 403.
    elif agent:
        raise Interdit(langues.t("serveur.envoi_immediat.humain_seul"))
    else:
        etat = await envoyer_maintenant(moteur, ident, c.texte, c.harnais, c.modele)
    if not agent and (lecons := getattr(moteur, "lecons", None)):  # INV-LECON-1 : après la mise en file, jamais avant
        try:
            lecons.message_humain(ident, c.texte, interrompt, statut)
        except Exception:  # noqa: BLE001 — une leçon manquée n'empêche jamais l'envoi
            log.exception("leçon à chaud de %s", ident)
    return {"etat_execution": etat}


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
