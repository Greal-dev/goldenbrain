"""Pas d'attente muette : à la fin d'un tour, l'agent conclut ou il est renvoyé (deux fois au plus).

Rôle : juger la fin d'un tour réussi. Conclusion valable = « terminé », ou une demande humaine précise
(`prochain_pas` renseigné), ou une attente nommée (file, sous-tâche, réveil, routine, report, unité détachée qui réveillera la tâche : INV-MAIN-8). Sinon le tour
est muet : GoldenBrain renvoie à l'IA « conclus : terminé ou demande précise » (`MESSAGE`), au plus
`MAX_RENVOIS` fois ; ensuite la tâche passe en « Action humaine nécessaire : l'agent n'a pas conclu »
(`epuise`) et reste au statut retour. Compter les renvois par tâche, persistés dans `<donnees>/etat/attente.json`.
Frontières : aucun harnais lancé ici (le renvoi passe par `Moteur.soumettre`) ; jamais pour une tâche tenue
par l'humain, de pilotage ou permanente ; jamais pour un tour arrêté, en échec ou sans fiche (autres gardes :
INV-EXEC-1, INV-EXEC-8, INV-EXEC-12). Un geste humain (`soumettre(humain=True)`) remet le compteur à zéro.
Une demande précise est d'abord soumise à `consultation` (parent, à défaut Manager) avant d'atteindre l'utilisateur.
Invariants portés : INV-MAIN-2 (une fin de tour sans conclusion est renvoyée, au plus MAX_RENVOIS fois,
sans boucle), INV-MAIN-3 (renvois épuisés = demande humaine nommée, jamais un silence), INV-FINTOUR-1
(Bloqué = une question précise ; Terminé = fini, à valider ; attente machine = En cours nommée),
INV-CONSULT-1.
"""

from __future__ import annotations

import json
import logging
import os
import re

from . import etat_main, langues
from .vault import ErreurOrch

log = logging.getLogger(__name__)
MAX_RENVOIS = 2
MAX_END_REFUSALS = 2  # INV-FIN-REFUS-1 : fins de tour refusées par le contrôle, de suite, avant de rendre la tâche
MESSAGE = ("[GoldenBrain — conclus] Ton dernier tour ne conclut pas : la tâche n'est ni terminée, ni en attente "
           "d'une question précise, ni en attente d'une chose nommée. Ne refais pas le travail. Rends seulement un "
           "bloc <fiche> final : statut terminee si ton travail est fait (l'utilisateur le valide) ; statut "
           "en_attente seulement si l'utilisateur seul peut te répondre, avec, dans prochain_pas, UNE question "
           "qui tient seule (la question terminée par « ? », les options a) b) c), ce qui se passe selon la réponse) ; "
           "si tu attends une machine ou un autre agent (porte, intégration, tâche enfant, réveil), ce n'est ni "
           "Bloqué ni Terminé : statut en_cours, l'attente nommée dans prochain_pas, et une vraie attente (tâche "
           "enfant par `orch deleguer`, ou réveil). Une fiche « reste : … » sans demandeur n'est pas une conclusion.")
OPTIONS = re.compile(r"(?:^|[\s(])a[).]\s", re.I)
VIDE = re.compile(r"^\W*(rien|aucun[e]?|néant|n/?a|none|tout est fait)?\W*$", re.I)


def consigne() -> str:
    """INV-FINTOUR-1 : règle de fin de tour, jointe à la consigne de tout agent (même sans gabarit à jour)."""
    return "\n" + langues.t("serveur.fin_de_tour.consigne")


def demande_precise(demande: str) -> bool:
    """INV-FINTOUR-1 : une demande à l'utilisateur est une question (« ? ») ou un choix (a) b)), non vide."""
    demande = " ".join(str(demande or "").split())
    return bool(demande) and not VIDE.match(demande) and ("?" in demande or bool(OPTIONS.search(demande)))


class AttenteMuette:
    def __init__(self, moteur):
        self.m = moteur
        self.chemin = moteur.config.donnees / "etat" / "attente.json"
        self.etat: dict[str, dict] = self._lire()
        self.refusals: dict[str, int] = {}  # fins consécutives refusées par le contrôle (en mémoire)

    def _lire(self) -> dict:
        try:
            return json.loads(self.chemin.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _ecrire(self) -> None:
        try:
            self.chemin.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.chemin.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.etat, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.chemin)
        except OSError as e:
            log.warning("compteur de renvois non écrit : %s", e)

    def renvois(self, ident: str) -> int:
        return int(self.etat.get(ident, {}).get("renvois") or 0)

    def epuise(self, ident: str) -> bool:
        return bool(self.etat.get(ident, {}).get("epuise"))

    def remettre(self, ident: str, human: bool = False) -> None:
        """Un geste humain ou une conclusion valable repart de zéro ; le geste humain remet aussi la consultation (INV-CONSULT-1)."""
        self.refusals.pop(ident, None)
        if self.etat.pop(ident, None) is not None:
            self._ecrire()
        if human and (c := getattr(self.m, "consultation", None)):
            c.remettre(ident)

    def note_refusal(self, ident: str, refused: bool) -> None:
        """INV-FIN-REFUS-1 : compte les fins de tour consécutives refusées par le contrôle (une fin acceptée remet à zéro)."""
        if refused:
            self.refusals[ident] = self.refusals.get(ident, 0) + 1
        else:
            self.refusals.pop(ident, None)

    def conclusion(self, statut: str, fiche: dict, t) -> bool:
        """Vrai si le tour s'est conclu : terminé, demande précise, ou attente nommée."""
        if statut == "fait":
            return True
        demande = " ".join(str(fiche.get("prochain_pas") or "").split())
        if statut == self.m.vault.retour:
            return demande_precise(demande)  # INV-FINTOUR-1 : « Bloqué » sans question n'est pas une conclusion
        if statut == "en-cours":
            return etat_main.en_attente_legitime(self.m, etat_main.Contexte(self.m), t) is not None
        return True  # bloque, etc. : déjà expliqué par ses propres gardes

    def juger(self, ident: str, statut: str, fiche: dict) -> str | None:
        """None (conclu ou hors périmètre), `renvoye` ou `epuise` ; applique le verdict."""
        if self.m.files.get(ident):
            return None  # INV-MAIN-2 : un message attend déjà ; c'est son tour qui sera jugé (REX 04/12)
        try:
            t = self.m.vault.tache(ident)
        except ErreurOrch:
            return None
        if t.pilotage or str(t.fm.get("nature") or "") in ("permanente", "recurrente") or str(t.fm.get("executant") or "") == "humain":
            return None
        n = self.refusals.get(ident, 0)
        if n >= MAX_END_REFUSALS:
            # INV-FIN-REFUS-1 : la fin refusée revient une troisième fois ; la tâche reste au statut retour,
            # sans renvoi : la cause est dans `controle:`, c'est à l'utilisateur de trancher.
            return "rendue"
        if self.conclusion(statut, fiche, t):
            if statut == self.m.vault.retour and (c := getattr(self.m, "consultation", None)):
                c.trigger(ident, t, fiche)  # INV-CONSULT-1 : le parent (ou le Manager) avant l'utilisateur
            if not n:
                self.remettre(ident)
            return None
        rec = self.etat.setdefault(ident, {"renvois": 0, "epuise": False})
        if rec["renvois"] >= MAX_RENVOIS:
            rec["epuise"] = True
            self._ecrire()
            if statut != self.m.vault.retour:
                self.m.vault.poser_statut(ident, self.m.vault.retour)  # INV-MAIN-3 : jamais « en-cours » sans personne
            return "epuise"
        rec["renvois"] += 1
        self._ecrire()
        self.renvoyer(ident)
        return "renvoye"

    def renvoyer(self, ident: str, consigne: str = "") -> None:
        texte = MESSAGE + (f"\n\nConsigne de l'utilisateur : {consigne.strip()}" if consigne.strip() else "")
        try:
            self.m.soumettre(ident, texte, direct=True)
        except ErreurOrch as e:
            log.warning("renvoi de %s impossible : %s", ident, e)
