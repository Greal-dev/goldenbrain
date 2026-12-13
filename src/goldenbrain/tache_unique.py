"""Développement en tâche unique : un projet (ou sous-projet) tient UNE tâche de développement et un journal.

Rôle : réglage hérité `developpement: tache-unique` d'un `contexte.md` (le conteneur le plus proche qui déclare
la clé l'emporte : c'est le périmètre) ; activation (tâche unique + note « Journal de développement » liée) ;
routage d'une nouvelle demande en ligne « à faire » de la tâche unique ; entrée datée du journal à chaque
livraison (ligne cochée de la tâche unique, déclaration `terminee` d'une tâche du périmètre).
Frontières : écrit les clés `developpement`, `developpement_accord`, `tache_unique` du `contexte.md`, le bloc des
lignes et les sections du corps de la tâche unique, la note du journal ; ne lance un tour que sur demande
explicite (`lancer`). La mutualisation des tâches existantes vit dans `mutualisation.py`.
Invariants portés : INV-UNIQUE-1, INV-VAULT-1 (édition ligne à ligne, corps seul), INV-EXEC-5 (activation =
geste humain, gardé par la route).
"""

from __future__ import annotations

import datetime as dt
import logging
import re

from . import arbre, fiches, langues, lignes, logbook_files, rangement
from .vault import Invalide, NonTrouve, aujourdhui, nettoyer_lien

log = logging.getLogger(__name__)

CLE = "developpement"
UNIQUE = "tache-unique"
MODES = ("normal", UNIQUE)
JOURNAL = "journal-de-developpement.md"  # nom de structure stable : ne dépend pas de la langue réglée
SECTION_DEMANDES = "Demandes"
SECTION_NOTES = "Notes liées"  # même section que le bouton « Lier… » d'une note (api_rapprochement)
DESCRIPTION_MAX = 2000


def _fm(vault, cid: str) -> dict:
    try:
        return vault._lire_meta(vault.racine / cid / vault.cfg.contexte)[0]
    except OSError:
        return {}


def contextes(vault, cid: str) -> list[tuple[str, dict]]:
    """(conteneur, frontmatter de son `contexte.md`), du conteneur vers la casquette (comme le dépôt)."""
    s = arbre.structure(vault, vault.index())
    sortie = []
    while cid is not None and cid in s.noeuds:
        n = s.noeuds[cid]
        if n.type == "conteneur":
            sortie.append((n.id, _fm(vault, n.id)))
        cid = n.parent
    return sortie


def perimetre(vault, cid: str | None) -> str | None:
    """INV-UNIQUE-1 : conteneur qui déclare `tache-unique` pour `cid` ; None si le plus proche déclare autre
    chose (valeur inconnue = normal, jamais présumée)."""
    for c, fm in contextes(vault, cid) if cid else ():
        if v := str(fm.get(CLE) or "").strip().casefold():
            return c if v == UNIQUE else None
    return None


def unique(vault, perim: str | None) -> str | None:
    """Tâche unique déclarée par le périmètre (`tache_unique:`), si elle existe encore dans l'index."""
    ident = nettoyer_lien(str(_fm(vault, perim).get("tache_unique") or "")) if perim else None
    return ident if ident and ident in vault.index()[0] else None


def chemin_journal(vault, perim: str):
    return vault.racine / perim / JOURNAL


def _premiere_phrase(texte) -> str:
    texte = " ".join(str(texte or "").split())
    return (re.split(r"(?<=[.!?])\s", texte, maxsplit=1)[0] if texte else "")[:300]


# --- réglage et activation -----------------------------------------------------------------------------------
def vue(moteur, conteneur: str) -> dict:
    vault = moteur.vault
    fm = _fm(vault, conteneur)
    mode = str(fm.get(CLE) or "").strip().casefold()
    perim = perimetre(vault, conteneur)
    u = unique(vault, perim)
    from . import mutualisation  # import tardif : mutualisation -> tache_unique
    return {"conteneur": conteneur, "mode": mode if mode in MODES else "", "accord": str(fm.get("developpement_accord") or ""),
            "perimetre": perim, "tache": u, "titre_tache": vault.tache(u).titre if u else "",
            "journal": f"{perim}/{JOURNAL}" if perim and chemin_journal(vault, perim).is_file() else "",
            "mutualisation": mutualisation.etat(moteur, perim) if perim and perim == conteneur else None}


def regler(moteur, conteneur: str, mode: str) -> dict:
    """Geste humain (INV-EXEC-5) : pose le mode ; `tache-unique` crée au besoin la tâche unique et son journal."""
    vault = moteur.vault
    if mode not in MODES:
        raise Invalide(langues.t("serveur.unique.mode_inconnu", mode=mode))
    if conteneur not in vault.index()[1]:
        raise NonTrouve(langues.t("serveur.vault.conteneur_inconnu", ident=conteneur))
    chemin = vault.racine / conteneur / vault.cfg.contexte
    if not chemin.is_file():
        raise NonTrouve(langues.t("serveur.validation_auto.contexte_absent", conteneur=conteneur))
    maj = {CLE: mode, "developpement_accord": f"posé depuis l'interface le {dt.date.today().isoformat()}"}
    if mode == UNIQUE:
        if not (u := unique(vault, conteneur)):
            nom = vault.conteneur(conteneur).titre
            u = moteur.creer(langues.t("serveur.unique.titre_tache", projet=nom),
                             langues.t("serveur.unique.description_tache"), conteneur)
            vault.modifier(u, {"genre": "developpement"})
            maj["tache_unique"] = u
        _assurer_journal(vault, conteneur, u)
    # INV-VAULT-1 : seules ces clés changent, le reste du frontmatter est intact.
    fiches.ecrire_atomique(chemin, fiches.modifier_cles(fiches.lire(chemin), maj))
    vault._index = None
    moteur.publier("arbre")
    return vue(moteur, conteneur)


def _assurer_journal(vault, perim: str, u: str) -> None:
    """Crée la note du journal si elle manque, puis la lie à la tâche unique (section « Notes liées »)."""
    chemin = chemin_journal(vault, perim)
    if not chemin.is_file():
        titre = langues.t("serveur.unique.titre_journal")
        fiches.ecrire_atomique(chemin, f"---\ntype: journal\nprojet: {fiches.valeur_yaml(vault.conteneur(perim).titre)}\n"
                                       f"created: {aujourdhui().isoformat()}\n---\n\n# {titre}\n")
    lien = f"[[{perim}/{JOURNAL[:-3]}]]"
    if lien not in fiches.lire(vault.tache(u).chemin):
        vault.consigner(u, SECTION_NOTES, f"- {lien}")


# --- journal --------------------------------------------------------------------------------------------------
def entree(titre: str, date: str, change: str = "", resultat: str = "", lien: str = "") -> str:
    """Entrée datée du journal (bloc Markdown) : titre, ce qui change, résultat ou essai, lien."""
    lignes_ = [f"### {date} — {fiches._une_ligne(titre)}"]
    for libelle, valeur in ((langues.t("serveur.unique.journal_change"), change),
                            (langues.t("serveur.unique.journal_resultat"), resultat),
                            (langues.t("serveur.unique.journal_lien"), lien)):
        if valeur := fiches._une_ligne(valeur or ""):
            lignes_.append(f"- {libelle} : {valeur}")
    return "\n".join(lignes_) + "\n"


def ajouter_entrees(vault, perim: str, entrees: list[str]) -> None:
    """Ajoute les entrées absentes en tête du journal, la plus récente en haut (une entrée déjà présente n'est pas
    répétée) ; l'en-tête qui précède la première entrée reste en place."""
    chemin = chemin_journal(vault, perim)
    if not chemin.is_file():
        return
    texte = fiches.lire(chemin)
    neuves = sorted((e for e in entrees if e not in texte), key=lambda e: e[4:14], reverse=True)  # « ### AAAA-MM-JJ »
    if neuves:
        base = texte if texte.endswith("\n") else texte + "\n"
        i = base.find("\n### ") + 1 or len(base)
        tete, suite = base[:i], base[i:]
        tete = tete if tete.endswith("\n\n") else tete + "\n"
        fiches.ecrire_atomique(chemin, tete + "\n".join(neuves) + ("\n" + suite if suite else ""))


def livree(moteur, ident: str, fiche: dict, terminee: bool) -> None:
    """INV-UNIQUE-1 : une tâche du périmètre déclarée terminée laisse une entrée au journal. Jamais bloquant."""
    if not terminee:
        return
    try:
        vault = moteur.vault
        t = vault.tache(ident)
        if not (perim := perimetre(vault, t.conteneur)):
            return
        titre = _premiere_phrase(fiche.get("fait")) if ident == unique(vault, perim) else t.titre
        ajouter_entrees(vault, perim, [entree(titre or t.titre, aujourdhui().isoformat(),
                                              _premiere_phrase(fiche.get("resultat") or fiche.get("fait")),
                                              str(fiche.get("essai") or ""), f"[[{t.chemin.stem}]]")])
    except Exception:  # le journal ne fait jamais échouer la fin d'un tour
        log.exception("journal de développement non tenu : %s", ident)


def ligne_livree(vault, ident: str, ligne: dict) -> None:
    """INV-UNIQUE-1 : une ligne cochée de la tâche unique laisse une entrée au journal."""
    try:
        perim = perimetre(vault, vault.tache(ident).conteneur)
        if perim and unique(vault, perim) == ident:
            ajouter_entrees(vault, perim, [entree(ligne["texte"], aujourdhui().isoformat(),
                                                  lien=ligne.get("lien") or f"[[{vault.tache(ident).chemin.stem}]]")])
    except Exception:
        log.exception("journal de développement non tenu : %s", ident)


def _deja_demandee(vault, u: str, titre: str, desc: str) -> int | None:
    """Rang de la ligne encore ouverte qui porte déjà cette demande à l'identique (titre et description)."""
    texte = logbook_files.read_with_log(vault.tache(u).chemin)  # demandes au journal
    if desc and not re.search(rf" — {re.escape(fiches._une_ligne(f'{titre} : {desc}'))}\r?$", texte, re.M):
        return None
    return next((i for i, x in enumerate(fiches.lire_lignes(texte)) if not x["fait"] and x["texte"] == titre), None)


# --- routage d'une nouvelle demande ---------------------------------------------------------------------------
def _tache_unique_visee(vault, c) -> str | None:
    """Tâche unique du périmètre où tombe la création, s'il y en a un."""
    try:
        cible = vault.tache(c.parent).conteneur if c.parent else (c.nouveau_groupe.dans if c.nouveau_groupe else c.conteneur)
    except NonTrouve:
        return None
    return unique(vault, perimetre(vault, cible))


def ecartee(vault, c) -> str:
    """INV-UNIQUE-1 : nature (« operation », « pilotage ») d'une création qui, sous un périmètre en tâche unique,
    reste une tâche ordinaire ; vide sinon. Indéterminée par elle-même, une sous-tâche suit sa mère."""
    if not _tache_unique_visee(vault, c):
        return ""
    texte = c.description or c.mission or ""
    if nature := rangement.non_technique(c.titre, texte, c.genre):
        return nature
    if not c.parent or rangement.valide(c.genre) or rangement.deduire(c.titre, texte):
        return ""
    mere = vault.tache(c.parent)
    if str(mere.fm.get("nature") or "") == "routine":
        return "operation"
    nature = rangement.nature_de(mere)
    return "" if nature == "developpement" else nature


def router(moteur, c, origine: str | None) -> dict | None:
    """INV-UNIQUE-1 : sous un périmètre en tâche unique, une création de développement ou de nature indéterminée
    devient une ligne « à faire » de la tâche unique (None : création ordinaire). Exceptions : opération et pilotage
    (`ecartee`), et la sous-tâche qu'un agent crée sous la tâche unique ou sa descendance (`orch deleguer`,
    branche propre), qui reste repliée sous elle dans l'arbre."""
    vault = moteur.vault
    u = _tache_unique_visee(vault, c)
    agent = bool(c.de or origine)
    if not u or ecartee(vault, c) or (agent and c.parent and c.parent in vault.descendance(u)):
        return None
    titre = " ".join(str(c.titre or "").split())
    desc = " ".join(str(c.description or "").split())[:DESCRIPTION_MAX]
    reponse = {"id": u, "titre": vault.tache(u).titre, "tache_unique": True}
    if (rang := _deja_demandee(vault, u, titre, desc)) is not None:  # livrée deux fois : ni ligne ni message de plus
        return reponse | {"ligne": rang, "doublon": True}
    liste = lignes.ajouter(vault, u, titre, "ia" if agent else "moi")
    if desc:
        vault.consigner(u, SECTION_DEMANDES, f"- {aujourdhui().isoformat()} — {titre} : {desc}")
    if vault.tache(u).statut in lignes.FERMEES:  # une demande nouvelle rouvre la tâche unique
        vault.poser_statut(u, "a-faire")
    moteur.publier("arbre")
    if c.lancer:
        moteur.soumettre(u, langues.t("serveur.unique.message_demande", titre=titre, description=c.mission or desc))
    return reponse | {"ligne": len(liste) - 1}
