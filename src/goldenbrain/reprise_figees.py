"""Reprise des tâches figées : une tâche IA laissée sans agent, ou en erreur, est renvoyée seule à l'IA.

Rôle : à chaque passage de la veille de la vigie (au plus une fois par minute), repérer les tâches que
l'écran dit « renvoyez-la à l'IA » sans qu'aucun mécanisme ne s'en charge — `en-cours` sans agent ni
attente, tour interrompu dont la reprise d'office s'est perdue, tâche bloquée par un tour en erreur — et
les renvoyer à l'IA avec le motif exact et la consigne de reprendre, contourner l'obstacle et conclure.
Au plus `[reprise] max_par_jour` relances par tâche sur 24 h, `delai_min` minutes après sa dernière
activité ; au-delà, « reprise abandonnée, à regarder » (lecture `etat_main`) et une ligne dans la fiche.
Compteurs persistés dans `<donnees>/etat/reprises_figees.json`.
Frontières : aucun harnais lancé ici (tout passe par `Moteur.soumettre`, donc par la file et les créneaux de
`[simultanes]`) ; aucun planificateur propre (appelé par `Vigie.veiller_une_fois`) ; écriture vault limitée
à une ligne ajoutée par `consigner`. Jamais une tâche humaine, de pilotage, permanente ou routine, à
valider, en attente nommée, verrouillée, ni arrêtée par l'humain (statut de retour, lu « interrompu »).
Invariants portés : INV-REPRISE-3, INV-EXECUTANT-1, INV-VAULT-1, INV-VERROU-2 (seul un état `inactif`, ou
`interrompu` sans reprise attendue, est candidat : une file ou un tour vivant ne l'est jamais).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time

from . import echecs, etat_main, executant, langues, reseau
from .vault import ErreurOrch

log = logging.getLogger(__name__)
JOUR_S = 86400.0
PAS_S = 60.0  # une passe par minute au plus : la lecture de toutes les tâches n'est pas gratuite
SECTION = "Traces"
MOTIFS = ("muette", "interrompu", "echec")  # lectures « renvoyez-la à l'IA » que rien ne reprend seul
MESSAGE = ("[GoldenBrain — reprise automatique] Ton travail sur cette tâche s'est arrêté sans conclusion. "
           "Motif exact : {motif}. Reprends là où tu t'es arrêté, sans refaire ce qui est déjà fait. Si "
           "l'obstacle tient encore, cherche un contournement (autre outil, autre méthode, découpage, attente "
           "puis nouvel essai) plutôt que d'échouer de nouveau ; puis conclus le tour par ta fiche.")


class RepriseFigees:
    def __init__(self, moteur, horloge=time.time, monotone=time.monotonic):
        self.m, self.horloge, self.monotone = moteur, horloge, monotone
        self._etat: dict[str, dict] | None = None
        self._prochaine = 0.0

    @property
    def cfg(self):
        return self.m.config.reprise

    # --- persistance -----------------------------------------------------------------------
    @property
    def chemin(self):
        return self.m.config.donnees / "etat" / "reprises_figees.json"

    @property
    def etat(self) -> dict[str, dict]:
        if self._etat is None:
            try:
                self._etat = json.loads(self.chemin.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._etat = {}
        return self._etat

    def _ecrire(self) -> None:
        try:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.chemin.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.etat, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.chemin)
        except OSError as e:
            log.warning("compteur de reprises non écrit : %s", e)

    @staticmethod
    def _activite(t) -> float:
        try:
            return t.chemin.stat().st_mtime
        except OSError:
            return 0.0

    def abandonnee(self, t) -> bool:
        """INV-REPRISE-3 : plafond atteint et rien n'a bougé depuis (une activité sur la fiche — geste
        humain, tour — lève l'abandon)."""
        rec = self.etat.get(t.id)
        if not rec or not rec.get("abandon"):
            return False
        if self._activite(t) > float(rec["abandon"]) + 1:
            self.etat.pop(t.id, None)
            self._ecrire()
            return False
        return True

    # --- passe -----------------------------------------------------------------------------
    async def examiner_si_du(self) -> list[str]:
        cfg = getattr(getattr(self.m, "config", None), "reprise", None)  # moteur nu des essais de la vigie
        if not (cfg and cfg.auto) or self.monotone() < self._prochaine:
            return []
        self._prochaine = self.monotone() + PAS_S
        return await self.examiner()

    async def examiner(self) -> list[str]:
        """Une passe : rend les tâches relancées."""
        if not self.cfg.auto:
            return []
        ctx, relancees = etat_main.Contexte(self.m), []
        for ident, t in list(ctx.taches.items()):
            try:
                if (motif := self._candidat(ctx, t)) is None or not await self._reseau_present(t, motif):
                    continue
                if self._relancer(t, motif):
                    relancees.append(ident)
            except Exception as e:  # noqa: BLE001 — INV-EXEC-6 : une tâche n'arrête pas la passe
                log.warning("reprise de la tâche figée %s impossible : %s", ident, e)
        return relancees

    def _candidat(self, ctx, t) -> str | None:
        """Le motif à transmettre si la tâche est figée et relançable maintenant ; sinon None."""
        if t.pilotage or t.verrouille or executant.humain(t) or ctx.sans_fin(t) or t.id in ctx.routines:
            return None  # INV-EXECUTANT-1, INV-MAIN-6 ; une routine attend son prochain passage
        lu = etat_main.lire(self.m, t, ctx)
        if not lu or lu["motif"] not in MOTIFS or t.statut not in ("en-cours", "bloque"):
            return None
        if lu["motif"] != "echec" and t.statut != "en-cours":
            return None  # interrompu au statut de retour = arrêt demandé par l'humain (INV-REPRISE-1)
        if lu["motif"] == "muette" and not (t.fm.get("session") or t.id in self.m.interrompus):
            return None  # jamais lancée : « Confier à l'IA » reste un geste humain
        if self.m.files.get(t.id) and t.id not in self.m.retenus:
            return None
        rec = self.etat.get(t.id) or {}
        recentes = [x for x in rec.get("t", []) if self.horloge() - x < JOUR_S]
        dernier = max([self._activite(t), *recentes])
        if self.horloge() - dernier < self.cfg.delai_min * 60:
            return None
        echec = str(t.fm.get("echec_tour") or "")
        if lu["motif"] == "echec":
            return echec or langues.t("serveur.reprise_figees.motif_echec")
        if lu["motif"] == "interrompu":
            return langues.t("serveur.reprise_figees.motif_interrompu")
        return echec or langues.t("serveur.reprise_figees.motif_muette")

    async def _reseau_present(self, t, motif: str) -> bool:
        """Erreur réseau : rien n'est relancé (ni compté) tant que le fournisseur ne répond pas."""
        if not reseau.est_reseau(motif):
            return True
        nom = str(t.fm.get("harnais") or self.m.config.moteur.harnais_defaut)
        if self.m.reseau.bloque(nom):
            return False
        res = await self.m.reseau.sonder()
        return not res or (res.get(nom, True) and any(res.values()))

    def _relancer(self, t, motif: str) -> bool:
        ident, now = t.id, self.horloge()
        rec = self.etat.setdefault(ident, {"t": []})
        rec["t"] = [x for x in rec.get("t", []) if now - x < JOUR_S]
        if len(rec["t"]) >= self.cfg.max_par_jour:
            self._abandonner(ident, motif, len(rec["t"]))
            return False
        texte = MESSAGE.format(motif=" ".join(motif.split())[:600])
        origine = str((self.m.interrompus.pop(ident, None) or {}).get("texte") or "")
        if ident in self.m.retenus:  # INV-EXEC-11 : le message échoué cède la place à la consigne de reprise
            self.m.retenus.discard(ident)
            if self.m.files.get(ident):
                origine = origine or self.m.files[ident].popleft().texte
        if ident not in self.m.tours:
            self.m.actifs.pop(ident, None)
        if self.m.etat_de(ident) == "interrompu":
            self.m.etats[ident] = "inactif"
        if origine and not t.fm.get("session"):
            texte = f"{origine}\n\n{texte}"  # sans conversation, l'agent n'a que ce message pour contexte
        try:
            self.m.soumettre(ident, texte, direct=True)
        except ErreurOrch as e:
            log.warning("relance de la tâche figée %s refusée : %s", ident, e)
            return False
        rec["t"].append(now)
        rec.pop("abandon", None)
        self._ecrire()
        log.warning("tâche figée %s renvoyée à l'IA (%d/%d en 24 h) : %s", ident, len(rec["t"]),
                    self.cfg.max_par_jour, motif[:200])
        return True

    def _abandonner(self, ident: str, motif: str, n: int) -> None:
        """INV-REPRISE-3, INV-VAULT-1 : une ligne ajoutée à la fiche, puis plus de relance."""
        quand = dt.datetime.fromtimestamp(self.horloge()).strftime("%Y-%m-%d %H:%M")
        try:
            self.m.vault.consigner(ident, SECTION, f"- {quand} — " + langues.t(
                "serveur.reprise_figees.abandon_ligne", n=n, motif=" ".join(motif.split())[:300]))
        except (ErreurOrch, OSError) as e:
            log.warning("ligne d'abandon de %s non écrite : %s", ident, e)
        try:
            self.etat[ident]["abandon"] = self.m.vault.tache(ident).chemin.stat().st_mtime
        except (ErreurOrch, OSError):
            self.etat[ident]["abandon"] = self.horloge()
        self._ecrire()
        self.m.publier("arbre")
