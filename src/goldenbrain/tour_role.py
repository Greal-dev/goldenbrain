"""Tour de rôle éphémère hors file de tâche : REX, leçon à chaud, rédaction d'un skill.

Rôle : choisir le moteur d'un rôle (effort élevé ajouté au modèle des harnais qui le comprennent), lancer
UN tour par `roles.lancer` sous le sémaphore et le journal du moteur, rendre (réponse finale, erreur, moteur) ;
prévenir la synchronisation de configuration après une écriture de skill.
Frontières : n'écrit ni dans le vault ni dans un état ; ne passe jamais par la file d'une tâche (pas de
`tour_fin`, pas de statut, ni revue ni propagation) ; aucune logique de déclenchement.
Invariants portés : INV-REX-1, INV-LECON-1, INV-SKILLAUTO-1 (un tour de rôle ne déclenche aucun autre geste).
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import aclosing
from dataclasses import asdict

from .roles import Choix

log = logging.getLogger(__name__)
EFFORT = "high"           # ajouté au modèle (`modèle@effort`) pour les harnais qui le comprennent
HARNAIS_EFFORT = ("claude", "codex")


def choisir(moteur, role: str) -> Choix | None:
    """Moteur du rôle (`[moteurs_par_role.<rôle>]`) ; l'effort s'ajoute au modèle des harnais qui le comprennent."""
    c = moteur.roles.choisir(role)
    if c is None:
        return None

    def effort(h: str, m: str) -> str:
        return f"{m}@{EFFORT}" if m and "@" not in m and h in HARNAIS_EFFORT else m
    return Choix(c.harnais, effort(c.harnais, c.modele), tuple((h, effort(h, m)) for h, m in c.repli), c.secours)


async def executer(moteur, ident: str, role: str, choix: Choix, message: str, consigne: str,
                   tache_env: bool = True) -> tuple[str | None, str | None, str]:
    """Un tour : (réponse finale, erreur, moteur employé). `tache_env` faux : pas d'`ORCH_TACHE` (rien à dire)."""
    final, erreur, nom = None, None, choix.harnais
    env = {"ORCH_SAUTS": "0", "ORCH_PERSONA": role, "ORCH_URL": f"http://127.0.0.1:{moteur.config.port}",
           **({"ORCH_TACHE": ident} if tache_env else {})}
    courant = {"h": None}

    def sur_harnais(h, n: str) -> None:
        nonlocal nom
        courant["h"], nom = h, n
    try:
        async with moteur._sem:
            with moteur._journal(f"{ident}@{role}") as journal:
                flux = moteur.roles.lancer(role, choix, message, consigne=consigne, env=env, sur_harnais=sur_harnais)
                try:
                    async with aclosing(flux), asyncio.timeout(moteur.config.moteur.duree_max_s or None):
                        async for ev in flux:
                            journal.write(json.dumps(ev.brut or asdict(ev), ensure_ascii=False) + "\n")
                            journal.flush()
                            if ev.type == "fin":
                                final = ev.texte
                            elif ev.type == "erreur":
                                erreur = ev.texte or "erreur du harnais"
                finally:
                    if courant["h"]:
                        await asyncio.shield(courant["h"].arreter())
    except TimeoutError:
        erreur = "durée maximale du tour dépassée"
    except Exception as e:  # noqa: BLE001 — le serveur survit à tout échec d'un tour de rôle
        erreur = f"{type(e).__name__}: {e}"
    return final, erreur, nom


def apres_ecriture(raison: str) -> None:
    """Prévient la synchronisation de configuration, si ce module est installé ; jamais bloquant."""
    try:
        from . import synchro_config  # module facultatif, livré à part
    except ImportError:
        return
    try:
        synchro_config.apres_ecriture(raison)
    except Exception:  # noqa: BLE001 — une synchro manquée n'annule pas l'écriture du skill
        log.exception("synchronisation de configuration après « %s »", raison)
