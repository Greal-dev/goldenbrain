"""Veille de l'arbre (INV-REACTIVITE-1) : une fiche changée hors de GoldenBrain (Obsidian, Git, script)
prévient les écrans par l'événement « arbre » ; un vault au repos ne provoque aucune demande."""
from __future__ import annotations

import asyncio
import logging

log = logging.getLogger(__name__)
INTERVAL_S = 60


def signature(vault) -> frozenset:
    """Tâches et conteneurs de l'index, avec la date et la taille des fichiers déjà relevées par son cache."""
    taches, conteneurs = vault.index()
    files = [t.chemin for t in taches.values()]
    files += [vault.racine / c / vault.cfg.contexte for c in conteneurs]
    return frozenset((str(p), vault._cache.get(p, (None,))[0]) for p in files)


async def watch(engine) -> None:
    last = None
    while not engine.ferme:
        try:
            current = await asyncio.to_thread(signature, engine.vault)
            if last is not None and current != last:
                engine.publier("arbre")
            last = current
        except Exception:  # INV-EXEC-6 : la veille survit à un échec ponctuel
            log.exception("veille de l'arbre")
        await asyncio.sleep(INTERVAL_S)
