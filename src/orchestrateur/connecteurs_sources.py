"""Connecteurs déclarés dans les configurations des assistants : lecture seule.

Rôle : lire, pour chacun des cinq assistants, les serveurs MCP, plugins et connecteurs d'éditeur
déclarés sur le poste, et les rendre sous une forme commune.
Frontières : aucune écriture, aucun lancement ; la définition brute d'un connecteur (qui peut porter
un secret) reste dans le processus — elle n'est ni sérialisée ni journalisée ; le choix par tâche
est à `connecteurs.py`.
Invariants portés : INV-CONN-1.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .accueil_sources import maison

__all__ = ["ASSISTANTS", "Declaration", "declarations", "chemin_config", "maison"]

ASSISTANTS = ("claude", "codex", "opencode", "copilot", "agy")
JOURNAL = logging.getLogger(__name__)
# Une application Codex sans nom lisible ne dit rien à la personne qui choisit.
APP_ANONYME = re.compile(r"^(app|connector)[-_][0-9a-f]{8,}$")
# Chaîne JSON (gardée telle quelle) ou commentaire (retiré) : les `//` d'une URL restent.
JSONC = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)
VIRGULE_FINALE = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])', re.DOTALL)


@dataclass
class Declaration:
    nom: str
    assistant: str
    source: str  # utilisateur | plugin | editeur
    transport: str = ""  # stdio | http | "" (plugin, connecteur d'éditeur)
    definition: dict = field(default_factory=dict, repr=False)  # INV-CONN-1 : jamais rendue
    actif: bool = True


def dossier(base: Path, assistant: str) -> Path:
    """Dossier de configuration ; la variable de l'assistant ne vaut que pour le vrai compte."""
    variable, defaut = {"claude": ("", ".claude"), "codex": ("CODEX_HOME", ".codex"),
                        "opencode": ("XDG_CONFIG_HOME", ".config/opencode"),
                        "copilot": ("COPILOT_HOME", ".copilot"), "agy": ("", ".gemini")}[assistant]
    if variable and os.environ.get(variable) and not os.environ.get("ORCH_ACCUEIL_HOME") \
            and base == Path.home():
        autre = Path(os.environ[variable])
        return autre / "opencode" if assistant == "opencode" else autre
    return base / defaut


def chemin_config(base: Path, assistant: str) -> Path:
    """Fichier principal des connecteurs de l'assistant (existant ou attendu)."""
    if assistant == "claude":
        return base / ".claude.json"
    d = dossier(base, assistant)
    if assistant == "opencode":
        return next((p for n in ("opencode.jsonc", "opencode.json") if (p := d / n).is_file()),
                    d / "opencode.json")
    return d / {"codex": "config.toml", "copilot": "mcp-config.json",
                "agy": "config/mcp_config.json"}[assistant]


def lire(chemin: Path) -> dict:
    """Contenu d'une configuration ; {} si absente ou illisible (le message d'erreur est tu)."""
    try:
        texte = chemin.read_text(encoding="utf-8-sig")
        if chemin.suffix == ".toml":
            d = tomllib.loads(texte)
        else:
            if chemin.suffix == ".jsonc" or chemin.name in ("opencode.json", "config.json"):
                texte = JSONC.sub(lambda m: m.group(1) or "", texte)
                texte = VIRGULE_FINALE.sub(lambda m: m.group(1) or "", texte)
            d = json.loads(texte)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        # INV-CONN-1 : l'exception peut citer le contenu ; seul le nom du fichier est journalisé.
        JOURNAL.warning("configuration de connecteurs illisible : %s", chemin.name)
        return {}
    return d if isinstance(d, dict) else {}


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def _transport(d: dict) -> str:
    if d.get("url") or d.get("serverUrl") or d.get("httpUrl") \
            or str(d.get("type")) in ("http", "sse", "remote", "streamable-http"):
        return "http"
    return "stdio" if d.get("command") else ""


def _serveurs(assistant: str, table, actif=lambda d: True) -> list[Declaration]:
    return [Declaration(str(n), assistant, "utilisateur", _transport(_dict(d)), _dict(d),
                        bool(actif(_dict(d)))) for n, d in _dict(table).items()]


def _plugins(assistant: str, table) -> list[Declaration]:
    """`{nom@marché: état}` : l'état est un booléen ou une table `enabled`."""
    return [Declaration(str(n), assistant, "plugin",
                        actif=bool(v.get("enabled", True) if isinstance(v, dict) else v))
            for n, v in _dict(table).items()]


def _claude(base: Path) -> list[Declaration]:
    compte = lire(base / ".claude.json")
    sortie = _serveurs("claude", compte.get("mcpServers"))
    editeur = compte.get("claudeAiMcpEverConnected")
    sortie += [Declaration(str(n), "claude", "editeur")
               for n in (editeur if isinstance(editeur, list) else [])]
    reglages = lire(dossier(base, "claude") / "settings.json")
    return sortie + _plugins("claude", reglages.get("enabledPlugins"))


def _codex(base: Path) -> list[Declaration]:
    racine = dossier(base, "codex")
    conf = lire(racine / "config.toml")
    sortie = _serveurs("codex", conf.get("mcp_servers"), lambda d: d.get("enabled", True))
    apps: set[str] = set()
    for fichier in racine.glob("plugins/cache/*/*/*/.app.json"):
        apps |= {str(n) for n in _dict(lire(fichier).get("apps")) if not APP_ANONYME.match(str(n))}
    sortie += [Declaration(n, "codex", "editeur") for n in sorted(apps)]
    return sortie + _plugins("codex", conf.get("plugins"))


def opencode_serveurs(base: Path) -> tuple[dict, bool]:
    """Serveurs d'OpenCode, et vrai s'ils sont au format 2 (sous `mcp.servers`).

    OpenCode fusionne ses trois fichiers globaux (constaté en 1.18) : en ignorer un laisserait
    ses serveurs actifs sur une tâche restreinte.
    """
    serveurs: dict[str, dict] = {}
    v2 = False
    for fichier in ("config.json", "opencode.json", "opencode.jsonc"):
        table = _dict(lire(dossier(base, "opencode") / fichier).get("mcp"))
        if isinstance(table.get("servers"), dict):
            v2, table = True, table["servers"]
        for nom, valeur in table.items():
            serveurs[str(nom)] = {**serveurs.get(str(nom), {}), **_dict(valeur)}
    return serveurs, v2


def _opencode(base: Path) -> list[Declaration]:
    serveurs, v2 = opencode_serveurs(base)
    return _serveurs("opencode", serveurs,
                     lambda d: not d.get("disabled") if v2 else d.get("enabled", True))


def _copilot(base: Path) -> list[Declaration]:
    racine = dossier(base, "copilot")
    sortie = _serveurs("copilot", lire(racine / "mcp-config.json").get("mcpServers"))
    if racine.is_dir():  # serveur intégré à l'assistant : présent sans être déclaré
        sortie.append(Declaration("github-mcp-server", "copilot", "editeur"))
    return sortie


def _agy(base: Path) -> list[Declaration]:
    vus: dict[str, Declaration] = {}
    for relatif in ("config/mcp_config.json", "antigravity/mcp_config.json"):
        for d in _serveurs("agy", lire(dossier(base, "agy") / relatif).get("mcpServers"),
                           lambda d: not d.get("disabled")):
            vus.setdefault(d.nom, d)
    return list(vus.values())


_LECTEURS = {"claude": _claude, "codex": _codex, "opencode": _opencode,
             "copilot": _copilot, "agy": _agy}


def declarations(base: Path, assistant: str) -> list[Declaration]:
    """Connecteurs de l'assistant ; liste vide pour un assistant sans lecteur."""
    lecteur = _LECTEURS.get(assistant)
    return lecteur(base) if lecteur else []
