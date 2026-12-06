"""Projection Kanban 4 colonnes et journal chronologique simplifié d'une tâche (palier 2).

Rôle : projeter les tâches du vault dans 4 colonnes (`a_faire`, `en_cours`, `bloquee`, `terminee`)
sans exposer l'arborescence, et construire le journal chronologique lisible d'une tâche en fusionnant
sa fiche, ses `## Traces`, ses notes utilisateur et les réponses finales de ses tours (sans bruit d'outils).
Frontières : lecture seule du vault et des conversations ; aucune écriture, aucun changement de format
vault (`INV-VAULT-1`). Les changements de colonne passent par `POST /api/taches/{id}/statut`.
Invariants portés : INV-PALIER-2, INV-VAULT-1, INV-VAULT-3, INV-FIL-1.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from . import api_retour, executant, fiches

COLONNES = ("a_faire", "en_cours", "bloquee", "terminee")
STATUTS_CIBLES = {
    "a_faire": "a-faire",
    "en_cours": "en-cours",
    "bloquee": "bloque",
    "terminee": "fait",
}
LIMITE_TERMINEES_DEFAUT = 20
LIMITE_TERMINEES_MAX = 200
_TRACE_RE = re.compile(r"^-\s+(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?)\s*[—–-]\s*(.+)$")


def colonne_de(statut: str, statut_retour: str) -> str | None:
    """Projette un statut du vault dans l'une des 4 colonnes Kanban, ou None s'il est exclu."""
    if statut in ("a-faire", "confier-agent"):
        return "a_faire"
    if statut == "en-cours":
        return "en_cours"
    if statut == "bloque" or statut == statut_retour:
        return "bloquee"
    if statut in ("fait", "cloture"):
        return "terminee"
    return None  # abandonne ou statut hors tableau


def _exclue(t, tache_tri: str) -> bool:
    if t.id == tache_tri or t.pilotage:
        return True
    cont = (t.conteneur or "").replace("\\", "/").strip("/")
    if cont == "_meta" or cont.startswith("_meta/"):
        return True
    if t.fm.get("interne") or t.fm.get("systeme"):
        return True
    return False


def _maj_de(t) -> str:
    val = t.fm.get("updated") or t.fm.get("created") or ""
    if isinstance(val, (dt.datetime, dt.date)):
        return val.isoformat()[:16]
    texte = str(val).strip()
    if texte:
        return texte[:16]
    try:
        return dt.datetime.fromtimestamp(Path(t.chemin).stat().st_mtime).strftime("%Y-%m-%d %H:%M")
    except OSError:
        return ""


def _resume_carte(t) -> str:
    texte = str(t.fiche.get("situation") or t.fiche.get("fait") or "").strip()
    ligne = " ".join(texte.splitlines()).strip()
    return (ligne[:177] + "…") if len(ligne) > 180 else ligne


def _carte(t, col: str, moteur, statut_retour: str) -> dict:
    return {
        "id": t.id,
        "titre": t.titre,
        "colonne": col,
        "statut": t.statut,
        "maj": _maj_de(t),
        "resume": _resume_carte(t),
        "tour_actif": t.id in moteur.actifs or t.id in moteur.tours,
        "attente_humain": t.statut == statut_retour,
    }


def tableau(moteur, tache_tri: str = "", limite_terminees: int = LIMITE_TERMINEES_DEFAUT) -> dict:
    """INV-PALIER-2 : 4 colonnes à plat sans arborescence, `terminee` plafonnée par défaut à 20."""
    limite = max(1, min(int(limite_terminees or LIMITE_TERMINEES_DEFAUT), LIMITE_TERMINEES_MAX))
    statut_retour = moteur.vault.cfg.statut_retour
    taches_idx, _ = moteur.vault.index()
    groupes: dict[str, list[dict]] = {c: [] for c in COLONNES}
    for t in taches_idx.values():
        if _exclue(t, tache_tri):
            continue
        col = colonne_de(t.statut, statut_retour)
        if col is None:
            continue
        groupes[col].append(_carte(t, col, moteur, statut_retour))
    for col in COLONNES:
        groupes[col].sort(key=lambda x: (x["maj"], x["id"]), reverse=True)
    colonnes = []
    for col in COLONNES:
        liste = groupes[col]
        entree: dict = {"id": col, "total": len(liste)}
        if col == "terminee":
            entree["taches"] = liste[:limite]
            entree["limite"] = limite
            entree["tronquee"] = len(liste) > limite
        else:
            entree["taches"] = liste
        colonnes.append(entree)
    return {"colonnes": colonnes, "statuts_cibles": dict(STATUTS_CIBLES)}


def _extraire_traces(corps: str) -> list[dict]:
    """Lit les lignes datées de la section `## Traces` sans modifier le fichier (INV-VAULT-1)."""
    lignes = corps.splitlines()
    dans = False
    sortie = []
    for ligne in lignes:
        s = ligne.strip()
        if s.startswith("## "):
            if dans:
                break
            dans = s[3:].strip().lower() == "traces"
            continue
        if not dans or not s.startswith("- "):
            continue
        if m := _TRACE_RE.match(s):
            sortie.append({"quand": m.group(1).replace("T", " "), "type": "trace", "texte": m.group(2).strip()})
        else:
            sortie.append({"quand": "", "type": "trace", "texte": s[2:].strip()})
    return sortie


def _extraire_tours(messages: list[dict]) -> list[dict]:
    """INV-FIL-1, INV-PALIER-2 : garde les échanges visibles et réponses finales, sans traces d'outils."""
    sortie = []
    for m in messages:
        if m.get("etape"):
            continue
        texte = str(m.get("texte") or "").strip()
        if not texte:
            continue
        if len(texte) > 1200:
            texte = texte[:1197] + "…"
        quand = str(m.get("horodatage") or "").replace("T", " ")[:16]
        role = m.get("role") or "assistant"
        sortie.append({"quand": quand, "type": "tour", "role": role, "texte": texte})
    return sortie


async def detail_tache(config, moteur, harnais_de, ident: str) -> dict:
    """Détail simplifié d'une carte Kanban + journal chronologique fusionné (INV-VAULT-3, INV-PALIER-2)."""
    t = moteur.vault.tache(ident)  # INV-VAULT-3 : 404 si inconnu
    statut_retour = moteur.vault.cfg.statut_retour
    col = colonne_de(t.statut, statut_retour) or "a_faire"
    texte_fichier = fiches.lire(t.chemin)
    fiche_brute = fiches.lire_fiche(texte_fichier)
    fiche = {k: str(fiche_brute.get(k) or "").strip()
             for k in ("fait", "situation", "prochain_pas", "resultat", "reste")
             if str(fiche_brute.get(k) or "").strip()}
    entrees: list[tuple[str, int, dict]] = []
    rang = 0
    for tr in _extraire_traces(texte_fichier):
        entrees.append((tr["quand"], rang, tr))
        rang += 1
    for n in executant.notes(texte_fichier):
        if n["texte"].strip():
            entrees.append((n["quand"], rang, {"quand": n["quand"], "type": "note", "texte": n["texte"].strip()}))
            rang += 1
    try:
        messages = await api_retour.conversation(config, moteur, harnais_de, ident, limite=60)
    except Exception:  # noqa: BLE001 — harnais indisponible : le journal garde traces, notes et fiche
        messages = []
    for tour in _extraire_tours(messages):
        entrees.append((tour["quand"], rang, tour))
        rang += 1
    if fiche and not entrees:
        resume = fiche.get("situation") or fiche.get("fait") or fiche.get("prochain_pas") or ""
        if resume:
            entrees.append((_maj_de(t), rang, {"quand": _maj_de(t), "type": "fiche", "texte": resume}))
    entrees.sort(key=lambda item: (item[0] or "9999", item[1]))
    journal = [item[2] for item in entrees]
    return {
        **_carte(t, col, moteur, statut_retour),
        "fiche": fiche,
        "journal": journal,
        "statuts_cibles": dict(STATUTS_CIBLES),
    }
