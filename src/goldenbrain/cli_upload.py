"""Commande `orch telegram --fichier <chemin> [--legende …]` : options ajoutées au sous-parseur `telegram`, et envoi
(le chemin part absolu vers le serveur, qui le lit sur le poste). Hors de cli.py, plein à 500 lignes.
Frontières : cli.py n'appelle que options() et envoyer() ; la route est POST /telegram/fichier (api_telegram).
INV-TELEGRAM-1 : la réponse revient à la tâche courante (ORCH_TACHE)."""

from __future__ import annotations

import os

from .cli_erreurs import ErreurCli


def options(te) -> None:
    """Le texte devient optionnel (il sert seul avec --fichier) ; --fichier et --legende s'ajoutent."""
    te.add_argument("texte", nargs="?", default="")
    te.add_argument("--fichier", dest="upload", default="",
                    help="PDF ou image à envoyer (sendDocument, sendPhoto pour une image) ; seul, sans texte")
    te.add_argument("--legende", dest="caption", default="", help="légende du fichier (1024 caractères au plus)")


def send(a, source: str, call) -> list[str]:
    if not source:
        raise ErreurCli("ORCH_TACHE absent : telegram s'emploie depuis une tâche")
    if a.texte or a.validation or a.choix or a.geste or a.tache:
        raise ErreurCli("--fichier s'emploie seul : la légende va dans --legende")
    call("POST", "/telegram/fichier",
            {"tache": source, "chemin": os.path.abspath(a.upload), "legende": a.caption})
    return ["fichier envoyé sur Telegram ; la réponse te reviendra en message"]
