"""Étiquette automatique « recent » : les tâches que l'utilisateur vient de créer ou de reprendre.

Rôle : poser et retirer l'étiquette `recent` (affichée « Récent ») à la place de l'utilisateur, pour que la vue
`#etiquette=recent` rassemble le travail suivi, par opposition aux tâches moins urgentes ou en attente.
Frontières : écrit par `etiquettes.appliquer` / `Vault.modifier` seulement (INV-VAULT-1) ; ne lance aucun tour ;
l'entrée par HTTP passe par `apres` (appelé par la garde de `api.py`), la création par `api_rapprochement.creer`,
la réouverture et la sortie par `Vault.poser_statut` (`pour_statut`).
Invariants portés : INV-RECENT-1 (entrée sur geste humain seulement, sortie à la clôture ou au bouton « Non prioritaire » ; une
conversation de conteneur n'entre que si elle a des sous-tâches, `_tracked`),
INV-RECENT-2 (vue « Récent » : sans routine, triée par dernier message de l'humain, statut lisible),
INV-RECENT-3 (fenêtre : une tâche sans activité depuis `[recents] jours` sort de la vue et du compteur ; l'activité humaine
d'une sous-tâche compte pour sa mère).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from pathlib import Path

from . import etiquettes, fiches, routines
from .api_executeurs import ENTETE
from .vault import ErreurOrch

log = logging.getLogger(__name__)
MOT = "recent"
# Reprises humaines : message, relance, reprise immédiate, renvoi, complément demandé à la place d'une création.
TERMINEES_JOURS = 7
MAX_LIGNES = 100   # vue et compagnon : même borne
GESTES = re.compile(r"^/api/(?:taches/([^/]+)/(?:messages|relancer|reprise|renvoyer)|rapprochement/taches/([^/]+)/completer)$")


def _tracked(vault, t) -> bool:
    """Hors conversation de conteneur (INV-PILOTAGE-1), sauf celle d'une tâche mère : une discussion parente que
    l'humain suit (INV-RECENT-1)."""
    return not t.pilotage or bool(vault.enfants(t.id))


def entrer(vault, ident: str) -> None:
    """Pose `recent` sur une tâche suivie. Jamais bloquant : le geste de l'utilisateur a déjà abouti."""
    try:
        if _tracked(vault, vault.tache(ident)):
            etiquettes.appliquer(vault, ident, [MOT])
    except ErreurOrch as e:
        log.warning("étiquette %s non posée sur %s : %s", MOT, ident, e)


def pour_statut(fm: dict, etait_ouverte: bool, devient_ouverte: bool, humain: bool) -> dict:
    """Clés à écrire avec un changement de statut : retrait à la clôture, retour d'un humain qui rouvre une tâche close."""
    mots = etiquettes.de(fm)
    if not devient_ouverte:
        return {etiquettes.CLE: [m for m in mots if m != MOT] or None} if MOT in mots else {}
    if humain and not etait_ouverte and MOT not in mots and len(mots) < etiquettes.MAX_PAR_TACHE:
        return {etiquettes.CLE: [*mots, MOT]}
    return {}


def compter(moteur) -> int:
    """Tâches non terminées de la vue « Récent », routines exclues (INV-RECENT-2), dans la fenêtre (INV-RECENT-3)."""
    v, humains, limite = moteur.vault, _lire(moteur), _debut_fenetre(moteur)
    taches = v.index()[0]
    last = _last_child(v, taches, humains)
    return sum(1 for k, t in taches.items() if _vue(v, t) and v.ouverte(t) and _ref(t, humains, k, last) >= limite)


def _vue(vault, t) -> bool:
    return _tracked(vault, t) and not routines.est_routine(t) and MOT in etiquettes.de(t.fm)


def _fichier(moteur) -> Path:
    return Path(moteur.config.donnees) / "etat" / "humain.json"


def _ecrire(moteur, humain: dict, exclues: dict) -> None:
    _fichier(moteur).parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(_fichier(moteur), json.dumps({"humain": humain, "exclues": exclues}, ensure_ascii=False))


def _noter(moteur, ident: str, cle: str) -> None:
    try:
        humain, exclues = _lire(moteur), _exclues(moteur)
        (humain if cle == "humain" else exclues)[ident] = dt.datetime.now().isoformat(timespec="seconds")
        _ecrire(moteur, humain, exclues)
    except OSError as e:
        log.warning("état « récent » non écrit pour %s : %s", ident, e)


def noter_humain(moteur, ident: str) -> None:
    """INV-RECENT-2 : date du dernier message de l'humain à une tâche ; un fichier d'état plutôt que la fiche :
    aucune écriture de fiche par message, aucun balayage à l'affichage."""
    _noter(moteur, ident, "humain")


def exclure(moteur, ident: str) -> None:
    """INV-RECENT-2 : « Non prioritaire » ; la tâche terminée ne reparaît qu'après un message humain plus récent."""
    _noter(moteur, ident, "exclues")


def geste_humain(moteur, ident: str, hors: str | None = None) -> None:
    """Point unique d'une reprise humaine (HTTP, Telegram, mail) : date du message, puis étiquette (INV-RECENT-1) ;
    `hors` : la tâche de tri de Telegram, qui n'est pas du travail suivi."""
    if ident == hors:
        return
    noter_humain(moteur, ident)
    entrer(moteur.vault, ident)


def _etat(moteur) -> dict:
    try:
        d = json.loads(_fichier(moteur).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _table(moteur, cle: str) -> dict[str, str]:
    d = _etat(moteur).get(cle)
    return {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}


def _lire(moteur) -> dict[str, str]:
    return _table(moteur, "humain")


def _exclues(moteur) -> dict[str, str]:
    return _table(moteur, "exclues")


def _instant(v) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(v)[:19]) if v else None
    except ValueError:
        return None


def quand(t, humains: dict[str, str], ident: str) -> dt.datetime:
    """Dernier message humain ; à défaut la création (puis la mise à jour pour une fiche sans `created`)."""
    for v in (humains.get(ident), t.fm.get("created"), t.fm.get("updated")):
        if i := _instant(v):
            return i
    return dt.datetime.min


def _debut_fenetre(moteur, maintenant: dt.datetime | None = None) -> dt.datetime:
    return (maintenant or dt.datetime.now()) - dt.timedelta(days=moteur.config.recents.jours)


def _last_child(vault, taches, humains: dict[str, str]) -> dict[str, dt.datetime]:
    """INV-RECENT-3 : pour une tâche mère, le dernier message humain de ses sous-tâches (suivre un enfant garde la mère)."""
    last: dict[str, dt.datetime] = {}
    for child, mere in vault._parents(taches).items():
        if mere and (i := _instant(humains.get(child))) and i > last.get(mere, dt.datetime.min):
            last[mere] = i
    return last


def _ref(t, humains: dict[str, str], ident: str, last: dict[str, dt.datetime]) -> dt.datetime:
    return max(reference(t, humains, ident), last.get(ident, dt.datetime.min))


def reference(t, humains: dict[str, str], ident: str) -> dt.datetime:
    """INV-RECENT-3 : dernière mise à disposition de l'humain = le plus récent de la création, du dernier message
    humain et de la dernière écriture de la fiche (tour de l'IA, document produit, modification). Calculée à chaque
    lecture, jamais stockée : une activité nouvelle ramène la tâche d'elle-même."""
    dates = [_instant(v) for v in (humains.get(ident), t.fm.get("created"), t.fm.get("updated"))]
    try:
        dates.append(dt.datetime.fromtimestamp(t.chemin.stat().st_mtime))
    except OSError:
        pass
    return max((d for d in dates if d), default=dt.datetime.min)


def etat(moteur, ident: str, t) -> str:
    """Statut en langage courant : terminee | attend | en_cours | bloquee | a_faire."""
    v = moteur.vault
    if not v.ouverte(t):
        return "terminee"
    if t.statut == v.retour or v.a_valider(t):
        return "attend"
    if t.statut == "en-cours" or moteur.etat_de(ident) in ("en_cours", "en_file"):
        return "en_cours"
    return "bloquee" if t.statut == "bloque" else "a_faire"


def selection(moteur, maintenant: dt.datetime | None = None, terminees: bool = False) -> list[dict]:
    """Lignes de la vue « Récent » : ouvertes étiquetées (dont `fait` à valider) ; avec `terminees`, puis closes dont
    l'humain a écrit depuis `TERMINEES_JOURS` (la clôture retire l'étiquette) ; routines exclues ; fenêtre INV-RECENT-3 ; chaque groupe du plus
    récent au plus ancien. INV-RECENT-2 : les closes sont absentes par défaut, avant toute borne de longueur."""
    v, humains, exclues = moteur.vault, _lire(moteur), _exclues(moteur)
    limite = (maintenant or dt.datetime.now()) - dt.timedelta(days=TERMINEES_JOURS)
    debut = _debut_fenetre(moteur, maintenant)
    taches = v.index()[0]
    last = _last_child(v, taches, humains)
    lignes = []
    for k, t in taches.items():
        if not _tracked(v, t) or routines.est_routine(t):
            continue
        ouverte, i = v.ouverte(t), _instant(humains.get(k))
        if not ouverte and not terminees:
            continue
        recente = i and i >= limite and (k not in exclues or humains[k] > exclues[k])
        if ((ouverte and MOT in etiquettes.de(t.fm)) or (not ouverte and recente)) and _ref(t, humains, k, last) >= debut:
            lignes.append({"id": k, "tache": t, "quand": quand(t, humains, k), "etat": etat(moteur, k, t), "ouverte": ouverte})
    lignes.sort(key=lambda x: (x["quand"], x["id"]), reverse=True)
    lignes.sort(key=lambda x: not x["ouverte"])  # tri stable : les terminées passent en bas
    return lignes


def apres(moteur, request, statut_http: int) -> None:
    """Chemin unique des reprises HTTP : appelé après chaque requête ; sans effet pour un agent (`X-Orch-Tache`, jeton d'exécuteur)."""
    if request.method != "POST" or statut_http >= 300 or request.headers.get("x-orch-tache") or request.headers.get(ENTETE):
        return
    if m := GESTES.match(request.url.path):
        geste_humain(moteur, m.group(1) or m.group(2))
        moteur.publier("arbre")
