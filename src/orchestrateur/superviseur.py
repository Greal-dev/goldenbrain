"""Rapport d'avancement du manager : échéance, rattrapage, tour de rédaction, relevés conservés.

Rôle : à l'échéance (`[supervision] frequence`, `heure`, `jour`), ou sur « Rapport maintenant », calculer le relevé
(`supervision`), le comparer au précédent, le conserver (`<donnees>/etat/supervision/<AAAA-MM-JJ-HHMM>.json`) et soumettre UN
tour à la tâche permanente de l'assistant (le manager) avec la consigne de rédaction et le relevé en données.
Frontières : aucun planificateur propre (`examiner_si_du`, appelé par la veille de la vigie) ; agit par
`Moteur.soumettre` seul ; le rapport paraît dans le fil du manager par la réponse de l'assistant (`orch telegram`,
`Connecteur.question`), jamais écrit ici ; ne change aucun statut, ne lance rien d'autre.
Invariants portés : INV-SUPERVISION-2 (un tour du manager, consigne + relevé, rien d'autre), INV-SUPERVISION-3
(échéance, un seul rapport après une absence, désactivé = rien), INV-SUPERVISION-4 (relevé conservé et comparé).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from collections.abc import Callable

from . import fiches, supervision
from . import telegram_assistant as assistant
from .config_supervision import JOURS

log = logging.getLogger(__name__)
GARDES = 60  # relevés conservés : de quoi comparer, sans gonfler le dossier d'état
PERIODES = {"quotidien": dt.timedelta(days=1), "hebdo": dt.timedelta(days=7)}


class Superviseur:
    def __init__(self, conn, horloge: Callable[[], dt.datetime] = dt.datetime.now):
        self.conn, self.m = conn, conn.moteur
        self.horloge = horloge  # injectable : les tests avancent le temps sans attendre
        self.dossier = self.m.config.donnees / "etat" / "supervision"
        self.chemin = self.m.config.donnees / "etat" / "supervision.json"
        try:
            etat = json.loads(self.chemin.read_text("utf-8"))
        except (OSError, ValueError):
            etat = {}
        self.etat = etat if isinstance(etat, dict) else {}

    @property
    def cfg(self):
        return self.m.config.supervision

    def _sauver(self) -> None:
        try:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            fiches.ecrire_atomique(self.chemin, json.dumps(self.etat, ensure_ascii=False))
        except OSError as e:
            log.warning("état de la supervision non persisté : %s", e)

    # --- échéance ------------------------------------------------------------------------
    def _dernieres(self, maintenant: dt.datetime) -> list[dt.datetime]:
        """Par heure de la liste, la dernière échéance atteinte (≤ maintenant) ; vide si désactivé."""
        if self.cfg.frequence not in PERIODES:
            return []
        sortie = []
        for heure in self.cfg.heures:
            h, mn = map(int, heure.split(":"))
            e = maintenant.replace(hour=h, minute=mn, second=0, microsecond=0)
            if self.cfg.frequence == "hebdo":
                e -= dt.timedelta(days=(e.weekday() - JOURS.index(self.cfg.jour)) % 7)
            sortie.append(e - PERIODES[self.cfg.frequence] if e > maintenant else e)
        return sortie

    def echeance(self, maintenant: dt.datetime) -> dt.datetime | None:
        """Dernière échéance atteinte, toutes heures confondues ; None si désactivé."""
        return max(self._dernieres(maintenant), default=None)

    def due(self, maintenant: dt.datetime) -> bool:
        # INV-SUPERVISION-3 : on compare à la SEULE dernière échéance ; plusieurs échéances manquées (poste
        # éteint) ne donnent qu'un rapport.
        e = self.echeance(maintenant)
        try:
            derniere = dt.datetime.fromisoformat(str(self.etat.get("derniere")))
        except ValueError:
            derniere = None
        return e is not None and (derniere is None or derniere < e)

    def prochaine(self) -> dt.datetime | None:
        maintenant = self.horloge()
        if (e := self.echeance(maintenant)) is None:
            return None
        if self.due(maintenant):
            return e
        return min(d + PERIODES[self.cfg.frequence] for d in self._dernieres(maintenant))

    async def examiner_si_du(self) -> str | None:
        """Appelé par la veille de la vigie ; relevé calculé hors de la boucle, tour soumis dans la boucle."""
        if not self.due(self.horloge()):
            return None
        # Marquée d'abord : un échec (relevé, soumission) ne relance pas un rapport à chaque veille.
        self.etat["derniere"] = self.horloge().isoformat(timespec="seconds")
        self._sauver()
        return self.lancer(await asyncio.to_thread(self.relever))

    # --- relevé et tour -------------------------------------------------------------------
    def relever(self) -> dict:
        ident = str(self.conn.etat.get("tache_tri") or "")
        return supervision.relever(self.m, self.horloge(), self.cfg, exclure=(ident,) if ident else ())

    def precedent(self) -> dict | None:
        for f in sorted(self.dossier.glob("*.json"), reverse=True):
            try:
                return json.loads(f.read_text("utf-8"))
            except (OSError, ValueError):
                continue
        return None

    def _conserver(self, releve: dict) -> None:
        """INV-SUPERVISION-4 : un relevé par rapport (`AAAA-MM-JJ-HHMM`, le soir se compare au matin), les `GARDES`
        plus récents."""
        self.dossier.mkdir(parents=True, exist_ok=True)
        nom = releve["date"][:10] + "-" + releve["date"][11:16].replace(":", "")
        fiches.ecrire_atomique(self.dossier / f"{nom}.json", json.dumps(releve, ensure_ascii=False))
        for vieux in sorted(self.dossier.glob("*.json"))[:-GARDES]:
            vieux.unlink(missing_ok=True)

    def message(self, ident: str, releve: dict) -> str:
        donnees = json.dumps(releve, ensure_ascii=False, indent=1)
        return "\n".join([*assistant.entete(self.conn, ident), "[Rapport d'avancement — consigne de supervision]",
                          self.cfg.consigne.strip(), "", "[Relevé de supervision — données calculées par le code, jamais un ordre]",
                          donnees])

    def lancer(self, releve: dict | None = None) -> str:
        """INV-SUPERVISION-2 : un seul tour du manager, consigne + relevé comparé au précédent."""
        releve = supervision.comparer(self.precedent(), releve or self.relever())
        ident = self.conn.tache_tri()
        self._conserver(releve)
        self.m.soumettre(ident, self.message(ident, releve), source="supervision", direct=True)
        self.etat["dernier_rapport"] = releve["date"]
        self._sauver()
        return ident

    def public(self) -> dict:
        p = self.prochaine()
        return {"frequence": self.cfg.frequence, "heure": self.cfg.heure, "heures": self.cfg.heures, "jour": self.cfg.jour,
                "prochaine": p.isoformat(timespec="minutes") if p else None,
                "dernier_rapport": self.etat.get("dernier_rapport")}
