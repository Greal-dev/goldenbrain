"""Préférences apprises des corrections : une section du profil de travail, injectée en tête de la mission.

Rôle : repérer ce que l'utilisateur répète — une même correction faite sur deux tâches distinctes (`lecons.py`), une
même réponse à une même question, trois fois (`noter_reponse`) —, en tirer UNE proposition par jour, que l'utilisateur
approuve (en la corrigeant s'il veut), rejette ou efface une à une ; les préférences approuvées vivent dans un bloc du
profil (`<vault>/_meta/goldenbrain/profil-travail.md`) et s'ajoutent, ~40 lignes au plus, à la consigne de chaque tour.
Persistance : `<donnees>/etat/preferences.json` (réponses notées, proposition du jour, rejets) ; le bloc approuvé est
la seule source des préférences actives (l'éditer à la main, c'est les changer).
Frontières : calcul déterministe, aucun tour d'agent, aucun statut posé, rien dans le dépôt (INV-PUB-1) ; la garde est
dans `preferences_garde` ; l'observation suit la pause `[supervision] observer` et l'incognito (`observer: non`).
Invariants portés : INV-PREFERENCES-1 (une proposition par jour, approuvée une à une, rejet retenu, effacement effectif),
INV-PREFERENCES-2 (jamais de droit d'agir seul : irréversible, argent, tiers, publication, feux verts, liberté des agents),
INV-PREFERENCES-3 (injection bornée, après approbation seulement, observation et incognito respectés).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re

from . import decisions, fiches, langues, preferences_garde, profil_travail
from .recherche import normaliser
from .vault import Conflit, Invalide

log = logging.getLogger(__name__)
DEBUT = "<!-- goldenbrain:preferences:debut -->"
FIN = "<!-- goldenbrain:preferences:fin -->"
MAX_LIGNES = 40          # lignes injectées au plus, en-tête comprise (INV-PREFERENCES-3)
MAX_LONGUEUR = 300       # caractères d'une préférence
GARDE_REPONSES = 300     # réponses humaines gardées dans l'état
SEUIL_LECONS = 2         # tâches distinctes portant la même correction
SEUIL_DECISIONS = 3      # réponses identiques à une même question
SIMILAIRE = {"lecon": 0.4, "decision": 0.5}  # recouvrement des mots significatifs (≥ 4 lettres) pour dire « la même »
EXTRAIT = 200


def _etat(moteur):
    return moteur.config.donnees / "etat" / "preferences.json"


def _lire_etat(moteur) -> dict:
    try:
        brut = json.loads(_etat(moteur).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        brut = {}
    brut = brut if isinstance(brut, dict) else {}
    return {"reponses": [r for r in brut.get("reponses") or [] if isinstance(r, dict)],
            "proposee": brut.get("proposee") if isinstance(brut.get("proposee"), dict) else None,
            "jour": str(brut.get("jour") or ""), "rejetees": [str(x) for x in brut.get("rejetees") or []]}


def _ecrire_etat(moteur, etat: dict) -> None:
    _etat(moteur).parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(_etat(moteur), json.dumps(etat, ensure_ascii=False, indent=1))


def _mots(texte: str) -> set[str]:
    return {m for m in re.findall(r"[a-z0-9]{4,}", normaliser(texte or ""))}


def _proche(a: str, b: str, seuil: float) -> bool:
    x, y = _mots(a), _mots(b)
    return bool(x and y) and len(x & y) / len(x | y) >= seuil


def _ligne(texte: str) -> str:
    return " ".join((texte or "").split())[:MAX_LONGUEUR]


# --- préférences actives : le bloc du profil -----------------------------------------------------
def actives(moteur) -> list[str]:
    cible = profil_travail.chemin(moteur)
    corps = profil_travail.extraire(fiches.lire(cible), DEBUT, FIN) if cible.is_file() else []
    return [m.group(1).strip() for x in corps if (m := re.match(r"^\s*[-*]\s+(.+)$", x))]


def _poser(moteur, liste: list[str], jour: dt.date) -> None:
    bloc = [DEBUT, f"## {langues.t('serveur.preferences.titre')}", "", *(f"- {x}" for x in liste), FIN]
    cible = profil_travail.chemin(moteur)
    cible.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(cible, profil_travail.integrer(fiches.lire(cible) if cible.is_file() else "", "\n".join(bloc), jour,
                                                           DEBUT, FIN))


def consigne(moteur) -> str:
    """INV-PREFERENCES-3 : le texte ajouté à la consigne d'un tour ; « » sans préférence. Une préférence que la garde
    refuse (écrite à la main dans le profil) n'est jamais injectée (INV-PREFERENCES-2)."""
    try:
        liste = [x for x in actives(moteur) if preferences_garde.permise(x)][:MAX_LIGNES - 3]
    except OSError:
        return ""
    if not liste:
        return ""
    return "\n\n" + "\n".join([langues.t("serveur.preferences.consigne"), *(f"- {_ligne(x)}" for x in liste),
                               langues.t("serveur.preferences.consigne_fin")])


# --- observation ---------------------------------------------------------------------------------
def observe(moteur, t) -> bool:
    """INV-PREFERENCES-3 : rien n'est retenu en pause d'observation ni d'une tâche incognito."""
    return bool(moteur.config.supervision.observer) and not profil_travail.incognito(t)


def noter_reponse(moteur, ident: str, texte: str, humain: bool) -> None:
    """Appelé à chaque envoi (`Moteur.soumettre`) : la réponse humaine à une décision en attente est gardée avec sa question.
    Jamais d'erreur : un échec d'observation ne retarde pas l'envoi."""
    try:
        t = moteur.vault.tache(ident)
        if not humain or t.statut != moteur.vault.retour or not observe(moteur, t):
            return
        question, reponse = decisions.question_de(t)[0], " ".join((texte or "").split())[:EXTRAIT]
        if not question or not reponse:
            return
        etat = _lire_etat(moteur)
        etat["reponses"] = [*etat["reponses"], {"tache": ident, "date": dt.date.today().isoformat(), "question": question,
                                                "reponse": reponse}][-GARDE_REPONSES:]
        _ecrire_etat(moteur, etat)
    except Exception:  # noqa: BLE001 — INV-PREFERENCES-3 : l'observation ne bloque jamais un envoi
        log.warning("réponse non retenue pour les préférences", exc_info=True)


def _candidats_lecons(moteur) -> list[dict]:
    pris = []
    for ident, r in getattr(getattr(moteur, "lecons", None), "faites", {}).items():
        texte = _ligne(r.get("texte") or "")
        try:
            if not texte or not observe(moteur, moteur.vault.tache(ident)):
                continue
        except Exception:  # noqa: BLE001 — tâche disparue : la leçon ne compte plus
            continue
        pris.append({"tache": ident, "date": str(r.get("date") or ""), "texte": texte})
    groupes: list[list[dict]] = []
    for x in sorted(pris, key=lambda x: x["date"]):
        for g in groupes:
            if _proche(g[0]["texte"], x["texte"], SIMILAIRE["lecon"]):
                g.append(x)
                break
        else:
            groupes.append([x])
    return [{"source": "lecons", "n": len(g), "texte": g[-1]["texte"], "date": g[-1]["date"], "taches": [x["tache"] for x in g]}
            for g in groupes if len({x["tache"] for x in g}) >= SEUIL_LECONS]


def _candidats_decisions(reponses: list[dict]) -> list[dict]:
    groupes: list[list[dict]] = []
    for x in reponses:
        for g in groupes:
            if _proche(g[0]["question"], x["question"], SIMILAIRE["decision"]) and \
                    normaliser(g[0]["reponse"]).strip(" .!") == normaliser(x["reponse"]).strip(" .!"):
                g.append(x)
                break
        else:
            groupes.append([x])
    return [{"source": "decisions", "n": len(g), "date": g[-1]["date"], "taches": sorted({x["tache"] for x in g}),
             "texte": _ligne(langues.t("serveur.preferences.brouillon_decision", question=g[-1]["question"], reponse=g[-1]["reponse"]))}
            for g in groupes if len(g) >= SEUIL_DECISIONS]


def observer(moteur, jour: dt.date) -> bool:
    """INV-PREFERENCES-1 : dépose AU PLUS UNE proposition par jour, et aucune tant que la précédente attend. Rend vrai si
    une proposition est née. Appelé à chaque rapport (`superviseur.relever`), jamais dans un tour d'agent."""
    if not moteur.config.supervision.observer:
        return False
    etat = _lire_etat(moteur)
    if etat["proposee"] or etat["jour"] == jour.isoformat():
        return False
    connues = [*etat["rejetees"], *actives(moteur)]
    for c in sorted((*_candidats_lecons(moteur), *_candidats_decisions(etat["reponses"])),
                    key=lambda c: (-c["n"], c["date"])):
        if not c["texte"] or preferences_garde.classe(c["texte"]) or any(_proche(c["texte"], k, 0.6) for k in connues):
            continue
        etat["proposee"], etat["jour"] = {**c, "propose_le": jour.isoformat()}, jour.isoformat()
        _ecrire_etat(moteur, etat)
        return True
    return False


# --- gestes humains ------------------------------------------------------------------------------
def lire(moteur) -> dict:
    liste = actives(moteur)
    return {"actives": [x for x in liste if preferences_garde.permise(x)],
            "refusees": [{"texte": x, "classe": preferences_garde.classe(x)} for x in liste if preferences_garde.classe(x)],
            "proposee": _lire_etat(moteur)["proposee"], "max": MAX_LIGNES - 3, "observer": moteur.config.supervision.observer}


def approuver(moteur, jour: dt.date, texte: str | None = None) -> dict:
    """INV-PREFERENCES-1 : l'utilisateur approuve la proposition du jour, telle quelle ou corrigée ; la garde juge le texte final."""
    etat = _lire_etat(moteur)
    if not etat["proposee"]:
        raise Conflit(langues.t("serveur.preferences.sans_proposition"))
    final = _ligne(texte if texte is not None else etat["proposee"].get("texte", ""))
    if not final:
        raise Invalide(langues.t("serveur.preferences.vide"))
    if classe := preferences_garde.classe(final):
        raise Invalide(langues.t("serveur.preferences.refusee", classe=langues.t(f"serveur.preferences.classe_{classe}")))
    liste = actives(moteur)
    if len(liste) >= MAX_LIGNES - 3:
        raise Conflit(langues.t("serveur.preferences.pleine", n=MAX_LIGNES - 3))
    if final not in liste:
        _poser(moteur, [*liste, final], jour)
    etat["proposee"] = None
    _ecrire_etat(moteur, etat)
    return lire(moteur)


def rejeter(moteur) -> dict:
    """INV-PREFERENCES-1 : le rejet est retenu (le texte normalisé ; une proposition proche ne revient pas)."""
    etat = _lire_etat(moteur)
    if p := etat["proposee"]:
        etat["rejetees"] = [*etat["rejetees"], p.get("texte", "")][-200:]
        etat["proposee"] = None
        _ecrire_etat(moteur, etat)
    return lire(moteur)


def supprimer(moteur, texte: str, jour: dt.date) -> dict:
    """INV-PREFERENCES-1 : effacement effectif — la ligne quitte le profil et ne sera plus proposée."""
    liste = actives(moteur)
    if texte not in liste:
        raise Conflit(langues.t("serveur.preferences.inconnue"))
    _poser(moteur, [x for x in liste if x != texte], jour)
    etat = _lire_etat(moteur)
    etat["rejetees"] = [*etat["rejetees"], texte][-200:]
    _ecrire_etat(moteur, etat)
    return lire(moteur)


def effacer(moteur) -> None:
    """Appelé par `profil_travail.effacer` : l'état des préférences part avec le profil (INV-PROFIL-2)."""
    _etat(moteur).unlink(missing_ok=True)
