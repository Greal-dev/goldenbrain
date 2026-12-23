"""Routines : expression de planification et ordonnanceur avec rattrapage."""
from __future__ import annotations

import re
import threading
from datetime import datetime, timedelta

from .cerveau import Erreur

_JOURS = {"dim": 0, "lun": 1, "mar": 2, "mer": 3, "jeu": 4, "ven": 5, "sam": 6}
_BORNES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


def _champ(expr: str, mini: int, maxi: int) -> set[int]:
    valeurs: set[int] = set()
    for part in expr.split(","):
        m = re.fullmatch(r"(\*|\d+(?:-\d+)?)(?:/(\d+))?", part)
        if not m:
            raise Erreur(f"routine invalide : « {expr} »")
        pas = int(m.group(2) or 1)
        if m.group(1) == "*":
            a, b = mini, maxi
        elif "-" in m.group(1):
            a, b = map(int, m.group(1).split("-"))
        else:
            a = b = int(m.group(1))
        if pas < 1 or a < mini or b > maxi or a > b:
            raise Erreur(f"routine hors bornes : « {expr} »")
        valeurs.update(range(a, b + 1, pas))
    return valeurs


def analyser(expr: str) -> list[set[int]]:
    """Rend [minutes, heures, jours, mois, jours de semaine (0 = dimanche)]."""
    e = " ".join(expr.lower().split())
    m = re.fullmatch(r"quotidien (\d{1,2}):(\d{2})", e)
    if m:
        e = f"{int(m.group(2))} {int(m.group(1))} * * *"
    m = re.fullmatch(r"hebdo (\w{3})\w* (\d{1,2}):(\d{2})", e)
    if m:
        if m.group(1) not in _JOURS:
            raise Erreur(f"jour inconnu : {m.group(1)}")
        e = f"{int(m.group(3))} {int(m.group(2))} * * {_JOURS[m.group(1)]}"
    m = re.fullmatch(r"mensuel (\d{1,2}) (\d{1,2}):(\d{2})", e)
    if m:
        e = f"{int(m.group(3))} {int(m.group(2))} {int(m.group(1))} * *"
    champs = e.split(" ")
    if len(champs) != 5:
        raise Erreur("routine attendue : cron à 5 champs, « quotidien HH:MM », "
                     "« hebdo lun HH:MM » ou « mensuel J HH:MM »")
    r = [_champ(c, a, b) for c, (a, b) in zip(champs, _BORNES)]
    if 7 in r[4]:
        r[4] = (r[4] - {7}) | {0}
    return r


def correspond(champs: list[set[int]], t: datetime) -> bool:
    return (t.minute in champs[0] and t.hour in champs[1] and t.day in champs[2]
            and t.month in champs[3] and (t.isoweekday() % 7) in champs[4])


def echue(expr: str, depuis: datetime, jusqua: datetime) -> bool:
    """Vrai si une occurrence tombe dans ]depuis, jusqua] (rattrapage borné à 24 h)."""
    champs = analyser(expr)
    t = max(depuis, jusqua - timedelta(hours=24)).replace(second=0, microsecond=0)
    fin = jusqua.replace(second=0, microsecond=0)
    while t < fin:
        t += timedelta(minutes=1)
        if correspond(champs, t):
            return True
    return False


def prochaine(expr: str, depuis: datetime | None = None) -> datetime | None:
    """Prochaine occurrence d'une routine (cherchée sur deux ans), ou None."""
    champs = analyser(expr)
    t = (depuis or datetime.now()).replace(second=0, microsecond=0) + timedelta(minutes=1)
    for _ in range(732):
        if t.day in champs[2] and t.month in champs[3] and (t.isoweekday() % 7) in champs[4]:
            for heure in sorted(h for h in champs[1] if h >= t.hour):
                for minute in sorted(champs[0]):
                    if heure > t.hour or minute >= t.minute:
                        return t.replace(hour=heure, minute=minute)
        t = (t + timedelta(days=1)).replace(hour=0, minute=0)
    return None


class Ordonnanceur(threading.Thread):
    """Chaque minute : lance les routines échues (une fois, même après un arrêt)."""

    def __init__(self, cerveau, executions, etat):
        super().__init__(daemon=True, name="ordonnanceur")
        self.cerveau, self.executions, self.etat = cerveau, executions, etat
        self.arret = threading.Event()
        self._dernier_menage = None

    def tic(self, maintenant: datetime | None = None) -> list[str]:
        maintenant = maintenant or datetime.now()
        brut = self.etat.lire().get("dernier_tic")
        try:
            depuis = datetime.fromisoformat(brut) if brut else maintenant - timedelta(minutes=1)
        except ValueError:
            depuis = maintenant - timedelta(minutes=1)
        lancees = []
        en_pause = bool(self.etat.lire().get("routines_en_pause"))
        for t in ([] if en_pause else list(self.cerveau.scanner()["taches"].values())):
            if not t["routine"] or t["groupe"] == "clos":
                continue
            try:
                if echue(t["routine"], depuis, maintenant):
                    self.executions.routine(t["id"])
                    lancees.append(t["id"])
            except Erreur:
                continue   # expression illisible : routine inactive
            except Exception as e:  # une routine fautive n'arrête pas les autres
                self.executions.journal(f"routine {t['id']} : {e}")
        self.etat.modifier(lambda d: d.__setitem__("dernier_tic", maintenant.isoformat(timespec="seconds")))
        self.cerveau.index.rafraichir(journal=self.executions.journal, quand_fini=self.executions.signaler)
        if self._dernier_menage != maintenant.date():
            self._dernier_menage = maintenant.date()
            try:
                self.executions.menage()
            except Exception as e:
                self.executions.journal(f"ménage : {e}")
        return lancees

    def run(self):
        while not self.arret.wait(60 - datetime.now().second):
            try:
                self.tic()
            except Exception as e:
                self.executions.journal(f"ordonnanceur : {e}")
