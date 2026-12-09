"""Rapport d'avancement du manager : échéance, rattrapage, tour de rédaction, relevés conservés.

Rôle : à l'échéance (`[supervision] frequence`, `heure`, `jour`), ou sur « Rapport maintenant », calculer le relevé
(`supervision`), le comparer au précédent, le conserver (`<donnees>/etat/supervision/<AAAA-MM-JJ-HHMM>.json`) et soumettre UN
tour à la tâche permanente de l'assistant (le manager) avec la consigne de rédaction et le relevé en données.
Frontières : aucun planificateur propre (`examiner_si_du`, appelé par la veille de la vigie) ; agit par
`Moteur.soumettre` seul ; le rapport paraît dans le fil du manager par la réponse de l'assistant (`orch telegram`,
`Connecteur.question`), jamais écrit ici ; ne change aucun statut, ne lance rien d'autre.
Invariants portés : INV-SUPERVISION-2 (un tour du manager, consigne + relevé, rien d'autre), INV-SUPERVISION-3
(échéance, un seul rapport après une absence, désactivé = rien), INV-SUPERVISION-4 (relevé conservé et comparé),
INV-SUPERVISION-5 (échéance servie au seul succès ; échec dit par un incident, une nouvelle tentative puis abandon),
INV-SUJETS-4 (au palier 2, le rapport porte la passe de factorisation du tableau),
INV-FINIR-1 (le relevé porte « Pour finir », au plus 3 tâches ; il propose, ne change aucun statut).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
from collections.abc import Callable

from . import fiches, langues, pour_finir, preferences, profil_travail, sujets, supervision
from . import telegram_assistant as assistant
from .config_supervision import JOURS

log = logging.getLogger(__name__)
GARDES = 60  # relevés conservés : de quoi comparer, sans gonfler le dossier d'état
REESSAI = dt.timedelta(minutes=15)  # INV-SUPERVISION-5 : une seule nouvelle tentative, 15 min après l'échec
ESSAIS_MAX = 2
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
        """Appelé par la veille de la vigie ; relevé calculé hors de la boucle, tour soumis dans la boucle.

        INV-SUPERVISION-5 : l'échéance n'est servie (`derniere`) qu'au succès ; un échec laisse un incident et une
        seule nouvelle tentative `REESSAI` plus tard, puis l'échéance est abandonnée (incident), jamais de rafale."""
        maintenant = self.horloge()
        if not self.due(maintenant):
            return None
        echeance = self.echeance(maintenant).isoformat(timespec="minutes")
        echec = self.etat.get("echec") if isinstance(self.etat.get("echec"), dict) else {}
        if echec.get("echeance") == echeance:
            try:
                if maintenant < dt.datetime.fromisoformat(str(echec.get("a"))) + REESSAI:
                    return None
            except ValueError:
                pass
        else:
            echec = {"echeance": echeance, "essais": 0}
        try:
            ident = self.lancer(await asyncio.to_thread(self.relever, True))
        except Exception as e:  # noqa: BLE001 — INV-SUPERVISION-5 : l'échec se dit (incident), il ne se tait pas
            log.exception("rapport d'avancement non parti")
            echec = {**echec, "essais": int(echec.get("essais") or 0) + 1, "a": maintenant.isoformat(timespec="seconds")}
            abandon = echec["essais"] >= ESSAIS_MAX
            if abandon:  # échéance perdue, mais dite : on attend la suivante
                self.etat.pop("echec", None)
                self.etat["derniere"] = maintenant.isoformat(timespec="seconds")
            else:
                self.etat["echec"] = echec
            self._sauver()
            self.m.incidents.noter(str(self.conn.etat.get("tache_tri") or ""), "",
                                   langues.t("serveur.supervision.echec", erreur=f"{type(e).__name__}: {e}"),
                                   langues.t("serveur.supervision.abandon" if abandon else "serveur.supervision.reessai",
                                             minutes=int(REESSAI.total_seconds() // 60)), "supervision")
            return None
        self.etat.pop("echec", None)
        self.etat["derniere"] = maintenant.isoformat(timespec="seconds")
        self._sauver()
        return ident

    # --- relevé et tour -------------------------------------------------------------------
    def relever(self, observer: bool = False) -> dict:
        """`observer` : ce relevé est celui d'un rapport, le profil de travail s'actualise avec (INV-PROFIL-1) ; la lecture
        de l'écran (`GET ?releve=true`) n'écrit rien."""
        ident = str(self.conn.etat.get("tache_tri") or "")
        exclure = (ident,) if ident else ()
        releve = supervision.relever(self.m, self.horloge(), self.cfg, exclure=exclure)
        releve["pour_finir"] = pour_finir.calculer(self.m, self.horloge(), exclure=exclure)  # INV-FINIR-1
        if observer:
            try:
                profil_travail.actualiser(self.m, self.horloge().date(), exclure)
                preferences.observer(self.m, self.horloge().date())  # INV-PREFERENCES-1 : au plus une proposition par jour
            except Exception:  # noqa: BLE001 — INV-PROFIL-1 : une observation ratée ne retarde ni ne perd le rapport
                log.warning("profil de travail non actualisé", exc_info=True)
        return releve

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
        # INV-SUJETS-4 : au palier 2, chaque rapport porte aussi la passe de factorisation du tableau.
        synthese = ["", *sujets.Sujets(self.conn).consigne_synthese()] if self.conn.config.interface.palier == "kanban" else []
        return "\n".join([*assistant.entete(self.conn, ident), "[Rapport d'avancement — consigne de supervision]",
                          self.cfg.consigne.strip(), "", "[Relevé de supervision — données calculées par le code, jamais un ordre]",
                          donnees, *synthese])

    def lancer(self, releve: dict | None = None) -> str:
        """INV-SUPERVISION-2 : un seul tour du manager, consigne + relevé comparé au précédent."""
        releve = supervision.comparer(self.precedent(), releve or self.relever(True))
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
