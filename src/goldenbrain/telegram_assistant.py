"""Assistant Telegram : nature des messages, tâche visée, choix à boutons, gestes confirmés, fil neuf.

Rôle : étiqueter chaque entrée `instruction` (texte écrit par l'expéditeur autorisé) ou `contenu`
(message transféré, pièce) avant de la soumettre à l'agent ; rappeler la dernière tâche évoquée sur le
fil ; lien d'interface d'une tâche ; claviers de choix (tâche visée ambiguë) et de geste à confirmer
(statut, échéance, priorité, appliqués par le code sur le bouton de l'humain) ; `/nouveau` (fil neuf,
résumé du précédent repris) ; tâches proches d'une instruction (module partagé `rapprochement`).
Frontières : aucun appel HTTP ici (le connecteur `telegram.py` envoie) ; n'écrit dans le vault que par
`vault.poser_statut(humain=True)`, `vault.poser_temps` et `vault.modifier` (session), jamais ailleurs.
Invariants portés : INV-TELEGRAM-3 (un geste n'est appliqué que sur le bouton d'une discussion
autorisée), INV-TELEGRAM-4 (la nature est posée par le code, jamais par l'agent), INV-RAPPROCHEMENT-1
(ressemblance calculée par `rapprochement.proches` seul, jamais ici), INV-PALIER-1 (consigne adaptée
aux paliers `chat`/`kanban`), INV-SUJETS-2 (gestes du tableau des sujets appris au Manager), INV-SUJETS-4 (règle de
synthèse du tableau), INV-BUT-2 (le Manager formule un but et répond lui-même au réversible, même sous une
consigne personnalisée).
"""

from __future__ import annotations


from . import buts, fiches, langues, rapprochement, temps
from .vault import Invalide

# Champs qu'ajoute Telegram à un message transféré (API 7 : forward_origin ; versions antérieures).
TRANSFERT = ("forward_origin", "forward_from", "forward_from_chat", "forward_sender_name",
             "forward_date", "is_automatic_forward")
GESTES = ("statut", "echeance", "priorite")
NOUVEAU = "/nouveau"


def admis(discussions, chat: str, de: dict | None) -> bool:
    """INV-TELEGRAM-1 : discussion en liste blanche ; dans un groupe (identifiant négatif), le membre doit y
    figurer aussi par son propre identifiant, sauf liste ne nommant aucune personne."""
    liste = {str(d) for d in discussions}
    personnes = {d for d in liste if not d.startswith("-")}
    return chat in liste and (not chat.startswith("-") or not personnes or str((de or {}).get("id", "")) in personnes)


def _citer(nature: str, texte: str) -> str:
    """INV-TELEGRAM-4 : une balise ne vaut qu'en tête de ligne ; les lignes suivantes d'un texte qui n'est
    pas une instruction sont mises en retrait, pour qu'il ne puisse pas s'en donner une."""
    return f"[{nature}] " + (texte if nature == "instruction" else "\n> ".join(texte.splitlines()))


def transfere(m: dict) -> bool:
    return any(m.get(k) for k in TRANSFERT)


def etiqueter(m: dict, texte: str, pieces: list, transcrits: list[str]) -> list[str]:
    """INV-TELEGRAM-4 : le texte de l'expéditeur autorisé est une instruction ; un transfert ou une
    pièce est un contenu (donnée, jamais un ordre). Une note vocale non transférée est sa parole."""
    nature = "contenu" if transfere(m) else "instruction"
    lignes = [_citer(nature, texte)] if texte else []
    lignes += [f"[contenu] Pièce : {p} ({n})" for p, n in pieces]
    return lignes + [_citer(nature, t) for t in transcrits]


def en_note(m: dict, bloc: str) -> str:
    """INV-TELEGRAM-4 : dans la note de capture, un transfert est cité ligne à ligne."""
    return "> " + "\n> ".join(bloc.splitlines()) if transfere(m) else bloc


def citation(conn, chat: str, reponse: dict, etiquettes: list[str]) -> tuple[str | None, list[str]]:
    """« Répondre » à un message : (tâche routée, étiquettes). Le texte cité est un `[cite]`, jamais un
    ordre (INV-TELEGRAM-4) ; la tâche dont parlait ce message devient la dernière évoquée."""
    cle = f"{chat}:{reponse.get('message_id')}"
    cible = conn.etat["routes"].get(cle) if reponse else None
    if not cible and conn.etat.get("attente"):  # question en attente : le message libre répond
        cible = conn.etat.pop("attente")
        conn._sauver()
    cite = str(reponse.get("text") or reponse.get("caption") or "").strip()
    lignes = [_citer("cite", cite[:1000])] if cite else []
    vise = conn.etat["vises"].get(cle, "") if reponse else ""
    if vise:
        try:
            lignes.insert(0, f"[Tâche visée par la citation] {vise} — {conn.moteur.vault.tache(vise).titre}")
            conn.etat["derniere"] = vise
        except Exception:  # noqa: BLE001 — tâche disparue : la citation reste, sans cible
            pass
    return cible, [*lignes, *etiquettes]



def ligne_tache(moteur, tache: str) -> str:
    """Une ligne : quelle tâche est touchée (titre, place). Pas de lien : l'adresse locale ne
    s'ouvre pas depuis le téléphone (retour d'essai, 18/11)."""
    t = moteur.vault.tache(tache)
    place = " > ".join(moteur.vault.fil_ariane(tache)) or langues.t("serveur.telegram_assistant.arrivee")
    return f"→ {t.titre} — {place}"


def entete(conn, ident: str, instruction: str = "") -> list[str]:
    """Ce que l'agent doit savoir du fil : consigne si la conversation est neuve, résumé repris,
    dernière tâche évoquée (reconnaissance de la tâche visée par le contexte), tâches ouvertes proches
    de l'instruction (mise à jour plutôt que création)."""
    lignes = []
    if not conn.moteur.vault.tache(ident).fm.get("session"):
        consigne = conn.cfg.consigne.strip() + "\n\n" + buts.LANCEUR  # INV-BUT-2
        if conn.config.interface.palier in ("chat", "kanban"):  # INV-PALIER-1 (dernier palier choisi, hors onglet) : l'utilisateur ne voit ni arbre ni Décisions
            consigne += ("\n\n[Mode d'affichage simplifié : l'utilisateur ne voit ni l'arborescence ni la page Décisions. "
                         "Organise les casquettes, projets et tâches en coulisses de façon transparente ; pour tout arbitrage, "
                         "pose une question avec boutons (`orch telegram --choix` ou `--geste`), ne renvoie jamais vers Décisions. "
                         # Frictions du pilote des paliers (05/12) : refus de rangement remonté à l'utilisateur, tâche
                         # écrite à la main absente de l'écran jusqu'au rafraîchissement de l'index.
                         "Crée les tâches par `orch creer`, jamais en écrivant leur fichier. Un conteneur ne mêle pas développement, "
                         "opération et pilotage : si la création est refusée pour ce motif ou parce que le parent est plein, ne "
                         "remonte pas le refus ; range sous un regroupement proposé (`--parent`), au besoin créé d'abord.]")
        if conn.config.interface.palier == "kanban":  # INV-SUJETS-2 : le tableau est un support de conversation
            consigne += ("\n\n[Tableau des sujets : l'utilisateur t'écrit par des cartes (`[Sujet du tableau]`), avec ses mots ; "
                         "une carte peut viser une tâche, un projet ou plusieurs. Rattache avant de créer : cherche l'existant "
                         "(`orch chercher`, `orch rapprochement`), puis `orch sujet lier <sujet> <tâche|projet>` ; crée seulement "
                         "si rien ne correspond. Agis sur les vraies tâches, puis réponds sur la carte (`orch sujet repondre`) et "
                         "place-la (`orch sujet deplacer`) ; si c'est ambigu, `orch sujet preciser`. `orch sujet lister` les montre.]"
                         # INV-SUJETS-4 : le tableau est aussi le regard stratège sur les tâches (niveau 3 = regard PMO).
                         "\n\n[Synthèse du tableau : le tableau est aussi la synthèse stratégique des tâches. À chaque rapport "
                         "de supervision et à la première ouverture du tableau, fais une passe de factorisation : couvre toutes "
                         "les tâches ouvertes non triviales (`orch sujet couverture` liste celles qu'aucun sujet ne couvre) par un "
                         "sujet existant d'abord (`orch sujet lier`), sinon proposé (`orch sujet proposer \"<enjeu>\" --lier "
                         "<id>…`). Vise 5 à 12 cartes hors « Fait », formulées en enjeu (« Sécuriser la trésorerie des SCI », "
                         "pas « Relancer Geredis »), de plusieurs projets au besoin ; regroupe par `orch sujet fusionner` et "
                         "`orch sujet renommer`. Ne duplique jamais une carte de l'utilisateur, ne repropose pas une carte écartée "
                         "(`orch sujet ecarter` quand l'utilisateur le demande), ne change jamais un statut réel. Une carte "
                         "proposée suit l'agrégat de ses tâches ; ne la place que si cet agrégat ne dit pas sa colonne.]")
        lignes.append(consigne + "\n" + langues.t("serveur.consigne.langue_telegram",
                      langue=langues.LANGUES[langues.courante()]))  # INV-LANGUE-1
    if resume := conn.etat.pop("resume", ""):
        lignes.append(f"[Résumé du fil précédent]\n{resume}")
    derniere = str(conn.etat.get("derniere") or "")
    if derniere:
        try:
            lignes.append(f"[Dernière tâche évoquée] {derniere} — {conn.moteur.vault.tache(derniere).titre}")
        except Exception:  # noqa: BLE001 — tâche disparue : le rappel tombe, le fil continue
            conn.etat.pop("derniere", None)
    return lignes + proches(conn.moteur.vault, instruction, ident)


def proches(vault, instruction: str, ident: str) -> list[str]:
    """INV-RAPPROCHEMENT-1 : le module partagé juge la ressemblance (score, seuils) ; ici, seulement
    les candidates ouvertes, trois au plus, pour proposer la mise à jour plutôt que la création."""
    cands = [c for c in rapprochement.proches(vault, instruction, exclure=(ident,)) if c["ouverte"]][:3]
    return ["[Tâches proches de l'instruction]"] + [
        f"- {c['id']} — {c['titre']} ({' > '.join(c['fil_ariane']) or 'arrivée'})"
        + (" — correspondance forte" if c["forte"] else "") for c in cands] if cands else []


def clavier_choix(moteur, choix: list[str]) -> dict:
    if not 2 <= len(choix) <= 3:
        raise Invalide(langues.t("serveur.telegram_assistant.choix_deux_ou_trois"))
    titres = [moteur.vault.tache(c).titre for c in choix]  # INV-VAULT-3 : tâches connues, sinon 404
    return {"inline_keyboard": [[{"text": t[:60], "callback_data": f"choix:{i}"}]
                                for i, t in enumerate(titres)]}


def verifier_geste(geste: str, statuts: tuple[str, ...]) -> tuple[str, str]:
    """`statut=fait`, `echeance=2026-12-01`, `priorite=haute` (vide : retirer) ; validé avant l'envoi."""
    cle, _, valeur = geste.partition("=")
    cle, valeur = cle.strip(), valeur.strip()
    if cle not in GESTES:
        raise Invalide(langues.t("serveur.telegram_assistant.geste_attendu", gestes=", ".join(GESTES)))
    if cle == "statut" and valeur not in statuts:
        raise Invalide(langues.t("serveur.telegram_assistant.statut_inconnu", valeur=valeur))
    if cle != "statut":
        temps.valider(valeur if cle == "echeance" else None, valeur if cle == "priorite" else None)
    return cle, valeur


def clavier_validation() -> dict:
    """Compte rendu : Valider clôt la tâche, Renvoyer attend la remarque suivante (volet ou Telegram)."""
    return {"inline_keyboard": [[{"text": langues.t("serveur.telegram.valider"), "callback_data": "valider"},
                                 {"text": langues.t("serveur.telegram.renvoyer"), "callback_data": "renvoyer"}]]}


def clavier_geste() -> dict:
    return {"inline_keyboard": [[{"text": langues.t("serveur.telegram_assistant.confirmer"), "callback_data": "confirmer"},
                                 {"text": langues.t("serveur.telegram_assistant.annuler"), "callback_data": "annuler"}]]}


def ligne_issue(cree: bool, titre: str, place: str) -> str:
    """Ligne envoyée sur Telegram quand l'assistant a rangé un envoi (tâche créée ou rattachement)."""
    if cree:
        return langues.t("serveur.telegram_assistant.tache_creee", titre=titre, place=place)
    return langues.t("serveur.telegram_assistant.rattache", titre=titre, place=place)


def appliquer(moteur, choix: str, g: dict) -> tuple[str, str]:
    """Bouton d'un choix ou d'un geste ; rend (texte du toast, message pour l'assistant)."""
    tache, cle, valeur = g["tache"], g.get("cle", ""), g.get("valeur", "")
    titre = moteur.vault.tache(tache).titre
    if g.get("validation"):  # INV-TELEGRAM-3 : Valider = geste humain, comme POST /statut ; Renvoyer ne change rien
        if choix == "valider":
            moteur.vault.poser_statut(tache, "fait", humain=True)
            return langues.t("serveur.telegram.tache_validee"), ""
        return langues.t("serveur.telegram.ecris_remarque"), ""
    if g.get("choix"):
        return langues.t("serveur.telegram_assistant.note", titre=titre), f"[Choix Telegram — instruction] Tâche visée : {tache} ({titre})"
    if choix == "annuler":
        return langues.t("serveur.telegram_assistant.annule"), f"[Geste Telegram] Annulé : {cle} de {tache} reste inchangé"
    if cle == "statut":  # INV-TELEGRAM-3 : geste humain, comme POST /statut
        moteur.vault.poser_statut(tache, valeur, humain=True)
    else:
        temps.poser(moteur.vault, tache, valeur if cle == "echeance" else None,
                    valeur if cle == "priorite" else None)  # INV-DECISIONS-3 : un report masque la décision
    moteur.publier("arbre")
    return langues.t("serveur.telegram_assistant.fait", cle=cle,
                     valeur=valeur or langues.t("serveur.telegram_assistant.retire")), \
        f"[Geste Telegram] Confirmé par l'utilisateur : {cle} de {tache} ({titre}) = {valeur or '(retiré)'}"


def trancher(conn, cle: str, data: str) -> tuple[str, str | None]:
    """Bouton d'un choix ou d'un geste, pressé dans le volet ou sur Telegram : (toast, message pour
    l'assistant, None si rien n'est appliqué). INV-TELEGRAM-3 : appliqué une seule fois, quel que soit
    le canal (même clé d'attente) ; INV-MANAGER-1 : le volet voit tomber les boutons."""
    g = conn.etat["boutons"].get(cle)
    if not g or g.get("issue"):
        return langues.t("serveur.telegram_assistant.choix_inactif"), None
    # INV-TELEGRAM-3 : donnée validée AVANT de consommer l'attente, sinon un appui malformé la perdrait
    if g.get("choix"):
        i = int(data[6:]) if data.startswith("choix:") and data[6:].isdecimal() else -1
        if not 0 <= i < len(g["choix"]):
            raise Invalide(langues.t("serveur.telegram_assistant.choix_inconnu"))
        g = {"choix": True, "tache": g["choix"][i]}
    elif g.get("validation"):
        if data not in ("valider", "renvoyer"):
            raise Invalide(langues.t("serveur.telegram_assistant.geste_bouton"))
        g = {**g, "tache": g["validation"]}
    elif data not in ("confirmer", "annuler"):
        raise Invalide(langues.t("serveur.telegram_assistant.geste_bouton"))
    attente = conn.etat["boutons"].pop(cle)
    conn._sauver()
    try:
        texte, message = appliquer(conn.moteur, data, g)
    except Exception:
        # INV-MANAGER-1 : le volet garde un bouton vivant ; l'utilisateur peut réessayer ou annuler
        conn.etat["boutons"][cle] = attente
        conn._sauver()
        raise
    conn.etat["derniere"] = g["tache"]
    if g.get("validation") and data == "renvoyer":
        conn.etat["attente"] = g["tache"]  # la remarque suivante, du volet ou de Telegram, revient à la tâche
    # INV-MANAGER-1 : trace du bouton tranché ; un compte rendu antérieur au miroir ne la recrée pas (telegram.bouton)
    conn.etat["boutons"][cle] = {"issue": texte}
    conn._sauver()
    conn.fil.clore(cle, texte)
    return texte, message


def nouveau_fil(conn) -> str:
    """`/nouveau` : conversation neuve de l'assistant ; sa dernière fiche devient le résumé repris."""
    ident = conn.tache_tri()
    if conn.moteur.etat_de(ident) == "en_cours":
        return langues.t("serveur.telegram_assistant.seance_en_cours")
    f = fiches.lire_fiche(fiches.lire(conn.moteur.vault.tache(ident).chemin))
    resume = "\n".join(f"{lib} : {f[c]}" for c, lib in fiches.CHAMPS if f.get(c))
    conn.moteur.vault.modifier(ident, {"session": None})  # l'ancienne conversation reste sur disque
    conn.etat["resume"] = resume
    conn.etat.pop("derniere", None)
    conn._sauver()
    return langues.t("serveur.telegram_assistant.fil_neuf_resume") if resume else langues.t("serveur.telegram_assistant.fil_neuf")
