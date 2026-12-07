"""Commande `orch sujet …` : gestes du Manager sur le tableau des sujets (palier 2).

Rôle : `lister` les cartes (colonne, origine, liens, avancement, dernier échange) ; `couverture` (tâches ouvertes non
rattachées à un sujet, à factoriser) ; `proposer` une carte de synthèse ; `lier` / `delier` une tâche ou un projet ;
`deplacer` une carte de colonne ; `repondre` sur la carte ; `preciser` (question à l'utilisateur, la carte passe dans
« Attend votre réponse ») ; `renommer`, `fusionner`, `ecarter`.
Frontières : API seule (`/api/sujets…`) ; le serveur refuse ces gestes à tout autre que l'agent du Manager.
Invariants portés : INV-SUJETS-3, INV-SUJETS-4.
"""

from __future__ import annotations

from .cli_erreurs import ErreurCli

COMMANDES = ("sujet",)
COLONNES = ("a_faire", "en_cours", "attente", "fait")


def ajouter(sous) -> None:
    s = sous.add_parser("sujet", help="Manager : cartes du tableau (lister, couverture, proposer, lier, delier, deplacer, "
                                      "repondre, preciser, renommer, fusionner, ecarter)")
    g = s.add_subparsers(dest="geste", required=True)
    g.add_parser("lister", help="cartes du tableau : colonne, origine, liens, avancement, dernier échange")
    g.add_parser("couverture", help="tâches ouvertes non triviales qu'aucun sujet ne couvre (à factoriser)")
    po = g.add_parser("proposer", help="proposer une carte de synthèse (enjeu) liée à des tâches ou projets")
    po.add_argument("titre")
    po.add_argument("--lier", nargs="+", default=[], metavar="ID", help="tâches ou projets couverts")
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
    rn = g.add_parser("renommer", help="changer le titre d'une carte")
    rn.add_argument("id")
    rn.add_argument("titre")
    fu = g.add_parser("fusionner", help="réunir deux cartes : la seconde rejoint la première et quitte le tableau")
    fu.add_argument("id")
    fu.add_argument("absorbee")
    ec = g.add_parser("ecarter", help="retirer une carte du tableau ; elle ne sera pas reproposée")
    ec.add_argument("id")


def _ligne(c: dict) -> list[str]:
    av = c["avancement"]
    liens = ", ".join(x["id"] for x in c["liens"]) or "aucun lien"
    origine = " (proposé)" if c.get("origine") == "manager" else ""
    tete = (f"- {c['id']} [{c['colonne']}]{origine} {c['titre']} — {liens}"
            + (f" ({av['faites']}/{av['total']} faites)" if av["total"] else ""))
    if c["demande"]:
        tete += f" — déplacement demandé : {c['demande']}"
    dernier = c["echanges"][-1] if c["echanges"] else None
    return [tete] + ([f"    {dernier['de']} : {dernier['texte'][:160]}"] if dernier else [])


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    if a.geste == "lister":
        cartes = appeler("GET", "/sujets")["sujets"]
        return [x for c in cartes for x in _ligne(c)] or ["aucun sujet au tableau"]
    if a.geste == "couverture":
        reste = appeler("GET", "/sujets/couverture")["taches"]
        return ([f"- {x['id']} — {x['titre']} ({x['projet']} ; {x['statut']})" for x in reste]
                or ["toutes les tâches ouvertes sont couvertes par un sujet"])
    if not source:
        raise ErreurCli("ORCH_TACHE absent : orch sujet est un geste du Manager")
    if a.geste == "proposer":
        c = appeler("POST", "/sujets/proposer", {"titre": a.titre, "liens": a.lier})
        return [f"{c['id']} proposé ({c['colonne']}) : liens {', '.join(x['id'] for x in c['liens']) or 'aucun'}"]
    base = f"/sujets/{quoter(a.id)}"
    if a.geste in ("lier", "delier"):
        for cible in (a.cibles if a.geste == "lier" else [a.cible]):
            c = appeler("POST", f"{base}/lier", {"cible": cible, "retirer": a.geste == "delier"})
        return [f"{c['id']} : liens {', '.join(x['id'] for x in c['liens']) or 'aucun'}"]
    if a.geste == "deplacer":
        c = appeler("POST", f"{base}/colonne", {"colonne": a.colonne})
        return [f"{c['id']} placé dans {c['colonne']}"]
    if a.geste == "renommer":
        c = appeler("POST", f"{base}/renommer", {"titre": a.titre})
        return [f"{c['id']} renommé : {c['titre']}"]
    if a.geste == "fusionner":
        c = appeler("POST", f"{base}/fusionner", {"avec": a.absorbee})
        return [f"{a.absorbee} fusionné dans {c['id']} : liens {', '.join(x['id'] for x in c['liens']) or 'aucun'}"]
    if a.geste == "ecarter":
        c = appeler("POST", f"{base}/ecarter", {})
        return [f"{c['id']} écarté : il ne sera pas reproposé"]
    texte, colonne = (a.question, "attente") if a.geste == "preciser" else (a.texte, a.colonne)
    c = appeler("POST", f"{base}/reponse", {"texte": texte, "colonne": colonne})
    return [f"{c['id']} : réponse posée sur la carte ({c['colonne']}) ; l'utilisateur la voit aussi au fil du Manager"]
