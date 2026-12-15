"""Commande `orch hygiene [nettoyer [--inactif-h N]]` : mémoire et disque des agents, nettoyage récupérable.

Rôle : `orch ops` imprime le relevé de santé (`GET /api/ops/health`, INV-OPS-1) ; `orch ops install` met
l'agent ops en service (`POST /api/ops/install`, geste de l'utilisateur, INV-OPS-2) ; lire `GET /api/hygiene` en quelques lignes (/tmp, échange, corbeille, tâches les plus lourdes, orphelins)
et lancer le nettoyage (`POST /api/hygiene/nettoyer`) : purge des dossiers temporaires de tâches et garde de `/tmp`
(déplacement vers la corbeille sur disque). Outil de l'agent « Ops » (routine quotidienne).
Frontières : API seule ; « Fermer » un orphelin n'existe pas ici (geste humain, INV-HYGIENE-5).
Invariants portés : INV-HYGIENE-5, INV-OPS-1, INV-OPS-2.
"""

from __future__ import annotations

COMMANDES = ("hygiene", "ops")
LINES_MAX = 8


def ajouter(subparsers) -> None:
    o = subparsers.add_parser("ops", help="relevé de santé de GoldenBrain ; « install » : mettre l'agent ops en service")
    o.add_argument("action", nargs="?", choices=("install",), help="créer la routine quotidienne et régler ops_task")
    o.add_argument("--at", default=None, help="heure de la routine (HH:MM)")
    h = subparsers.add_parser("hygiene", help="mémoire et disque des agents ; « nettoyer » : purge récupérable (corbeille)")
    h.add_argument("action", nargs="?", choices=("nettoyer",), help="nettoyer maintenant (/tmp et dossiers de tâches)")
    h.add_argument("--inactif-h", type=float, default=None, help="inactivité exigée d'une entrée de /tmp (heures)")


def _go(o: int) -> str:
    return f"{o / 1024 ** 3:.1f} Go"


def executer(a, call, quoter, source: str = "") -> list[str]:
    if a.commande == "ops" and a.action == "install":  # INV-OPS-2
        r = call("POST", "/ops/install", {"at": a.at} if a.at else {})
        return [f"agent ops : tâche {r['task']} ({'créée' if r['created'] else 'déjà en place'})"]
    if a.commande == "ops":  # INV-OPS-1
        return call("GET", "/ops/health")["text"].splitlines()
    if a.action == "nettoyer":
        r = call("POST", "/hygiene/nettoyer", {"inactif_h": a.inactif_h})
        sortie = [f"nettoyé : {_go(r['octets'])} rendus — {r['entrees']} entrée(s) de /tmp, "
                  f"{r['dossiers']} dossier(s) de tâche, {len(r['orphelins'])} orphelin(s) arrêté(s)"]
        return sortie + ([f"déplacé dans {r['corbeille']} (récupérable)"] if r["corbeille"] else [])
    v = call("GET", "/hygiene")
    tmp = v["tmp"]
    sortie = [f"/tmp : {tmp['type'] or '?'} {_go(tmp['utilise_o'])} / {_go(tmp['total_o'])} ({tmp['pct']} %) · "
              f"échange {v['echange_pct']} % · corbeille {_go(v['corbeille_o'])}"]
    for t in v["taches"][:LINES_MAX]:
        orphans = [p for p in t["processus"] if p["orphelin"]]
        sortie.append(f"- {t['id']} ({t['statut'] or '?'}) : disque {_go(t['disque_o'])}, mémoire {_go(t['rss_o'])}"
                      + (f", {len(orphans)} orphelin(s) : " + ", ".join(f"{p['nom']} {p['pid']}" for p in orphans)
                         if orphans else ""))
    if d := v.get("derniere_purge"):
        sortie.append(f"dernier nettoyage : {d['date']} — {_go(d['octets'])} rendus")
    return sortie
