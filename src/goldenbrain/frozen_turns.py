"""Relance d'un tour gelé : un tour d'agent sans aucun signal depuis `[reprise] freeze_s` est arrêté puis repris.

Rôle : à chaque veille de la vigie, repérer le tour en cours resté sans aucun événement (texte, outil, suivi de
sous-agent) depuis `freeze_s` secondes, hors pause RAM ou manuelle et hors délai « Attendre » ; arrêter son arbre
de processus (cause `gel`) puis le resoumettre dans sa conversation par la reprise d'office (`reprise_auto`), avec
le motif « tour gelé sans signal depuis N s ». Au plus MAX_PER_DAY relance par tâche sur 24 h glissantes (compteur
persisté avec celui des tâches figées, `reprises_figees.json`, clé `gel`) ; au-delà, une ligne dans la fiche, une
fois par tour, et le tour est laissé courir.
Frontières : aucun planificateur propre (appelé par `Vigie.veiller_une_fois`) ; aucun harnais lancé ici (la
relance passe par `RepriseAuto.reprendre`, donc `Moteur.soumettre` et la file) ; seul arrêt : le tour gelé lui-même ;
écriture vault limitée aux lignes ajoutées par `consigner`. Jamais une tâche humaine, de pilotage, permanente,
alimentée ou routine, verrouillée, un tour de persona ou de rôle éphémère, ni un fournisseur coupé (INV-RESEAU-1).
Invariants portés : INV-VIGIE-3, INV-REPRISE-1 (compte des reprises d'office), INV-VAULT-1.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import logging
import time

from . import etat_main, executant, langues
from .reprise_figees import JOUR_S, SECTION
from .vault import ErreurOrch

log = logging.getLogger(__name__)
CAUSE = "gel"  # cause d'arrêt du tour (reprise_auto.CAUSES_AUTO)
KEY = "gel"  # horodatages des relances dans l'enregistrement de la tâche (reprises_figees.json)
MAX_PER_DAY = 1
ROLES = ("", "tache")  # tours repris dans leur conversation par `reprise._resoumettre`
MOTIF = ("tour gelé sans aucun signal depuis {s} s, arrêté par GoldenBrain ; si une commande restait bloquée, "
         "ne la relance pas telle quelle : contourne-la")


class FrozenTurns:
    def __init__(self, watch, wall=time.time):
        self.watch, self.wall = watch, wall
        self.ineligible: dict[str, object] = {}  # tâche -> tour exclu (humaine, persona…) : Contexte non relu
        self.capped: dict[str, object] = {}  # tâche -> tour gelé au plafond, ligne déjà écrite
        self.pending: set[asyncio.Task] = set()

    @property
    def m(self):
        return self.watch.m

    def threshold(self) -> float:
        """`freeze_s` ; 0 si la reprise d'office est coupée (`[reprise] auto = false`) ou sur un moteur nu."""
        cfg = getattr(getattr(self.m, "config", None), "reprise", None)
        return float(getattr(cfg, "freeze_s", 0) or 0) if cfg and cfg.auto else 0.0

    async def examine(self) -> list[str]:
        """INV-VIGIE-3 : une passe ; rend les tâches dont le tour gelé est arrêté pour être repris."""
        for memo in (self.ineligible, self.capped):
            for ident in [i for i, tour in memo.items() if self.m.tours.get(i) is not tour]:
                memo.pop(ident, None)
        if not (limit := self.threshold()):
            return []
        now, found = self.watch.horloge(), []
        for ident, s in list(self.watch.signes.items()):
            tour = s.tour
            if self.m.tours.get(ident) is not tour or tour.arrete or self.ineligible.get(ident) is tour:
                continue
            if self.capped.get(ident) is tour and len(self._recent(ident)) >= MAX_PER_DAY:
                continue
            if now - s.dernier >= limit and now >= s.acquitte and not self.m._sem.en_pause(ident):
                found.append((ident, tour, int(now - s.dernier)))
        if not found:
            return []
        ctx, restarted = etat_main.Contexte(self.m), []
        for ident, tour, silence in found:
            try:
                if not self._eligible(ctx, ident, tour):
                    self.ineligible[ident] = tour
                elif self._take(ident, tour, silence):
                    restarted.append(ident)
            except Exception as e:  # noqa: BLE001 — INV-EXEC-6 : un tour n'arrête pas la veille
                log.warning("relance du tour gelé %s impossible : %s", ident, e)
        return restarted

    def _eligible(self, ctx, ident: str, tour) -> bool:
        sending = self.m.envois.get(ident)
        if getattr(tour, "persona", "") or (sending is not None and sending.role not in ROLES):
            return False
        t = ctx.taches.get(ident)
        if t is None or t.pilotage or t.verrouille or executant.humain(t) or ctx.sans_fin(t) or ident in ctx.routines:
            return False  # INV-EXECUTANT-1, INV-MAIN-6 : comme la reprise des tâches figées
        name = str(getattr(tour.harnais, "nom", "") or t.fm.get("harnais") or self.m.config.moteur.harnais_defaut)
        return not self.m.reseau.bloque(name)  # INV-RESEAU-1 : le retour du réseau reprendra le tour

    def _recent(self, ident: str) -> list[float]:
        """Relances de gel de la tâche dans les 24 dernières heures."""
        now = self.wall()
        return [x for x in self.watch.figees.etat.get(ident, {}).get(KEY, []) if now - x < JOUR_S]

    def _take(self, ident: str, tour, silence: int) -> bool:
        stalled, recent = self.watch.figees, self._recent(ident)
        if len(recent) >= MAX_PER_DAY:
            if self.capped.get(ident) is not tour:
                self.capped[ident] = tour
                self._note(ident, "serveur.reprise_figees.gel_plafond", silence)
                log.warning("tour gelé %s depuis %d s, déjà relancé dans les 24 h : laissé courir", ident, silence)
            return False
        stalled.etat.setdefault(ident, {"t": []})[KEY] = [*recent, self.wall()]
        stalled._ecrire()
        self._note(ident, "serveur.reprise_figees.gel_ligne", silence)
        tour.arrete, tour.arret = True, CAUSE  # INV-REPRISE-1 : arrêt d'office, statut inchangé, reprise suit
        log.warning("tour gelé %s sans signal depuis %d s : arrêté et renvoyé à l'IA", ident, silence)
        task = asyncio.get_running_loop().create_task(self._restart(ident, tour, MOTIF.format(s=silence)))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)
        return True

    async def _restart(self, ident: str, tour, motif: str) -> None:
        """Arrêt de l'arbre du tour, fin de sa boucle attendue, puis reprise en tête de file (comme le repli
        mémoire d'INV-SIMULT-1)."""
        try:
            await asyncio.shield(tour.harnais.arreter())
            for _ in range(600):
                loop = self.m.boucles.get(ident)
                if self.m.tours.get(ident) is not tour and (loop is None or loop.done()):
                    break
                await asyncio.sleep(0.05)
            if self.m.reprise_auto.reprendre(ident, motif):  # INV-REPRISE-1 : au plafond, incident et retour humain
                self.m.files[ident].rotate(1)
        except Exception as e:  # noqa: BLE001 — INV-EXEC-6
            log.warning("reprise du tour gelé %s impossible : %s", ident, e)

    def _note(self, ident: str, key: str, silence: int) -> None:
        """INV-VAULT-1 : une ligne ajoutée à la section « Traces » de la fiche."""
        when = dt.datetime.fromtimestamp(self.wall()).strftime("%Y-%m-%d %H:%M")
        try:
            self.m.vault.consigner(ident, SECTION, f"- {when} — " + langues.t(key, s=silence))
        except (ErreurOrch, OSError) as e:
            log.warning("ligne de gel de %s non écrite : %s", ident, e)
