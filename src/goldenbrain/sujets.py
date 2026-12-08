"""Sujets du palier 2 : cartes de conversation entre l'utilisateur et le Manager, et synthèse stratégique des tâches.

Rôle : un sujet est une demande de l'utilisateur, avec ses mots (`origine: utilisateur`), ou un enjeu que le Manager
propose en factorisant les tâches ouvertes (`origine: manager`) ; il couvre 0..n tâches ou projets réels. Un fichier
Markdown par sujet dans le vault (`[kanban] dossier`) : frontmatter minimal (`type: sujet`, `titre`, `origine`,
`colonne`, `demande`, `liens`, `ecarte`, `created`, `updated`) et section `## Échanges`, une ligne par message.
Gestes de l'utilisateur (créer, écrire, déplacer, renommer, fusionner, écarter) : un message au Manager par le fil
commun. Gestes du Manager (proposer, lier, placer, répondre, préciser, renommer, fusionner, écarter) : écriture du
sujet, et sa parole au fil. Sans placement explicite, la colonne se calcule sur l'agrégat des tâches liées.
Frontières : aucun statut de tâche n'est écrit ici (les tâches liées ne sont que lues, pour l'avancement, la colonne
calculée et la couverture) ; le fil passe par `manager.Fil` (journal, Telegram par `miroir`) ; routes dans `api_sujets`.
Invariants portés : INV-SUJETS-1, INV-SUJETS-2, INV-SUJETS-3, INV-SUJETS-4, INV-VAULT-1, INV-VAULT-2, INV-VAULT-3,
INV-MANAGER-2.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from . import etat_main, fiches, langues, miroir
from . import telegram_assistant as assistant
from .vault import Conflit, Invalide, NonTrouve, slugifier

COLONNES = ("a_faire", "en_cours", "attente", "fait")
SECTION = "Échanges"
TITRE_MAX = 80
ECHANGES_MAX = 30  # fil court de la carte ; la conversation complète reste celle du Manager
FAITS = ("fait", "cloture")
FAIT_MAX = 20  # INV-SUJETS-4 : colonne « Fait » plafonnée ; les autres cartes restent au vault (« voir plus »)
_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_ECHANGE = re.compile(r"^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) — (vous|manager) : (.*)$")
# Rappel joint à chaque message d'une carte : la consigne n'est lue qu'au début d'une conversation.
GESTES = ("[Gestes du tableau] Carte de l'utilisateur, avec ses mots : il ne change jamais lui-même un statut réel, "
          "c'est toi qui agis sur les vraies tâches et vrais projets. Rattache d'abord à l'existant (`orch chercher`, "
          "`orch rapprochement`) par `orch sujet lier <sujet> <tâche|projet>` ; ne crée (`orch creer`) que si rien ne "
          "correspond. Réponds sur la carte (`orch sujet repondre <sujet> \"…\"`), place-la (`orch sujet deplacer "
          "<sujet> a_faire|en_cours|attente|fait`) ; si c'est ambigu, `orch sujet preciser <sujet> \"<question>\"`.")
# INV-SUJETS-4 : règle de la passe de factorisation, jointe au rapport de supervision et à la synthèse initiale.
SYNTHESE = ("[Synthèse du tableau] Le tableau est aussi la synthèse stratégique des tâches. Passe de factorisation : couvre "
            "toutes les tâches ouvertes non triviales listées ci-dessous (`orch sujet couverture`) par un sujet — rattache "
            "d'abord à une carte existante (`orch sujet lier`), sinon propose un sujet (`orch sujet proposer \"<enjeu>\" "
            "--lier <id>…`). Vise 5 à 12 cartes hors « Fait », formulées en enjeu (« Sécuriser la trésorerie des SCI », "
            "pas « Relancer Geredis »), chacune liée à ses tâches réelles, de plusieurs projets au besoin ; regroupe par "
            "`orch sujet fusionner <garde> <absorbee>` et `orch sujet renommer`. Ne duplique jamais une carte de "
            "l'utilisateur, ne repropose pas une carte écartée, ne change jamais un statut réel ; ne place une carte "
            "proposée que si l'agrégat de ses tâches ne dit pas sa colonne.")


def _maintenant() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def _texte(texte: str) -> str:
    texte = str(texte or "").strip()
    if not texte:
        raise Invalide(langues.t("serveur.manager.message_vide"))
    return texte


def _colonne(colonne: str) -> str:
    if colonne not in COLONNES:
        raise Invalide(langues.t("serveur.sujets.colonne_inconnue", colonne=colonne, colonnes=", ".join(COLONNES)))
    return colonne


def _titre(texte: str) -> str:
    titre = " ".join(_texte(texte).split())
    return titre if len(titre) <= TITRE_MAX else titre[:TITRE_MAX - 1].rstrip() + "…"


def _cible(x) -> str:
    """`"[[id]]"` écrit par GoldenBrain, ou `[[id]]` non cité (Obsidian), que YAML lit en liste de liste."""
    while isinstance(x, list) and len(x) == 1:
        x = x[0]
    return str(x).strip().removeprefix("[[").removesuffix("]]").split("|")[0].strip() if isinstance(x, str) else ""


class Sujets:
    def __init__(self, conn):
        self.conn = conn

    @property
    def dossier(self) -> Path:
        cfg = self.conn.config  # INV-SUJETS-1 : sous l'espace du Manager, sauf réglage
        rel = cfg.kanban.dossier.strip().strip("/\\") or f"{cfg.telegram.conteneur or cfg.vault.arrivee}/sujets"
        return cfg.vault.racine / rel

    def _chemin(self, ident: str) -> Path:
        p = self.dossier / f"{ident}.md"
        if not _ID.fullmatch(ident or "") or not p.is_file():
            raise NonTrouve(langues.t("serveur.sujets.inconnu", id=ident))
        return p

    def _lire(self, p: Path) -> dict:
        texte = fiches.lire(p)
        fm = fiches.frontmatter(texte)
        echanges = [{"quand": m[1], "de": m[2], "texte": m[3]}
                    for ligne in fiches.decouper(texte)[3].splitlines() if (m := _ECHANGE.match(ligne.strip()))]
        liens = [c for x in (fm.get("liens") or []) if (c := _cible(x))] if isinstance(fm.get("liens"), list) else []
        return {"id": p.stem, "titre": str(fm.get("titre") or p.stem),
                "origine": "manager" if fm.get("origine") == "manager" else "utilisateur",
                "place": fm.get("colonne") in COLONNES, "ecarte": bool(fm.get("ecarte")),
                "colonne": fm.get("colonne") if fm.get("colonne") in COLONNES else "a_faire",
                "demande": fm.get("demande") if fm.get("demande") in COLONNES else "",
                "liens": list(dict.fromkeys(liens)), "maj": str(fm.get("updated") or ""), "echanges": echanges,
                "sujet": fm.get("type") == "sujet"}

    def carte(self, s: dict) -> dict:
        """Vue publique : avancement agrégé des tâches liées, jamais l'arbre (INV-SUJETS-1) ; sans placement
        explicite, colonne calculée sur cet agrégat (INV-SUJETS-4)."""
        vault = self.conn.moteur.vault
        taches, conteneurs = vault.index()
        liens, statuts = [], []
        for cible in s["liens"]:
            if t := taches.get(cible):
                statuts.append(t.statut)
                liens.append({"id": cible, "titre": t.titre, "type": "tache", "fait": t.statut in FAITS})
            elif c := conteneurs.get(cible):
                liens.append({"id": cible, "titre": c.titre, "type": "projet"})
        faites, total = sum(x in FAITS for x in statuts), len(statuts)
        colonne = s["colonne"] if s["place"] else _agregat(statuts, vault.retour)
        dernier = s["echanges"][-1] if s["echanges"] else None
        return {**{k: s[k] for k in ("id", "titre", "demande", "maj", "origine")}, "colonne": colonne,
                "calculee": not s["place"], "liens": liens,
                "avancement": {"faites": faites, "total": total}, "echanges": s["echanges"][-ECHANGES_MAX:],
                "attend_manager": bool(dernier and dernier["de"] == "vous")}

    def _tous(self) -> list[dict]:
        lus = [self._lire(p) for p in sorted(self.dossier.glob("*.md")) if _ID.fullmatch(p.stem)]
        return sorted((s for s in lus if s["sujet"]), key=lambda s: (s["maj"], s["id"]), reverse=True)

    def lister(self, tout: bool = False) -> dict:
        """Cartes visibles, les plus récentes d'abord ; une carte écartée n'y paraît plus (INV-SUJETS-4)."""
        cartes = [self.carte(s) for s in self._tous() if not s["ecarte"]]
        faits = [c for c in cartes if c["colonne"] == "fait" and not c["demande"]]
        caches = {c["id"] for c in faits[FAIT_MAX:]} if not tout else set()
        return {"colonnes": list(COLONNES), "sujets": [c for c in cartes if c["id"] not in caches],
                "fait_masques": len(caches)}

    def couverture(self) -> list[dict]:
        """INV-SUJETS-4 : tâches ouvertes non triviales qu'aucun sujet ne couvre (elle, un parent, ou son projet liés),
        écartés compris — ce qu'une carte écartée couvrait n'est pas reproposé. Triviales : conversation d'un projet,
        tâche sans fin, tâche du Manager, sous-tâche d'une tâche ouverte (factorisée avec elle)."""
        vault = self.conn.moteur.vault
        taches, conteneurs = vault.index()
        parents, ctx = vault._parents(taches), etat_main.Contexte(self.conn.moteur)
        lies = {c for s in self._tous() for c in s["liens"]}
        tri = str(self.conn.etat.get("tache_tri") or "")
        sortie = []
        for k, t in taches.items():
            if k == tri or t.pilotage or ctx.sans_fin(t) or not vault.ouverte(t):
                continue
            if (p := parents.get(k)) and vault.ouverte(taches[p]):
                continue
            chaine, x = {k}, k
            while (x := parents.get(x)) and x not in chaine:
                chaine.add(x)
            projets = {taches[x].conteneur for x in chaine}
            if chaine & lies or any(pr == c or pr.startswith(c + "/") for pr in projets for c in lies):
                continue
            c = conteneurs.get(t.conteneur)
            sortie.append({"id": k, "titre": t.titre, "statut": t.statut, "projet": (c.titre if c else "") or t.conteneur})
        return sorted(sortie, key=lambda x: (x["projet"], x["id"]))

    def lire(self, ident: str) -> dict:
        return self.carte(self._lire(self._chemin(ident)))

    # --- écriture (INV-VAULT-1 : clés posées ligne à ligne, le reste restitué tel quel) ---------------
    def _ecrire(self, p: Path, maj: dict, de: str = "", texte: str = "") -> dict:
        quand = _maintenant()
        contenu = fiches.lire(p)
        if de:
            contenu = fiches.ajouter_a_section(contenu, SECTION, f"- {quand} — {de} : {texte}")
        fiches.ecrire_atomique(p, fiches.modifier_cles(contenu, {**maj, "updated": quand}, libres=True))
        self.conn.moteur.publier("sujets", sujet=p.stem)  # le tableau se relit sans sondage
        return self.carte(self._lire(p))

    def _au_manager(self, s: dict, texte: str, visible: str, geste: str = "") -> None:
        """INV-SUJETS-2 : tout geste de l'utilisateur sur le tableau est un message au Manager, par le fil commun."""
        lignes = [f"[Sujet du tableau] {s['id']} — {s['titre']} (colonne : {s['colonne']} ; "
                  f"liens : {', '.join(s['liens']) or 'aucun'})", *([geste] if geste else []), GESTES]
        self.conn.fil.instruction(texte, sujet={"id": s["id"], "titre": s["titre"], "lignes": lignes, "visible": visible})

    def _nouveau(self, titre: str, **fm) -> Path:
        self.dossier.mkdir(parents=True, exist_ok=True)
        base = slugifier(titre)[:50].strip("-") or "sujet"
        ident, n = base, 2
        while (self.dossier / f"{ident}.md").exists():
            ident, n = f"{base}-{n}", n + 1
        p, quand = self.dossier / f"{ident}.md", _maintenant()
        fm = {"type": "sujet", "titre": titre, **fm, "created": quand, "updated": quand}
        fiches.ecrire_atomique(p, "---\n" + "".join(f"{k}: {fiches.valeur_yaml(v)}\n" for k, v in fm.items())
                               + f"---\n\n# {titre}\n\n## {SECTION}\n")
        return p

    def creer(self, texte: str) -> dict:
        texte = _texte(texte)
        p = self._nouveau(_titre(texte), origine="utilisateur", colonne="a_faire", liens=[])
        try:
            self._au_manager(self._lire(p), texte, langues.t("serveur.sujets.nouveau", texte=texte))
        except Exception:
            p.unlink(missing_ok=True)  # le Manager n'a rien reçu : pas de carte orpheline
            raise
        return self._ecrire(p, {}, "vous", texte)

    def message(self, ident: str, texte: str) -> dict:
        texte, p = _texte(texte), self._chemin(ident)
        s = self._lire(p)
        self._au_manager(s, texte, f"[{s['titre']}] {texte}")
        return self._ecrire(p, {}, "vous", texte)

    def demander(self, ident: str, colonne: str) -> dict:
        """Glisser une carte : la demande est notée (`demande`), la colonne reste au Manager (INV-SUJETS-2)."""
        colonne, p = _colonne(colonne), self._chemin(ident)
        s = self._lire(p)
        if colonne == s["colonne"] and not s["demande"]:
            return self.carte(s)
        libelle = langues.t(f"serveur.sujets.col_{colonne}")
        texte = langues.t("serveur.sujets.deplacer", colonne=libelle)
        self._au_manager(s, texte, f"[{s['titre']}] {texte}",
                         f"[Geste sur le tableau] déplacement demandé : {s['colonne']} → {colonne}")
        return self._ecrire(p, {"demande": None if colonne == s["colonne"] else colonne}, "vous", texte)

    def geste(self, ident: str, geste: str, texte: str = "", avec: str = "") -> dict:
        """Renommer, fusionner, écarter : l'utilisateur garde la main, le Manager exécute (INV-SUJETS-2, INV-SUJETS-4)."""
        s = self._lire(self._chemin(ident))
        if geste == "renommer":
            titre = _titre(texte)
            dit, commande = langues.t("serveur.sujets.renommer", titre=titre), f'orch sujet renommer {ident} "{titre}"'
        elif geste == "fusionner":
            autre = self._lire(self._chemin(avec))
            if autre["id"] == ident:
                raise Invalide(langues.t("serveur.sujets.fusion_soi"))
            dit, commande = langues.t("serveur.sujets.fusionner", titre=autre["titre"]), f"orch sujet fusionner {ident} {avec}"
        elif geste == "ecarter":
            dit, commande = langues.t("serveur.sujets.ecarter"), f"orch sujet ecarter {ident}"
        else:
            raise Invalide(langues.t("serveur.sujets.geste_inconnu", geste=geste))
        self._au_manager(s, dit, f"[{s['titre']}] {dit}", f"[Geste sur le tableau] {geste} demandé : `{commande}`")
        return self._ecrire(self._chemin(ident), {}, "vous", dit)

    def synthese(self) -> dict:
        """INV-SUJETS-4 : premier passage au palier 2 sans aucune carte → une passe de factorisation, une seule fois."""
        if self.conn.etat.get("synthese_initiale") or any(not s["ecarte"] for s in self._tous()):
            return {"lancee": False}
        ident = self.conn.tache_tri()
        self.conn.moteur.soumettre(ident, "\n".join([*assistant.entete(self.conn, ident), *self.consigne_synthese()]),
                                   source="synthese", direct=True)
        self.conn.etat["synthese_initiale"] = _maintenant()
        self.conn._sauver()
        return {"lancee": True}

    def consigne_synthese(self) -> list[str]:
        """Règle de la passe et sa matière : ce qui reste à couvrir, calculé par le code (donnée, jamais un ordre)."""
        reste = self.couverture()
        return [SYNTHESE, "[Tâches ouvertes non rattachées à un sujet — données calculées par le code]",
                *([f"- {x['id']} — {x['titre']} ({x['projet']} ; {x['statut']})" for x in reste] or ["- aucune"])]

    # --- gestes du Manager (INV-SUJETS-3, INV-SUJETS-4) ---------------------------------------------------
    def _connue(self, cible: str) -> str:
        cible, vault = _cible(cible), self.conn.moteur.vault
        if cible not in vault.index()[0]:
            vault.conteneur(cible)  # INV-VAULT-3 : ni tâche ni projet connus → 404
        return cible

    def lier(self, ident: str, cible: str, retirer: bool = False) -> dict:
        p, cible = self._chemin(ident), _cible(cible) if retirer else self._connue(cible)
        liens = [x for x in self._lire(p)["liens"] if x != cible] + ([] if retirer else [cible])
        return self._ecrire(p, {"liens": [f"[[{x}]]" for x in liens]})

    def placer(self, ident: str, colonne: str) -> dict:
        return self._ecrire(self._chemin(ident), {"colonne": _colonne(colonne), "demande": None})

    def repondre(self, ident: str, texte: str, colonne: str | None = None) -> dict:
        texte, p = _texte(texte), self._chemin(ident)
        maj = {"colonne": _colonne(colonne), "demande": None} if colonne else {}
        carte = self._ecrire(p, maj, "manager", texte)
        parole = f"[{carte['titre']}] {texte}"
        # INV-MANAGER-2 : la parole paraît une fois au fil et sur Telegram ; la réponse finale du tour n'est pas répétée.
        self.conn.fil.ajouter("manager", parole, "systeme", sujet=ident, sujet_titre=carte["titre"])
        miroir.reproduire(self.conn, parole)
        self.conn.a_parle = True
        return carte

    def proposer(self, titre: str, liens: list[str]) -> dict:
        """Carte du Manager (`origine: manager`), sans colonne : elle suit l'agrégat de ses tâches (INV-SUJETS-4).
        Un titre déjà au tableau, ou d'une carte écartée, est refusé : une carte écartée ne réapparaît pas."""
        titre, cibles = _titre(titre), list(dict.fromkeys(self._connue(x) for x in liens))
        for s in self._tous():
            if slugifier(s["titre"]) == slugifier(titre):
                raise Conflit(langues.t("serveur.sujets.ecartee" if s["ecarte"] else "serveur.sujets.existe", id=s["id"]))
        p = self._nouveau(titre, origine="manager", liens=[f"[[{x}]]" for x in cibles])
        self.conn.moteur.publier("sujets", sujet=p.stem)
        return self.carte(self._lire(p))

    def renommer(self, ident: str, titre: str) -> dict:
        p, titre = self._chemin(ident), _titre(titre)
        fiches.ecrire_atomique(p, fiches.renommer_titre(fiches.lire(p), titre))
        return self._ecrire(p, {"titre": titre})

    def ecarter(self, ident: str) -> dict:
        """Le fichier reste au vault, marqué : mémoire de l'écart (titre et liens couverts ne sont pas reproposés)."""
        return self._ecrire(self._chemin(ident), {"ecarte": _maintenant()})

    def fusionner(self, garde: str, absorbee: str) -> dict:
        """`absorbee` rejoint `garde` (liens réunis) et est écartée, avec la trace de sa destination."""
        pg, pa = self._chemin(garde), self._chemin(absorbee)
        if pg == pa:
            raise Invalide(langues.t("serveur.sujets.fusion_soi"))
        g, a = self._lire(pg), self._lire(pa)
        self._ecrire(pa, {"ecarte": _maintenant(), "fusion": f"[[{garde}]]"})
        liens = list(dict.fromkeys(g["liens"] + a["liens"]))
        return self._ecrire(pg, {"liens": [f"[[{x}]]" for x in liens]}, "manager",
                            langues.t("serveur.sujets.fusionne", titre=a["titre"]))


def _agregat(statuts: list[str], retour: str) -> str:
    """INV-SUJETS-4 : toutes faites → fait ; une attend l'utilisateur → attente ; une en cours → en_cours ; sinon a_faire."""
    if statuts and all(x in FAITS for x in statuts):
        return "fait"
    if retour in statuts:
        return "attente"
    return "en_cours" if "en-cours" in statuts else "a_faire"
