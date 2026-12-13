"""Commandes `orch reflexes` et `orch tracer`, à l'usage de l'agent du client.

Rôle : `reflexes` montre l'état du bloc de réflexes GoldenBrain dans les consignes de chaque assistant et, pour
l'un d'eux, le changement proposé (diff) ; avec `--accord` seulement, l'écrit (installer, mettre à jour,
retirer). `tracer` consigne dans la fiche d'une tâche ce qui a été fait et les documents créés ou modifiés.
`resume` affiche le résumé du projet d'une tâche (`_RESUME.md`, lu en direct depuis l'API).
Frontières : `reflexes` travaille sur le poste où tourne l'agent, sans serveur (`reflexes.py`) ; `tracer` et
`resume` passent par l'API (`POST /api/taches/{id}/traces`, `GET /api/taches/{id}/resume`). Rien n'est importé du moteur ni du vault.
Invariants portés : INV-REFLEXES-1 (sans `--accord`, rien n'est écrit), INV-TRACE-1.
"""

from __future__ import annotations

import os

from .cli_erreurs import ErreurCli

COMMANDES = ("reflexes", "tracer", "resume")
HARNAIS = ("claude", "codex", "opencode", "agy", "copilot")  # = reflexes.CIBLES, sans l'importer à chaque appel
STATES = {"absent": "absent", "a_jour": "à jour", "ancien": "ancienne version", "retouche": "retouché à la main"}


def ajouter(subparsers) -> None:
    rf = subparsers.add_parser("reflexes", help="réflexes GoldenBrain dans les consignes de l'agent : état, aperçu, "
                                          "installer ou retirer (avec --accord de l'utilisateur)")
    rf.add_argument("action", nargs="?", default="etat", choices=("etat", "apercu", "installer", "retirer"))
    rf.add_argument("--harnais", choices=HARNAIS)
    rf.add_argument("--dossier", help="consignes d'un projet (ce dossier) plutôt que les consignes globales")
    rf.add_argument("--langue", default="fr", choices=("fr", "en", "de", "es"), help="langue de l'utilisateur : fr, en, de, es")
    rf.add_argument("--accord", action="store_true", help="l'utilisateur a vu l'aperçu et accepté")
    tr = subparsers.add_parser("tracer", help="consigner dans la fiche d'une tâche ce qui a été fait et ses documents")
    tr.add_argument("id")
    tr.add_argument("texte", help="ce qui a été fait, ou le résultat")
    tr.add_argument("--document", action="append", default=[], help="fichier créé ou modifié (répétable)")
    rs = subparsers.add_parser("resume", help="état d'une tâche : situation, reste, registre et dernières traces")
    rs.add_argument("id")


def _reflexes(a) -> list[str]:
    from . import reflexes  # import tardif : la commande des agents reste légère
    if a.action == "etat":
        sortie = [f"bloc de réflexes GoldenBrain, version {reflexes.VERSION}"]
        for x in reflexes.releve(a.langue, None, a.dossier):
            v = f" v{x['version']}" if x["version"] else ""
            sortie.append(f"- {x['id']} ({x['libelle']}){'' if x['present'] else ' — non installé'} : "
                          f"{STATES[x['etat']]}{v} — {x['fichier']}")
        sortie.append("aperçu : orch reflexes apercu --harnais <id> ; écrire : orch reflexes installer "
                      "--harnais <id> --accord (après l'accord de l'utilisateur)")
        return sortie
    if not a.harnais:
        raise ErreurCli(f"--harnais attendu : {', '.join(HARNAIS)}")  # B11 : code 1
    path = reflexes.fichier(a.harnais, a.dossier)
    action = "retirer" if a.action == "retirer" else "installer"
    if a.action == "apercu" or not a.accord:
        diff = reflexes.apercu(path, action, a.langue)
        header = [] if a.action == "apercu" else [
            "rien n'est écrit sans --accord : montre ce changement à ton utilisateur ; s'il accepte, relance avec --accord"]
        return header + [diff or f"aucun changement : {path}"]
    change = reflexes.appliquer(path, action, a.langue)
    return [f"{path} : {('bloc retiré' if action == 'retirer' else 'bloc posé') if change else 'déjà à jour'}"]


def _resume(r: dict) -> list[str]:
    f, reg = r["fiche"], r.get("registre") or {}
    sortie = [f"{r['id']} — {r['titre']} ({r['statut']})"]
    sortie += [f"{key} : {f[key]}" for key in ("situation", "reste", "prochain_pas") if f.get(key)]
    if reg.get("texte"):
        sortie.append(f"registre : {reg['texte']}")
    sortie += [f"- {t['quand']} — {t['texte']}" for t in r.get("traces", [])] or ["(aucune trace)"]
    return sortie


def executer(a, call, quoter, source: str = "") -> list[str]:
    if a.commande == "reflexes":
        return _reflexes(a)
    if a.commande == "resume":
        return _resume(call("GET", f"/taches/{quoter(a.id)}/resume"))
    docs = [os.path.abspath(d) for d in a.document]  # le serveur ne connaît pas le dossier courant de l'agent
    r = call("POST", f"/taches/{quoter(a.id)}/traces", {"texte": a.texte, "documents": docs})
    return [f"tracé dans {r.get('id', a.id)} ({len(docs)} document(s))"]

