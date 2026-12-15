"""Miroir du fil « manager » vers Telegram : ce qui naît dans GoldenBrain est reproduit sur Telegram.

Rôle : file d'envoi bornée (message humain du volet préfixé « (depuis GoldenBrain) », réponse de l'assistant
que Telegram n'a pas reçue), vidée dès que le connecteur peut écrire ; découpe d'un texte au plafond de
Telegram (4096 caractères) ; au-delà de `EN_ATTENTE_MAX` messages ou de 24 h de coupure, un seul résumé.
Frontières : n'inscrit rien dans le fil (`manager.Fil`), seulement sur Telegram par `Connecteur.envoyer` ;
état (`sortants`, `perdus`) dans `<donnees>/etat/telegram.json` ; aucun envoi si aucune discussion n'est réglée.
Invariants portés : INV-MANAGER-2 (un journal, deux vues, aucune boucle, file bornée, réponse finale une fois), INV-TELEGRAM-1,
INV-TELEGRAM-2 (erreur masquée avant journal), INV-TELEGRAM-3 (choix tranché : clavier retiré, bouton inactif).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging

from . import langues, liens_taches, telegram_ops

log = logging.getLogger(__name__)
LIMITE = 4096  # plafond d'un message Telegram (sendMessage)
EN_ATTENTE_MAX = 20  # au-delà, la reprise n'envoie qu'un résumé (INV-MANAGER-2)
DELAI_MAX = dt.timedelta(hours=24)


def decouper(texte: str, limite: int = LIMITE) -> list[str]:
    """Morceaux ≤ `limite`, coupés de préférence à un paragraphe, puis à une ligne, puis à un espace."""
    morceaux = []
    while len(texte) > limite:
        coupe = max((texte.rfind(s, 0, limite) for s in ("\n\n", "\n", " ")), default=-1)
        coupe = coupe if coupe > limite // 2 else limite
        morceaux.append(texte[:coupe].rstrip())
        texte = texte[coupe:].lstrip()
    return [*morceaux, texte] if texte or not morceaux else morceaux


def depuis_volet(texte: str) -> str:
    return f"{langues.t('serveur.miroir.depuis_goldenbrain')} {texte}"


def reproduire(conn, texte: str) -> None:
    """Met `texte` en file vers Telegram. INV-MANAGER-2 : sans discussion réglée, rien n'est gardé ; la file
    garde au plus `EN_ATTENTE_MAX` textes, le surplus n'est que compté (`perdus`)."""
    if not conn.cfg.discussions:
        return
    file = conn.etat.setdefault("sortants", [])
    file.append({"texte": texte, "quand": dt.datetime.now().isoformat(timespec="seconds")})
    if len(file) > EN_ATTENTE_MAX:
        del file[0]
        conn.etat["perdus"] = int(conn.etat.get("perdus", 0)) + 1
    conn._sauver()
    if conn.cfg.actif:
        try:
            asyncio.get_running_loop().create_task(vider(conn))
        except RuntimeError:
            pass  # hors boucle : la boucle du connecteur videra la file à sa prochaine relève


async def vider(conn) -> int:
    """Envoie la file ; rend le nombre de messages Telegram envoyés. Une erreur laisse la file pour plus tard."""
    if not (conn.cfg.actif and conn.cfg.discussions and conn.etat.get("sortants")):
        return 0
    verrou = conn.__dict__.setdefault("verrou_miroir", asyncio.Lock())
    async with verrou:  # deux vidages simultanés enverraient deux fois
        file = conn.etat.get("sortants") or []
        if not file:
            return 0
        total = len(file) + int(conn.etat.get("perdus", 0))
        vieux = dt.datetime.now() - dt.datetime.fromisoformat(file[0]["quand"]) > DELAI_MAX
        chat, tri, envoyes = str(conn.cfg.discussions[0]), conn.tache_tri(), 0
        try:
            if total > len(file) or vieux:  # INV-MANAGER-2 : pas de rattrapage massif après une coupure
                await conn.envoyer(chat, langues.t("serveur.miroir.resume_coupure", n=total), tri)
                file.clear()
                conn.etat["perdus"] = 0
                envoyes = 1
            while file:
                await conn.envoyer(chat, file[0]["texte"], tri)  # une réponse à ce message revient à l'assistant
                file.pop(0)
                envoyes += 1
        except Exception as e:  # noqa: BLE001 — coupure : la file attend la relève suivante
            log.warning("Telegram : miroir en attente : %s", conn.erreur or type(e).__name__)
        conn._sauver()
        return envoyes


async def ecouter(conn) -> None:
    """Tour de l'assistant fini sans `orch telegram` : son dernier texte (blocs techniques retirés par le
    moteur, `tour_texte`) devient sa parole au fil et part sur Telegram. INV-MANAGER-2 : une seule fois —
    s'il a parlé pendant le tour (`conn.a_parle`, posé par `question` et `issue`), rien n'est ajouté."""
    q = conn.moteur.abonner()
    dernier = ""
    try:
        while True:
            ev = await q.get()
            if telegram_ops.is_ops(conn, ev.get("tache")):
                telegram_ops.relay(conn, ev)  # INV-OPS-3
                continue
            if not ev.get("tache") or ev.get("tache") != conn.etat.get("tache_tri"):
                continue
            if ev["type"] == "tour_debut":
                dernier, conn.a_parle = "", False
            elif ev["type"] == "tour_texte" and str(ev.get("texte") or "").strip():
                dernier = ev["texte"].strip()
            elif ev["type"] == "tour_fin":
                if dernier and not ev.get("erreur") and not conn.a_parle:
                    dernier = liens_taches.degrader(dernier, conn.moteur.vault)
                    conn.fil.ajouter("manager", dernier, "systeme")
                    reproduire(conn, dernier)
                dernier, conn.a_parle = "", False
    finally:
        conn.moteur.desabonner(q)


def retirer_clavier(conn, cle: str) -> None:
    """Choix tranché dans le volet : le clavier du même message Telegram tombe. Échec silencieux (message
    trop ancien, Telegram coupé) : le bouton y reste inactif de toute façon (INV-TELEGRAM-3)."""
    chat, _, message = cle.partition(":")
    if chat == "volet" or not message.isdecimal() or not conn.cfg.actif:
        return

    async def retirer():
        from .telegram import dans_un_fil  # import tardif : telegram importe ce module
        try:
            await dans_un_fil(conn.client().appel, "editMessageReplyMarkup",
                              {"chat_id": chat, "message_id": int(message), "reply_markup": {"inline_keyboard": []}}, 15)
        except Exception as e:  # noqa: BLE001 — sans conséquence : le choix est déjà tranché
            log.info("Telegram : clavier non retiré : %s", type(e).__name__)

    try:
        asyncio.get_running_loop().create_task(retirer())
    except RuntimeError:
        pass  # hors boucle : rien à retirer, le bouton Telegram reste inactif
