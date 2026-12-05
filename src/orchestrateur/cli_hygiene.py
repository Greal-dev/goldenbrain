"""Commande `orch hygiene [nettoyer [--inactif-h N]]` : mémoire et disque des agents, nettoyage récupérable.

Rôle : lire `GET /api/hygiene` en quelques lignes (/tmp, échange, corbeille, tâches les plus lourdes, orphelins)
et lancer le nettoyage (`POST /api/hygiene/nettoyer`) : purge des dossiers temporaires de tâches et garde de `/tmp`
(déplacement vers la corbeille sur disque). Outil de l'agent « Ops » (routine quotidienne).
Frontières : API seule ; « Fermer » un orphelin n'existe pas ici (geste humain, INV-HYGIENE-5).
Invariants portés : INV-HYGIENE-5.
"""

from __future__ import annotations

COMMANDES = ("hygiene",)
LIGNES_MAX = 8


def ajouter(sous) -> None:
    h = sous.add_parser("hygiene", help="mémoire et disque des agents ; « nettoyer » : purge récupérable (corbeille)")
    h.add_argument("action", nargs="?", choices=("nettoyer",), help="nettoyer maintenant (/tmp et dossiers de tâches)")
    h.add_argument("--inactif-h", type=float, default=None, help="inactivité exigée d'une entrée de /tmp (heures)")


def _go(o: int) -> str:
    return f"{o / 1024 ** 3:.1f} Go"


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    if a.action == "nettoyer":
        r = appeler("POST", "/hygiene/nettoyer", {"inactif_h": a.inactif_h})
        sortie = [f"nettoyé : {_go(r['octets'])} rendus — {r['entrees']} entrée(s) de /tmp, "
                  f"{r['dossiers']} dossier(s) de tâche, {len(r['orphelins'])} orphelin(s) arrêté(s)"]
        return sortie + ([f"déplacé dans {r['corbeille']} (récupérable)"] if r["corbeille"] else [])
    v = appeler("GET", "/hygiene")
    tmp = v["tmp"]
    sortie = [f"/tmp : {tmp['type'] or '?'} {_go(tmp['utilise_o'])} / {_go(tmp['total_o'])} ({tmp['pct']} %) · "
              f"échange {v['echange_pct']} % · corbeille {_go(v['corbeille_o'])}"]
    for t in v["taches"][:LIGNES_MAX]:
        orphelins = [p for p in t["processus"] if p["orphelin"]]
        sortie.append(f"- {t['id']} ({t['statut'] or '?'}) : disque {_go(t['disque_o'])}, mémoire {_go(t['rss_o'])}"
                      + (f", {len(orphelins)} orphelin(s) : " + ", ".join(f"{p['nom']} {p['pid']}" for p in orphelins)
                         if orphelins else ""))
    if d := v.get("derniere_purge"):
        sortie.append(f"dernier nettoyage : {d['date']} — {_go(d['octets'])} rendus")
    return sortie
