"""Traduction d'un connecteur du registre en configuration de tour, par assistant.

Rôle : choisir, parmi les connecteurs déclarés dans GoldenBrain, ceux qu'un tour peut recevoir ; en
donner la définition pour Claude Code, Codex et OpenCode, avec des RÉFÉRENCES de variables (jamais
une valeur) ; dire quels fichiers du coffre alimentent quelles variables du tour.
Frontières : ne lit aucune valeur de secret (`connecteurs_registre.valeur_secret` n'est appelé que
par `harnais/mcp_tour.environnement`, au lancement) ; n'écrit rien ; le choix des connecteurs d'une
tâche est à `connecteurs.py`.
Invariants portés : INV-CONN-2, INV-CONN-1.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from . import connecteurs_classement as classement
from . import connecteurs_registre as registre
from . import connecteurs_sources as sources
from .connecteurs_registre import Entree, variable

JOURNAL = logging.getLogger(__name__)


def _ref_claude(e: Entree, cle: str) -> str:
    return "${" + variable(e.nom, cle) + "}"


def claude(e: Entree) -> dict:
    """Définition pour `--mcp-config` : `${VAR}` est développé par Claude Code au démarrage."""
    if e.transport == "http":
        d: dict = {"type": "http", "url": e.url}
        if e.secrets:
            d["headers"] = {"Authorization": f"Bearer {_ref_claude(e, e.secrets[0])}"}
        return d
    d = {"type": "stdio", "command": e.commande, "args": list(e.arguments)}
    if e.secrets:
        d["env"] = {c: _ref_claude(e, c) for c in e.secrets}
    return d


def opencode(e: Entree) -> dict:
    """Définition pour `OPENCODE_CONFIG_CONTENT` : `{env:VAR}` est résolu par OpenCode."""
    if e.transport == "http":
        d: dict = {"type": "remote", "url": e.url, "oauth": False}
        if e.secrets:
            d["headers"] = {"Authorization": "Bearer {env:" + variable(e.nom, e.secrets[0]) + "}"}
        return d
    d = {"type": "local", "command": [e.commande, *e.arguments]}
    if e.secrets:
        d["environment"] = {c: "{env:" + variable(e.nom, c) + "}" for c in e.secrets}
    return d


def _toml(v) -> str:
    return json.dumps(v, ensure_ascii=False)  # chaîne ou liste de chaînes : TOML valide (jamais de \u : substitut d'emoji refusé)


def codex(e: Entree) -> list[str]:
    """Paires `-c` pour Codex. `env_vars` transmet une variable de Codex SOUS LE MÊME NOM au serveur
    (aucune interpolation dans `env`) : le tour reçoit donc aussi le secret sous son nom simple."""
    cle = f"mcp_servers.{e.nom}"
    if e.transport == "http":
        paires = [f"{cle}.url={_toml(e.url)}"]
        if e.secrets:
            paires.append(f"{cle}.bearer_token_env_var={_toml(variable(e.nom, e.secrets[0]))}")
    else:
        paires = [f"{cle}.command={_toml(e.commande)}", f"{cle}.args={_toml(e.arguments)}"]
        if e.secrets:
            paires.append(f"{cle}.env_vars={_toml(e.secrets)}")
    return [x for p in [*paires, f"{cle}.enabled=true"] for x in ("-c", p)]


def references(assistant: str, e: Entree, donnees) -> dict[str, str]:
    """Variable du tour -> fichier du coffre qui la porte. Des chemins, jamais des valeurs."""
    refs = {variable(e.nom, c): str(registre.fichier_secret(donnees, e.nom, c)) for c in e.secrets}
    if assistant == "codex" and e.transport == "stdio":
        refs |= {c: str(registre.fichier_secret(donnees, e.nom, c)) for c in e.secrets}
    return refs


def lecture_seule(e: Entree) -> bool:
    """Vrai si la dernière sonde a vu des outils de ce connecteur et qu'ils sont tous classés lecture."""
    return bool(e.vus) and all(classement.effectif(n, e.surcharges) == classement.LECTURE for n in e.vus)


def fournis(assistant: str, choix: list[str], base: Path, donnees, conf: dict) -> list[Entree]:
    """Connecteurs GoldenBrain cochés que ce tour peut recevoir.

    Écartés : au codespace (les secrets du poste n'y partent pas) ; un nom que l'assistant déclare
    déjà (deux définitions d'un même serveur se mêleraient) ; un secret absent du coffre ; pour
    Codex, un secret de même nom qu'un connecteur déjà pris (le nom simple est partagé).
    """
    if donnees is None or conf.get("distant"):
        return []
    pris = {d.nom for d in sources.declarations(base, assistant)}
    sortie: list[Entree] = []
    noms_simples: set[str] = set()
    for e in registre.lire(donnees):
        if e.nom not in choix or e.nom in pris or not registre.secrets_presents(donnees, e):
            continue
        if assistant in ("codex", "opencode") and not lecture_seule(e):
            # INV-CONN-3 : sans garde de hook éprouvée sur ce harnais, un connecteur qui peut écrire n'est pas proposé.
            JOURNAL.warning("connecteur %s écarté pour %s : outils d'écriture ou non sondés", e.nom, assistant)
            continue
        if assistant == "codex" and e.transport == "stdio":
            if noms_simples & set(e.secrets):
                JOURNAL.warning("connecteur %s écarté : variable déjà portée par un autre connecteur", e.nom)
                continue
            noms_simples |= set(e.secrets)
        sortie.append(e)
    return sortie
