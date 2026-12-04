"""Workflow « push » entre tâches : relais et contrôle.

Rôle : quand une tâche se conclut « terminée », réveiller les tâches qu'elle désigne. `relais: [B]` : B reçoit
la consigne de relais, le résumé de la conclusion et les documents produits, puis part. `controle_par: [B]` : la
tâche ne se termine pas, elle attend la décision de B (`valider` : terminée, ses relais partent ; `refuser` :
renvoyée corriger avec les remarques, au plus `[workflow] max_allers_retours` fois, puis à l'humain). Plusieurs
entrées vers B : un seul message quand toutes ses sources ont livré (`relais_mode: chacun` : à chaque entrée).
Frontières : ne lance rien hors `moteur.soumettre` ; n'écrit au vault que par `Vault` (statut, « Traces ») ;
état dans `<donnees>/etat/workflow.json`. Branché sur la vigie (fin et début des tours lus sur le flux, rattrapage
à chaque veille, sans planificateur propre) et sur la conclusion du moteur (`intercepter`). Lecture pour l'API
et la fiche : `vue`, `graphe` (`workflow_vue`).
Invariants portés : INV-WORKFLOW-2 (un seul déclenchement par conclusion, survit au redémarrage), INV-WORKFLOW-3
(contrôle : attente nommée, décision, plafond), INV-WORKFLOW-4 (plusieurs entrées), INV-WORKFLOW-5 (échec,
destinataire humain ou fermé).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import sys

from . import documents, executant, fiches, langues, liens
from .config import RACINE_DEPOT
from .vault import ErreurOrch, Invalide, NonTrouve, Conflit

log = logging.getLogger(__name__)

CONCLUES = ("fait", "cloture")  # « terminée » ; `abandonne` n'est pas une livraison
FERMEES = ("cloture", "abandonne")  # destinataire qui ne se réveille plus (`fait` se rouvre par un message)
SANS_FIN = ("permanente", "recurrente", "routine")  # INV-EXEC-7 : jamais retenues au contrôle
OCCUPEE = ("en_cours", "en_file", "en_pause")
A_ENVOYER, ENVOYE, CORRECTION, A_REGARDER = "a_envoyer", "envoye", "correction", "a_regarder"
NATURES_DOC = ("cree", "modifie", "manuel")
BORNE_RESUME, MAX_DOCS = 1500, 15


def _maintenant() -> str:
    return f"{dt.datetime.now():%Y-%m-%d %H:%M}"


def orch() -> str:
    """Même commande que le gabarit des consignes (`{orch}`)."""
    return f'"{sys.executable}" "{(RACINE_DEPOT / "orch.py").as_posix()}"'


def de(moteur):
    """Le moteur du workflow, branché par la vigie ; None sur un moteur nu (tests)."""
    return getattr(getattr(moteur, "vigie", None), "workflow", None)


def intercepter(moteur, ident: str, statut: str) -> str:
    """Point de branchement de `Moteur._conclure` : statut à poser (INV-WORKFLOW-3)."""
    w = de(moteur)
    return w.retenir(ident, statut) if w else statut


class Workflow:
    def __init__(self, moteur):
        self.m = moteur
        self.vault = moteur.vault
        self.chemin = moteur.config.donnees / "etat" / "workflow.json"
        self._etat: dict | None = None

    # --- état persistant (INV-WORKFLOW-2) -----------------------------------------------
    @property
    def etat(self) -> dict:
        if self._etat is None:
            try:
                e = json.loads(self.chemin.read_text("utf-8"))
            except (OSError, ValueError):
                e = {}
            e = e if isinstance(e, dict) else {}
            for cle in ("vus", "controle", "entrees", "aretes"):
                e[cle] = e.get(cle) if isinstance(e.get(cle), dict) else {}
            self._etat = e
        return self._etat

    def _sauver(self) -> None:
        try:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            fiches.ecrire_atomique(self.chemin, json.dumps(self.etat, ensure_ascii=False))
        except OSError as e:
            log.warning("état du workflow non persisté : %s", e)

    @property
    def max(self) -> int:
        return int(self.m.config.workflow.max_allers_retours)

    # --- lecture du graphe ------------------------------------------------------------
    def _taches(self) -> dict:
        return self.vault.index()[0]

    @staticmethod
    def _cibles(taches: dict, ident: str, cle: str) -> list[str]:
        return [c for c in liens.ids(taches[ident].fm, cle) if c in taches and c != ident]

    @staticmethod
    def sources(taches: dict, b: str) -> list[tuple[str, str]]:
        """(source, type) des arêtes qui arrivent à `b`."""
        return [(k, cle) for cle in liens.FLUX for k, cs in liens.flux(taches, cle).items() if b in cs]

    def _ouverte(self, t) -> bool:
        return t.statut in self.vault.cfg.statuts_ouverts

    def controleurs(self, taches: dict, ident: str) -> list[str]:
        return [c for c in self._cibles(taches, ident, "controle_par") if taches[c].statut not in FERMEES]

    @staticmethod
    def mode(t) -> str:
        return "chacun" if str(t.fm.get("relais_mode") or "").strip().lower() == "chacun" else "tous"

    def _arete(self, a: str, b: str, type_: str, etat: str) -> None:
        self.etat["aretes"][f"{a}>{b}>{type_}"] = etat

    def etat_arete(self, a: str, b: str, type_: str) -> str | None:
        return self.etat["aretes"].get(f"{a}>{b}>{type_}")

    def _tracer(self, ident: str, ligne: str) -> None:
        try:
            self.vault.consigner(ident, "Traces", f"- {_maintenant()} — {ligne}")
        except ErreurOrch:
            pass

    # --- branchements -----------------------------------------------------------------
    def retenir(self, ident: str, statut: str) -> str:
        """INV-WORKFLOW-3 : une tâche contrôlée qui se déclare terminée reste ouverte, en attente de son contrôleur."""
        if statut != "fait":
            return statut
        try:
            taches = self._taches()
            t = taches[ident]
        except (ErreurOrch, KeyError):
            return statut
        if str(t.fm.get("nature") or "") in SANS_FIN or not self.controleurs(taches, ident):
            return statut
        rec = self.etat["controle"].setdefault(ident, {"refus": 0})
        rec["etat"] = A_ENVOYER
        self._sauver()
        return "en-cours"

    def noter(self, e: dict) -> None:
        """Événement du moteur, lu par la vigie ; ne lève jamais (la vigie continue)."""
        ident = e.get("tache")
        try:
            if e.get("type") == "tour_debut" and self.etat["vus"].get(ident) == "close":
                self.etat["vus"][ident] = "ouverte"  # nouvelle conclusion possible (INV-WORKFLOW-2)
                self._sauver()
            elif e.get("type") == "tour_fin" and ident:
                if e.get("statut") == "fait":
                    self.conclue(ident)
                elif (self.etat["controle"].get(ident) or {}).get("etat") == A_ENVOYER:
                    self._demander_controle(ident)
        except Exception:  # INV-EXEC-6 : jamais de mort silencieuse de l'écoute
            log.exception("workflow : événement %s de %s", e.get("type"), ident)

    def reconcilier(self) -> None:
        """Rattrapage (veille de la vigie) : conclusion sans fin de tour vue (serveur arrêté, statut posé à la main),
        contrôle à demander, entrées prêtes à partir. Une tâche vue pour la première fois n'a rien à rattraper."""
        try:
            self._reconcilier()
        except Exception:
            log.exception("workflow : rattrapage")

    def _reconcilier(self) -> None:
        taches, vus, change = self._taches(), self.etat["vus"], False
        for k, t in taches.items():
            if not any(liens.ids(t.fm, c) for c in liens.FLUX) or self.m.etat_de(k) in OCCUPEE:
                continue
            if (self.etat["controle"].get(k) or {}).get("etat") == A_ENVOYER and self._ouverte(t):
                self._demander_controle(k)
            if self._ouverte(t):
                change |= vus.get(k) != "ouverte"
                vus[k] = "ouverte"
            elif vus.get(k) == "ouverte" and t.statut in CONCLUES:
                self.conclue(k)
            elif vus.get(k) != "close":
                vus[k], change = "close", True
                self.etat["controle"].pop(k, None)
        if change:
            self._sauver()
        for b in list(self.etat["entrees"]):
            self._partir_si_pret(b)

    # --- conclusion et livraison --------------------------------------------------------
    def conclue(self, ident: str) -> None:
        """INV-WORKFLOW-2 : la conclusion « terminée » de `ident` part une fois vers chacun de ses relais."""
        if self.etat["vus"].get(ident) == "close":
            return
        self.etat["vus"][ident] = "close"
        self.etat["controle"].pop(ident, None)
        self._sauver()
        taches = self._taches()
        if ident in taches:
            for b in self._cibles(taches, ident, "relais"):
                self._livrer(ident, b, "relais")
        self.m.publier("arbre")

    def _demander_controle(self, ident: str) -> None:
        rec = self.etat["controle"][ident]
        rec["etat"] = ENVOYE
        self._sauver()
        taches = self._taches()
        ctrl = self.controleurs(taches, ident) if ident in taches else []
        if not ctrl:  # contrôleur retiré entre-temps : rien ne retient plus la tâche
            self._accorder(ident, "")
            return
        for b in ctrl:
            self._livrer(ident, b, "controle")
        self.m.publier("arbre")

    def _resume(self, t) -> str:
        f = t.fiche
        texte = " ".join(str(f.get("resultat") or f.get("fait") or f.get("situation") or "").split())
        return texte[:BORNE_RESUME]

    def _documents(self, ident: str) -> list[str]:
        rec = documents.lire(self.m.config, ident)
        return [e["chemin"] for e in rec.get("entrees") or [] if e.get("nature") in NATURES_DOC][:MAX_DOCS]

    def _livrer(self, a: str, b: str, type_: str) -> None:
        taches = self._taches()
        if a not in taches or b not in taches:
            return
        ta, tb = taches[a], taches[b]
        if tb.statut in FERMEES:  # INV-WORKFLOW-5
            self._tracer(a, langues.t("serveur.workflow.non_transmis", titre=tb.titre))
            return
        self._arete(a, b, type_, "declenche")
        entree = {"type": type_, "titre": ta.titre, "resume": self._resume(ta), "documents": self._documents(a),
                  "consigne": " ".join(str(ta.fm.get("consigne_relais") or "").split())}
        if executant.humain(tb):  # INV-WORKFLOW-5 : une tâche de l'humain ne lance aucun agent
            cle = "serveur.workflow.controle_recu" if type_ == "controle" else "serveur.workflow.recu"
            self._sauver()
            self._tracer(b, langues.t(cle, titre=ta.titre, resume=entree["resume"][:300] or "—"))
            return
        self.etat["entrees"].setdefault(b, {})[a] = entree  # INV-WORKFLOW-4 : une entrée par source et par cycle
        self._sauver()
        self._partir_si_pret(b)

    def attendues(self, taches: dict, b: str) -> list[str]:
        """Sources dont B attend la livraison de ce cycle : celles déjà livrées et celles encore ouvertes."""
        recues = self.etat["entrees"].get(b) or {}
        return list(dict.fromkeys(s for s, _ in self.sources(taches, b) if s in recues or self._ouverte(taches[s])))

    def _partir_si_pret(self, b: str) -> None:
        taches = self._taches()
        recues = self.etat["entrees"].get(b) or {}
        if b not in taches or not recues:
            self.etat["entrees"].pop(b, None)
            return
        if self.mode(taches[b]) == "tous" and any(s not in recues for s in self.attendues(taches, b)):
            return  # INV-WORKFLOW-4 : B part quand toutes ses sources ont livré
        self.etat["entrees"].pop(b)
        self._sauver()
        try:
            self.m.soumettre(b, self.message(recues), source=next(iter(recues)))
        except ErreurOrch as err:
            for a in recues:
                self._tracer(a, langues.t("serveur.workflow.echec_envoi", titre=taches[b].titre, erreur=str(err)))
        self.m.publier("arbre")

    @staticmethod
    def message(recues: dict) -> str:
        blocs = [langues.t("serveur.workflow.entete", n=len(recues))]
        for a, e in recues.items():
            cle = "serveur.workflow.entree_controle" if e["type"] == "controle" else "serveur.workflow.entree_relais"
            lignes = [f"## {langues.t(cle, titre=e['titre'], id=a, orch=orch())}"]
            if e.get("consigne"):
                lignes.append(langues.t("serveur.workflow.consigne", texte=e["consigne"]))
            lignes.append(langues.t("serveur.workflow.resume", texte=e.get("resume") or "—"))
            docs = "".join(f"\n- {d}" for d in e.get("documents") or []) or " " + langues.t("serveur.workflow.aucun_document")
            lignes.append(langues.t("serveur.workflow.documents", liste=docs))
            blocs.append("\n".join(lignes))
        return "\n\n".join(blocs) + "\n\n" + langues.consigne_langue()

    # --- décisions du contrôle (INV-WORKFLOW-3) ---------------------------------------------
    def _decision(self, ident: str, par: str) -> dict:
        t = self.vault.tache(ident)
        rec = self.etat["controle"].get(ident)
        if not rec or rec.get("etat") not in (A_ENVOYER, ENVOYE, A_REGARDER):
            raise Conflit(langues.t("serveur.workflow.pas_en_controle", titre=t.titre))
        if par and par not in liens.ids(t.fm, "controle_par"):
            raise Conflit(langues.t("serveur.workflow.pas_controleur", titre=par, cible=t.titre))
        return rec

    def _qui(self, par: str) -> str:
        if not par:
            return langues.t("serveur.workflow.vous")
        try:
            return f"« {self.vault.tache(par).titre} »"
        except NonTrouve:
            return par

    def valider(self, ident: str, par: str = "") -> None:
        """Validé (par le contrôleur `par` ou par l'humain) : terminée, puis ses relais partent."""
        self._decision(ident, par)
        self._accorder(ident, par)

    def _accorder(self, ident: str, par: str) -> None:
        for b in liens.ids(self.vault.tache(ident).fm, "controle_par"):
            if self.etat_arete(ident, b, "controle") or b == par:
                self._arete(ident, b, "controle", "valide")
        self.etat["controle"].pop(ident, None)
        self._sauver()
        self._tracer(ident, langues.t("serveur.workflow.valide_ligne", qui=self._qui(par)))
        self.vault.poser_statut(ident, "fait")  # écrit par le moteur, sur décision du contrôle (INV-EXEC-5)
        self.conclue(ident)

    def refuser(self, ident: str, remarques: str, par: str = "") -> None:
        """Refusé : renvoyé corriger avec les remarques ; au-delà du plafond, « à regarder » par l'humain.
        Un refus humain renvoie toujours et remet le compte à zéro."""
        remarques = " ".join((remarques or "").split())
        if not remarques:
            raise Invalide(langues.t("serveur.workflow.remarques_requises"))
        rec = self._decision(ident, par)
        for b in [par] if par else liens.ids(self.vault.tache(ident).fm, "controle_par"):
            self._arete(ident, b, "controle", "refuse")
        rec["refus"] = int(rec.get("refus") or 0) + 1 if par else 0
        qui = self._qui(par)
        if par and rec["refus"] > self.max:
            rec["etat"] = A_REGARDER
            self._sauver()
            self._tracer(ident, langues.t("serveur.workflow.plafond_ligne", n=rec["refus"], max=self.max, qui=qui,
                                          remarques=remarques[:500]))
            self.vault.poser_statut(ident, self.vault.retour)
            self.m.publier("arbre")
            return
        rec["etat"] = CORRECTION
        self._sauver()
        self._tracer(ident, langues.t("serveur.workflow.refus_ligne", n=rec["refus"], max=self.max, qui=qui,
                                      remarques=remarques[:500]))
        t = self.vault.tache(ident)
        if not executant.humain(t):
            self.m.soumettre(ident, langues.t("serveur.workflow.refus_message", qui=qui, n=rec["refus"], max=self.max,
                                              remarques=remarques), source=par)
        self.m.publier("arbre")

    # --- lecture pour l'état de la main et la fiche --------------------------------------
    def attente_controle(self, ident: str) -> list[str]:
        """Titres des contrôleurs attendus : la tâche est « En attente de validation par … »."""
        if (self.etat["controle"].get(ident) or {}).get("etat") not in (A_ENVOYER, ENVOYE):
            return []
        taches = self._taches()
        return [taches[c].titre for c in self.controleurs(taches, ident)] if ident in taches else []

    def a_regarder(self, ident: str) -> int:
        rec = self.etat["controle"].get(ident) or {}
        return int(rec.get("refus") or 0) if rec.get("etat") == A_REGARDER else 0
