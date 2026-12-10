"""Demandes entre tâches : `orch demander <tâche> "<besoin>"` réveille la tâche qui tient le sujet ; sa réponse revient au demandeur.

Rôle : tenir la liste des demandes ouvertes (une par couple demandeur → cible), réveiller la cible par
`soumettre`, rendre au demandeur la réponse de la cible à sa fin de tour réussie, et dire au demandeur, dans sa
consigne, qu'il attend cette réponse (attente nommée, pas muette).
Frontières : n'exécute rien hors `soumettre` ; n'écrit dans les fiches que des Traces ; ne juge pas le besoin.
Invariants portés : INV-DEMANDE-1 (une demande ouverte par couple, jamais de boucle inverse), INV-DEMANDE-2
(le demandeur est une tâche agent prouvée, jamais un humain ni un corps déclaré), INV-DEMANDE-3 (la réponse revient
à la fin de tour réussie de la cible ; une demande ne se ferme que par sa réponse ou la clôture de sa cible).
"""

from __future__ import annotations

import json
from datetime import datetime

from . import fiches, langues, routines
from .vault import Invalide, NonTrouve

MAX_RESPONSE = 4000  # caractères de réponse rendus au demandeur (au-delà, la fiche de la cible fait foi)


class TaskRequests:
    def __init__(self, engine) -> None:
        self.m = engine
        self.path = engine.config.donnees / "etat" / "demandes.json"

    def _read(self) -> list[dict]:
        if not self.path.exists():
            return []
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fiches.ecrire_atomique(self.path, json.dumps(items, ensure_ascii=False, indent=1))

    def _trace(self, ident: str, text: str) -> None:
        self.m.vault.consigner(ident, "Traces", f"- {datetime.now():%Y-%m-%d %H:%M} — {text}")

    def expected_from(self, ident: str) -> list[str]:
        """Cibles auprès desquelles `ident` attend une réponse."""
        return [d["vers"] for d in self._read() if d["de"] == ident]

    def request(self, requester: str, target_id: str, need: str) -> dict:
        need = need.strip()
        if not need:
            raise Invalide(langues.t("serveur.demandes.besoin_vide"))
        if requester == target_id:
            raise Invalide(langues.t("serveur.demandes.soi_meme"))
        target_task = self.m.vault.tache(target_id)  # NonTrouve si la cible n'existe pas
        if target_task.statut not in self.m.config.vault.statuts_ouverts:
            raise Invalide(langues.t("serveur.demandes.close", vers=target_id))
        items = self._read()
        if any(d["de"] == requester and d["vers"] == target_id for d in items):
            raise Invalide(langues.t("serveur.demandes.deja", vers=target_id))
        if any(d["de"] == target_id and d["vers"] == requester for d in items):
            raise Invalide(langues.t("serveur.demandes.boucle", vers=target_id))
        new_item = {"de": requester, "vers": target_id, "besoin": need,
                    "depuis": datetime.now().isoformat(timespec="minutes")}
        self._write(items + [new_item])
        try:
            self._deliver(requester, target_id, langues.t("serveur.demandes.vers_cible", de=requester, besoin=need))
        except Exception:
            self._write(items)  # la cible n'a pas été réveillée : la demande n'existe pas
            raise
        self._trace(requester, langues.t("serveur.demandes.trace_envoi", vers=target_id, besoin=need[:300]))
        self._trace(target_id, langues.t("serveur.demandes.trace_recue", de=requester))
        return {"de": requester, "vers": target_id, "besoin": need}

    def _deliver(self, requester: str, target_id: str, text: str) -> None:
        """INV-DEMANDE-4 : une routine qui tient le sujet s'exécute aussitôt, avec le besoin en complément
        (le bouton « Exécuter maintenant ») ; toute autre tâche se réveille par un tour, comme avant."""
        if routines.est_routine(self.m.vault.tache(target_id)):
            self.m.routines.executer(target_id, origine="demande", complement=text, requester=requester)
        else:
            self.m.soumettre(target_id, text, de=requester)

    def conclude(self, ident: str, final, fiche) -> None:
        """Fin de tour réussie de `ident` : ses demandes reçues se ferment et leur réponse revient au demandeur."""
        items = self._read()
        received = [d for d in items if d["vers"] == ident]
        if not received:
            return
        self._write([d for d in items if d["vers"] != ident])
        response = (fiches.corps_sans_fiche(final or "").strip() or str((fiche or {}).get("situation", "")).strip())
        for d in received:
            self._trace(ident, langues.t("serveur.demandes.trace_reponse", de=d["de"]))
            try:
                is_open = self.m.vault.tache(d["de"]).statut in self.m.config.vault.statuts_ouverts
            except NonTrouve:
                is_open = False
            if not is_open:
                continue  # le demandeur est clos : la réponse reste tracée dans la cible
            self.m.soumettre(d["de"], langues.t("serveur.demandes.reponse", vers=ident,
                                                reponse=response[:MAX_RESPONSE] or langues.t("serveur.demandes.sans_reponse")),
                             de=ident)

    def instruction(self, ident: str) -> str:
        """Ce que le demandeur lit à chaque tour tant que sa demande est ouverte."""
        lines = [langues.t("serveur.demandes.consigne", vers=d["vers"], besoin=d["besoin"])
                 for d in self._read() if d["de"] == ident]
        return ("\n" + "\n".join(lines) + "\n") if lines else ""
