"""Attente détachée : la fiche `en_cours` nomme une unité hors du tour qui réveillera la tâche par `orch dire`.

Rôle : reconnaître, dans la fiche d'un tour (`situation`, `reste`, `prochain_pas`), une attente nommée que ni le
moteur ni le vault ne voient — veille ou porte lancée en unité `systemd-run`, tâche enfant, processus en arrière-plan —
dont la fin écrit à la tâche elle-même (`orch dire <tâche> "…"`, ce qui réveille un tour). Une telle fiche n'est pas
une attente muette : `etat_main.en_attente_legitime` l'accepte, donc ni renvoi « conclus » (INV-MAIN-2) ni pastille
« Action humaine nécessaire ».
Frontières : lecture seule du texte de la fiche ; ne vérifie pas que l'unité vit (c'est l'affaire de la reprise
automatique, INV-REPRISE-1, qui relance une tâche restée sans activité) ; aucun I/O.
Invariants portés : INV-MAIN-8 (attente détachée nommée = attente légitime ; il faut le réveil ET la chose attendue).
"""

from __future__ import annotations

import re

CHAMPS = ("prochain_pas", "situation", "reste")
REVEIL = re.compile(r"\borch(?:\.py)?[\"']?\s+dire\b", re.I)  # le geste qui réveille la tâche
UNITE = re.compile(r"systemd|systemctl|unit[ée]s?\b|d[ée]tach[ée]e?s?\b|arri[èe]re-plan|\bveille\b|\bgb-[a-z]+-|"
                   r"t[âa]che enfant|sous-t[âa]che|\bnohup\b", re.I)  # la chose attendue, nommée


def reconnue(fiche: dict | None) -> str:
    """La phrase de la fiche qui nomme l'attente détachée, ou « » : il faut le réveil par `orch dire` ET une unité."""
    for champ in CHAMPS:
        texte = " ".join(str((fiche or {}).get(champ) or "").split())
        if texte and REVEIL.search(texte) and UNITE.search(texte):
            return texte
    return ""
