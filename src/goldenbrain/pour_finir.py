"""« Pour finir » : au plus 3 tâches proches de la fin, chacune avec son pas de clôture (déterministe, sans LLM).

Rôle : à chaque relevé de supervision, choisir parmi les tâches ouvertes celles qu'un seul geste de l'utilisateur
peut clore : (1) un livrable déclaré (`resultat` non vide) en retour-utilisateur sans question a/b/c, (2) une
question a/b/c posée, (3) une tâche terminée par son agent dont le but n'est pas confirmé (vérifier, pas clore),
(4) une tâche dormante depuis `finir_j` jours. Tri par classe puis par ancienneté, plafond `MAX`.
Exclues : « En attente » (INV-STATUT-2, via `statut_attente.en_attente`), agent au travail ou en file, échéance future, sous-tâches ouvertes, tâche sans fin ou de pilotage.
Frontières : lecture seule du vault ; seule écriture : `<donnees>/etat/pour_finir.json` (silences). Aucun tour lancé.
Invariants portés : INV-FINIR-1, INV-BUT-3 (propose, ne change aucun statut ; « pas maintenant » = silence `finir_j` jours) ; INV-STATUT-2 (une tâche En attente n'est jamais proposée).
"""

from __future__ import annotations

import datetime as dt
import json

from . import attendu, buts, decisions, etat_main, fiches, statut_attente, supervision, temps

MAX = 3  # anti-harcèlement : jamais plus de trois lignes
CLASSES = ("livrable", "question", "but", "dormante")  # ordre de priorité ; la clé de libellé du pas en dérive


def _chemin(moteur):
    return moteur.config.donnees / "etat" / "pour_finir.json"


def silences(moteur) -> dict[str, str]:
    """Tâche → premier jour où elle peut revenir ; un fichier absent ou illisible vaut « aucun silence »."""
    try:
        brut = json.loads(_chemin(moteur).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: str(v) for k, v in brut.get("silence", {}).items()} if isinstance(brut, dict) and isinstance(brut.get("silence"), dict) else {}


def pas_maintenant(moteur, ident: str, jour: dt.date) -> str:
    """INV-FINIR-1 : « pas maintenant » ne touche à aucune fiche ; la tâche se tait `finir_j` jours. Rend la date de retour."""
    moteur.vault.tache(ident)  # tâche inconnue : NonTrouve, rien n'est écrit
    retour = (jour + dt.timedelta(days=moteur.config.supervision.finir_j)).isoformat()
    actifs = {k: v for k, v in silences(moteur).items() if v > jour.isoformat()}  # les silences échus s'oublient
    chemin = _chemin(moteur)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(chemin, json.dumps({"silence": {**actifs, ident: retour}}, ensure_ascii=False))
    return retour


def _classe(t, vault, jour: dt.date, dormance: int) -> str:
    """La classe de la tâche, ou « » si elle n'est pas candidate."""
    question = decisions.question_de(t)[0]
    if t.statut == vault.retour and attendu.choix(question)[1]:
        return "question"
    if t.statut == vault.retour and str(t.fiche.get("resultat") or "").strip():
        return "livrable"
    if buts.a_verifier(vault, t):
        return "but"  # INV-BUT-3 : terminée par l'agent, le but reste à confirmer
    age = supervision._age(t)
    return "dormante" if age and (jour - age).days >= dormance else ""


def calculer(moteur, maintenant: dt.datetime, exclure: tuple[str, ...] = ()) -> list[dict]:
    """INV-FINIR-1 : les lignes `{tache, titre, projet, classe, depuis, jours}`, au plus `MAX`, sans rien écrire."""
    vault, jour = moteur.vault, maintenant.date()
    taches, conteneurs = vault.index()
    ctx, mutes = etat_main.Contexte(moteur), silences(moteur)
    ouvertes_enfants = {t.parent_brut for t in taches.values() if t.parent_brut and vault.ouverte(t)}
    dormance = moteur.config.supervision.finir_j
    lignes = []
    for k, t in taches.items():
        echeance = temps.echeance_de(t.fm)
        if (k in exclure or not vault.ouverte(t) or statut_attente.en_attente(vault, k) or t.pilotage or ctx.sans_fin(t) or k in ouvertes_enfants
                or moteur.etat_de(k) in ("en_cours", "en_file") or (echeance and echeance > jour)
                or mutes.get(k, "") > jour.isoformat()):
            continue
        if not (classe := _classe(t, vault, jour, dormance)):
            continue
        age = supervision._age(t)
        c = conteneurs.get(t.conteneur)
        lignes.append({"tache": k, "titre": t.titre, "projet": c.titre if c and c.titre else t.conteneur,
                       "classe": classe, "depuis": age.isoformat() if age else "", "jours": (jour - age).days if age else 0,
                       **({"but": buts.lire(t.fm)} if classe == "but" else {})})
    lignes.sort(key=lambda x: (CLASSES.index(x["classe"]), x["depuis"] or "9999", x["tache"]))
    return lignes[:MAX]
