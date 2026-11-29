"""Appairage d'un appareil confirmé depuis Telegram, loin du poste (INV-APPAIRAGE-2).

Rôle : `/appairer` rend le lien de la page d'appairage, sans code ; le téléphone y demande l'accès ; la
demande part à la discussion autorisée avec deux boutons, Autoriser et Refuser ; le bouton tranche.
Frontières : aucune décision de liste blanche des messages (le connecteur l'a déjà prise) ; le registre des
appareils garde la demande et son secret (empreinte seule) ; ni code ni secret n'entre jamais dans un
message Telegram, un journal, un fil ou une tâche.
Invariants portés : INV-APPAIRAGE-2, INV-TELEGRAM-3 (un bouton de discussion autorisée, une seule fois).
"""

from __future__ import annotations

from . import api_appareils, langues
from .vault import Conflit, Invalide, NonTrouve

APPAIRER = "/appairer"
PREFIXE = "appareil:"  # `callback_data` des boutons d'une demande : appareil:oui:<id> ou appareil:non:<id>


async def _dire(c, chat: str, texte: str, **params):
    from .telegram import dans_un_fil  # import tardif : telegram importe ce module
    return await dans_un_fil(c.client().appel, "sendMessage", {"chat_id": chat, "text": texte, **params})


async def appairer(c, chat: str, texte: str, reponse_a: int | None) -> None:
    """`/appairer` : le lien de la page d'appairage, sans code ; rien n'est routé vers l'assistant ni une tâche."""
    base = api_appareils.adresse(c.config)
    if c.appareils is None or not base or not c.config.distant.appareils:
        r = langues.t("serveur.telegram.appairer_inactif")
    else:
        r = langues.t("serveur.telegram.appairer_lien", lien=f"{base}/appairer.html")
    await _dire(c, chat, r, **({"reply_to_message_id": reponse_a} if reponse_a else {}))


async def demander(c, registre, nom: str, ip: str) -> tuple[dict, str]:
    """Ouvre la demande d'accès d'un téléphone et l'envoie, sans secret, à la discussion autorisée.

    Le message ne porte que le nom choisi, l'adresse vue par le serveur (à comparer avec celle que montre
    le téléphone) et la durée. Sans Telegram relié ni accès distant ouvert : refus, aucune demande.
    """
    from .telegram import ErreurTelegram
    if c is None or not (c.cfg.actif and c.cfg.discussions) or not c.jeton()[0]:
        raise Conflit(langues.t("serveur.api_appareils.telegram_absent"))
    if not c.config.distant.appareils or not api_appareils.adresse(c.config):
        raise Conflit(langues.t("serveur.api_appareils.acces_non_ouvert"))
    d, secret = registre.demander(nom, ip)
    chat = str(c.cfg.discussions[0])
    clavier = {"inline_keyboard": [[
        {"text": langues.t("serveur.telegram.autoriser"), "callback_data": f"{PREFIXE}oui:{d['id']}"},
        {"text": langues.t("serveur.telegram.refuser"), "callback_data": f"{PREFIXE}non:{d['id']}"}]]}
    texte = langues.t("serveur.telegram.demande_acces", nom=d["nom"], ip=d["ip"],
                      minutes=round((d["fin"] - registre.horloge()) / 60))
    try:
        r = await _dire(c, chat, texte, reply_markup=clavier)
        d["message"] = f"{chat}:{r['message_id']}"
    except (ErreurTelegram, Invalide, KeyError, TypeError) as e:
        registre.abandonner(secret)  # sans message, nul bouton ne la trancherait : elle ne garde pas son créneau
        raise Conflit(langues.t("serveur.api_appareils.telegram_absent")) from e
    return d, secret


async def trancher(c, chat: str, message_id, data: str) -> str:
    """Bouton Autoriser ou Refuser d'une demande ; rend le texte du toast. Le message garde la décision, sans boutons."""
    from .telegram import ErreurTelegram, dans_un_fil
    _, accord, ident = (data.split(":", 2) + ["", ""])[:3]
    if c.appareils is None or chat not in {str(d) for d in c.cfg.discussions} or accord not in ("oui", "non"):
        return langues.t("serveur.telegram.compte_rendu_inactif")  # INV-TELEGRAM-3 : hors liste blanche, rien
    try:
        d = c.appareils.trancher(ident, accord == "oui", f"{chat}:{message_id}")
    except NonTrouve as e:
        return str(e)
    if d["accord"]:
        texte = langues.t("serveur.telegram.acces_autorise", nom=d["nom"], ip=d["ip"])
    else:
        texte = langues.t("serveur.telegram.acces_refuse", nom=d["nom"], ip=d["ip"])
    try:
        await dans_un_fil(c.client().appel, "editMessageText", {"chat_id": chat, "message_id": message_id, "text": texte})
    except ErreurTelegram:
        pass  # l'édition est un confort : la décision est déjà prise et journalisée
    return texte
