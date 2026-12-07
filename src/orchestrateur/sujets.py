"""Sujets du palier 2 : cartes de conversation entre l'utilisateur et le Manager.

Rôle : un sujet est une demande formulée par l'utilisateur, avec ses mots ; il peut couvrir 0..n tâches
ou projets réels, que le Manager lui rattache. Un fichier Markdown par sujet dans le vault (`[kanban]
dossier`) : frontmatter minimal (`type: sujet`, `titre`, `colonne`, `demande`, `liens`, `created`,
`updated`) et section `## Échanges`, une ligne par message. Gestes de l'utilisateur (créer, écrire,
déplacer) : un message au Manager par le fil commun. Gestes du Manager (lier, placer, répondre,
préciser) : écriture du sujet, et sa parole au fil.
Frontières : aucun statut de tâche n'est écrit ici (les tâches liées ne sont que lues, pour
l'avancement) ; le fil passe par `manager.Fil` (journal, Telegram par `miroir`) ; routes dans `api_sujets`.
Invariants portés : INV-SUJETS-1, INV-SUJETS-2, INV-SUJETS-3, INV-VAULT-1, INV-VAULT-2, INV-VAULT-3,
INV-MANAGER-2.
"""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from . import fiches, langues, miroir
from .vault import Invalide, NonTrouve, slugifier

COLONNES = ("a_faire", "en_cours", "attente", "fait")
SECTION = "Échanges"
TITRE_MAX = 80
ECHANGES_MAX = 30  # fil court de la carte ; la conversation complète reste celle du Manager
FAITS = ("fait", "cloture")
_ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_ECHANGE = re.compile(r"^- (\d{4}-\d{2}-\d{2} \d{2}:\d{2}) — (vous|manager) : (.*)$")
# Rappel joint à chaque message d'une carte : la consigne n'est lue qu'au début d'une conversation.
GESTES = ("[Gestes du tableau] Carte de l'utilisateur, avec ses mots : il ne change jamais lui-même un statut réel, "
          "c'est toi qui agis sur les vraies tâches et vrais projets. Rattache d'abord à l'existant (`orch chercher`, "
          "`orch rapprochement`) par `orch sujet lier <sujet> <tâche|projet>` ; ne crée (`orch creer`) que si rien ne "
          "correspond. Réponds sur la carte (`orch sujet repondre <sujet> \"…\"`), place-la (`orch sujet deplacer "
          "<sujet> a_faire|en_cours|attente|fait`) ; si c'est ambigu, `orch sujet preciser <sujet> \"<question>\"`.")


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
                "colonne": fm.get("colonne") if fm.get("colonne") in COLONNES else "a_faire",
                "demande": fm.get("demande") if fm.get("demande") in COLONNES else "",
                "liens": list(dict.fromkeys(liens)), "maj": str(fm.get("updated") or ""), "echanges": echanges,
                "sujet": fm.get("type") == "sujet"}

    def carte(self, s: dict) -> dict:
        """Vue publique : avancement agrégé des tâches liées, jamais l'arbre (INV-SUJETS-1)."""
        taches, conteneurs = self.conn.moteur.vault.index()
        liens, faites, total = [], 0, 0
        for cible in s["liens"]:
            if t := taches.get(cible):
                total, faites = total + 1, faites + (t.statut in FAITS)
                liens.append({"id": cible, "titre": t.titre, "type": "tache", "fait": t.statut in FAITS})
            elif c := conteneurs.get(cible):
                liens.append({"id": cible, "titre": c.titre, "type": "projet"})
        dernier = s["echanges"][-1] if s["echanges"] else None
        return {**{k: s[k] for k in ("id", "titre", "colonne", "demande", "maj")}, "liens": liens,
                "avancement": {"faites": faites, "total": total}, "echanges": s["echanges"][-ECHANGES_MAX:],
                "attend_manager": bool(dernier and dernier["de"] == "vous")}

    def lister(self) -> dict:
        lus = [self._lire(p) for p in sorted(self.dossier.glob("*.md")) if _ID.fullmatch(p.stem)]
        lus = sorted((s for s in lus if s["sujet"]), key=lambda s: (s["maj"], s["id"]), reverse=True)
        return {"colonnes": list(COLONNES), "sujets": [self.carte(s) for s in lus]}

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

    def creer(self, texte: str) -> dict:
        texte = _texte(texte)
        titre = " ".join(texte.split())
        titre = titre if len(titre) <= TITRE_MAX else titre[:TITRE_MAX - 1].rstrip() + "…"
        self.dossier.mkdir(parents=True, exist_ok=True)
        base = slugifier(titre)[:50].strip("-")
        ident, n = base, 2
        while (self.dossier / f"{ident}.md").exists():
            ident, n = f"{base}-{n}", n + 1
        p, quand = self.dossier / f"{ident}.md", _maintenant()
        fm = {"type": "sujet", "titre": titre, "colonne": "a_faire", "liens": [], "created": quand, "updated": quand}
        fiches.ecrire_atomique(p, "---\n" + "".join(f"{k}: {fiches.valeur_yaml(v)}\n" for k, v in fm.items())
                               + f"---\n\n# {titre}\n\n## {SECTION}\n")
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

    # --- gestes du Manager (INV-SUJETS-3) ----------------------------------------------------------------
    def lier(self, ident: str, cible: str, retirer: bool = False) -> dict:
        p, cible = self._chemin(ident), _cible(cible)
        vault = self.conn.moteur.vault
        if not retirer and cible not in vault.index()[0]:
            vault.conteneur(cible)  # INV-VAULT-3 : ni tâche ni projet connus → 404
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
