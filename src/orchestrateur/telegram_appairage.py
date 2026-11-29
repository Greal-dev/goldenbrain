"""Commande Telegram `/appairer` : code d'appareil ouvert par le connecteur, envoyé en lien cliquable (INV-APPAIRAGE-2).

Rôle : depuis la discussion autorisée, ouvrir un code d'appairage d'appareil et l'y envoyer (lien à ouvrir sur l'appareil, bouton URL).
Frontières : aucune décision de liste blanche (le connecteur l'a déjà prise) ; le registre des appareils
garde le code (INV-DISTANT-5) ; le code n'entre dans aucun journal, fil ni tâche.
Invariants portés : INV-APPAIRAGE-2 (appelé par le seul tri du connecteur ; au plus 3 codes par 10 min).
"""

from __future__ import annotations

import time

from . import api_appareils, langues

APPAIRER = "/appairer"
APPAIRER_MAX = 3  # codes ouverts par Telegram sur APPAIRER_FENETRE_S
APPAIRER_FENETRE_S = 600


async def appairer(c, chat: str, texte: str, reponse_a: int | None) -> None:
    """`/appairer [nom]` : ouvre un code d'appareil (INV-DISTANT-5) et l'envoie dans la discussion autorisée.

    INV-APPAIRAGE-2 : appelé par le seul tri du connecteur, après la liste blanche et sur un message
    écrit par l'expéditeur (jamais un transfert) ; aucune route ni tâche ne l'atteint, et le code
    n'entre ni dans le fil de l'assistant ni dans un journal. Au plus APPAIRER_MAX codes par fenêtre.
    """
    from .telegram import ErreurTelegram, dans_un_fil  # import tardif : telegram importe ce module
    registre, t = c.appareils, time.time()
    base = api_appareils.adresse(c.config)
    if registre is None or not base or not c.config.distant.appareils:
        r = langues.t("serveur.telegram.appairer_inactif")
    elif len([x for x in c._appairages if t - x < APPAIRER_FENETRE_S]) >= APPAIRER_MAX:
        r = langues.t("serveur.telegram.appairer_limite")
        registre.noter("refus", "telegram", langues.t("serveur.telegram.appairer_limite")[:80], sauver=True)
    else:
        c._appairages = [x for x in c._appairages if t - x < APPAIRER_FENETRE_S] + [t]
        try:
            code = registre.ouvrir_code(texte[len(APPAIRER):].strip())
        except Exception as e:  # noqa: BLE001 — trop de codes ouverts : dit tel quel, sans code
            await c.envoyer(chat, str(e), c.tache_tri(), reponse_a)
            return
        registre.noter(langues.t("serveur.appareils.genre_ouverture_telegram"), "telegram", code["nom"], sauver=True)
        lien = f"{base}/appairer.html#{code['code']}"
        r = langues.t("serveur.telegram.appairer_lien", nom=code["nom"], minutes=code["valide_s"] // 60, lien=lien)
        params = {"chat_id": chat, "text": r, "link_preview_options": {"is_disabled": True}}  # pas d'aperçu : le lien ne sert qu'une fois
        bouton = {"inline_keyboard": [[{"text": langues.t("serveur.telegram.appairer_bouton"), "url": lien}]]}
        for extra in ({"reply_markup": bouton}, {}):  # Telegram refuse parfois l'URL d'un bouton (hors HTTPS) : le texte seul suffit
            try:
                await dans_un_fil(c.client().appel, "sendMessage", {**params, **extra})
                return  # envoi direct : la réponse à ce message n'est routée vers aucune tâche
            except ErreurTelegram:
                pass
        r = langues.t("serveur.telegram.appairer_echec")
    await c.envoyer(chat, r, c.tache_tri(), reponse_a)
