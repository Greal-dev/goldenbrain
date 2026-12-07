"""Commande `orch sujet …` : gestes du Manager sur le tableau des sujets (palier 2).

Rôle : `lister` les cartes (colonne, liens, avancement, dernier échange) ; `lier` / `delier` une tâche ou un
projet ; `deplacer` une carte de colonne ; `repondre` sur la carte ; `preciser` (question à l'utilisateur, la
carte passe dans « Attend votre réponse »).
Frontières : API seule (`/api/sujets…`) ; le serveur refuse ces gestes à tout autre que l'agent du Manager.
Invariants portés : INV-SUJETS-3.
"""

from __future__ import annotations

from .cli_erreurs import ErreurCli

COMMANDES = ("sujet",)
COLONNES = ("a_faire", "en_cours", "attente", "fait")


def ajouter(sous) -> None:
    s = sous.add_parser("sujet", help="Manager : cartes du tableau (lister, lier, delier, deplacer, repondre, preciser)")
    g = s.add_subparsers(dest="geste", required=True)
    g.add_parser("lister", help="cartes du tableau : colonne, liens, avancement, dernier échange")
    li = g.add_parser("lier", help="rattacher une ou plusieurs tâches ou projets (identifiants) à une carte")
    li.add_argument("id")
    li.add_argument("cibles", nargs="+")
    de = g.add_parser("delier", help="retirer un rattachement")
    de.add_argument("id")
    de.add_argument("cible")
    dp = g.add_parser("deplacer", help="placer la carte dans une colonne")
    dp.add_argument("id")
    dp.add_argument("colonne", choices=COLONNES)
    rp = g.add_parser("repondre", help="répondre sur la carte (paraît aussi au fil du Manager et sur Telegram)")
    rp.add_argument("id")
    rp.add_argument("texte")
    rp.add_argument("--colonne", choices=COLONNES, default=None, help="et placer la carte dans cette colonne")
    pr = g.add_parser("preciser", help="demander une précision : la carte passe dans « Attend votre réponse »")
    pr.add_argument("id")
    pr.add_argument("question")


def _ligne(c: dict) -> list[str]:
    av = c["avancement"]
    liens = ", ".join(x["id"] for x in c["liens"]) or "aucun lien"
    tete = f"- {c['id']} [{c['colonne']}] {c['titre']} — {liens}" + (f" ({av['faites']}/{av['total']} faites)" if av["total"] else "")
    if c["demande"]:
        tete += f" — déplacement demandé : {c['demande']}"
    dernier = c["echanges"][-1] if c["echanges"] else None
    return [tete] + ([f"    {dernier['de']} : {dernier['texte'][:160]}"] if dernier else [])


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    if a.geste == "lister":
        cartes = appeler("GET", "/sujets")["sujets"]
        return [x for c in cartes for x in _ligne(c)] or ["aucun sujet au tableau"]
    if not source:
        raise ErreurCli("ORCH_TACHE absent : orch sujet est un geste du Manager")
    base = f"/sujets/{quoter(a.id)}"
    if a.geste in ("lier", "delier"):
        for cible in (a.cibles if a.geste == "lier" else [a.cible]):
            c = appeler("POST", f"{base}/lier", {"cible": cible, "retirer": a.geste == "delier"})
        return [f"{c['id']} : liens {', '.join(x['id'] for x in c['liens']) or 'aucun'}"]
    if a.geste == "deplacer":
        c = appeler("POST", f"{base}/colonne", {"colonne": a.colonne})
        return [f"{c['id']} placé dans {c['colonne']}"]
    texte, colonne = (a.question, "attente") if a.geste == "preciser" else (a.texte, a.colonne)
    c = appeler("POST", f"{base}/reponse", {"texte": texte, "colonne": colonne})
    return [f"{c['id']} : réponse posée sur la carte ({c['colonne']}) ; l'utilisateur la voit aussi au fil du Manager"]
