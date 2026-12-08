"""Prudence des agents : niveau de liberté réglé dans l'interface (`[prudence] niveau` de `config.toml`).

Rôle : traduire le niveau (« libre » = arguments sans confirmation, « limite » = écriture limitée au dossier
de travail) en arguments effectifs de chaque harnais, au lancement de chaque tour.
Frontières : données et calcul seuls, sans import du paquet (`config` l'importe) ; l'écriture du réglage est
à `api_prudence`, l'application aux tours à `compactage.instancier`, `roles` et `executeur` (ordinateur
d'appoint : niveau reçu du poste principal, bac à sable détecté sur place).
Invariants portés : INV-PRUDENCE-1.
"""

from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass

NIVEAUX = ("libre", "limite")

# Arguments « sans confirmation » livrés par `config.exemple.toml` : seuls eux cèdent au niveau « limite ».
LIBRE = {
    "claude": ["--dangerously-skip-permissions"],
    "codex": ["--dangerously-bypass-approvals-and-sandbox", "--skip-git-repo-check"],
    "opencode": ["--auto"],
    "copilot": ["--allow-all-tools", "--no-ask-user"],
    "agy": ["--dangerously-skip-permissions"],
}

# INV-PRUDENCE-1 : mode restreint vérifié sur le binaire (30/11, claude 2.1.332, codex-cli 0.166.0).
# Claude : écritures acceptées dans le dossier de travail seulement ; toute autre demande d'autorisation
# (commande, écriture ailleurs, réseau) est refusée d'office, sans question qui bloquerait le tour.
# Codex : bac à sable du système (écriture au dossier de travail et au temporaire), jamais de demande ;
# `-c` plutôt que `--sandbox`, que `codex exec resume|fork` refusent.
LIMITE = {
    "claude": ["--permission-mode", "acceptEdits", "--permission-prompts", "none"],
    "codex": ["-c", 'sandbox_mode="workspace-write"', "-c", 'approval_policy="never"', "--skip-git-repo-check"],
    "opencode": [],  # `--auto` retiré ; la restriction elle-même est `POLITIQUE_OPENCODE`
}

# INV-PRUDENCE-1 : OpenCode, refus par défaut (essais réels du 05/12 sur 1.18.35 et 2.4.5, malgré une
# configuration globale et de dossier qui rouvraient tout). Lecture et écriture dans le dossier de travail ;
# commandes, outils MCP, réseau et reste du disque refusés ; la configuration d'OpenCode n'est pas modifiable.
# Interdire les seuls `bash` et `edit` ne suffit pas : la 2.x a d'autres outils qui exécutent des commandes.
_REGLES = {"*": "deny", "read": "allow", "glob": "allow", "grep": "allow", "list": "allow", "todowrite": "allow",
           "edit": {"*": "allow", "*opencode.json*": "deny", "*.opencode/*": "deny", "*.config/opencode/*": "deny"},
           "external_directory": "deny"}
POLITIQUE_OPENCODE = {"permission": _REGLES,
                      "agent": {a: {"permission": _REGLES} for a in ("build", "plan", "general")}}

# INV-PRUDENCE-1 : bac à sable de Claude Code (clés `sandbox.*` du schéma de claude 2.1.332, essai réel du 30/11).
# Une commande n'est approuvée que si elle tourne enfermée (bubblewrap) : écriture au dossier de travail,
# réseau refusé sans question (`strictAllowlist` sans liste de domaines), aucune sortie du bac permise.
# Sans bac utilisable, Claude retombe sur le flux d'autorisation, donc sur le refus d'office (vérifié).
BAC_CLAUDE = {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                          "network": {"strictAllowlist": True}}}


def bac_a_sable() -> bool:
    """Bac à sable de Claude Code utilisable ici : Linux avec bubblewrap et socat (ses deux prérequis)."""
    return sys.platform.startswith("linux") and all(shutil.which(c) for c in ("bwrap", "socat"))


def arguments_limite(nom: str, bac: bool | None = None) -> list[str]:
    """Arguments « limité » d'un harnais ; Claude y gagne ses commandes enfermées si le bac à sable est là."""
    args = list(LIMITE[nom])
    if nom == "claude" and (bac_a_sable() if bac is None else bac):
        args += ["--settings", json.dumps(BAC_CLAUDE)]
    return args


@dataclass
class ConfigPrudence:
    niveau: str = "libre"

    def __post_init__(self):
        if self.niveau not in NIVEAUX:
            raise ValueError(f"prudence.niveau : {' ou '.join(NIVEAUX)} attendu")


def personnalise(nom: str, conf: dict) -> bool:
    """Arguments posés à la main dans `[harnais.<nom>]`, autres que ceux livrés."""
    return "arguments" in conf and list(conf["arguments"]) not in ([], LIBRE.get(nom))


def appliquer(niveau: str, nom: str, conf: dict, bac: bool | None = None) -> dict:
    """Conf du tour : arguments du niveau ; des arguments personnalisés priment toujours (INV-PRUDENCE-1)."""
    if niveau != "limite" or nom not in LIMITE or personnalise(nom, conf):
        return conf
    politique = {"politique": POLITIQUE_OPENCODE} if nom == "opencode" else {}
    return {**conf, "arguments": arguments_limite(nom, bac), **politique}


def niveau_de(config) -> str:
    return getattr(getattr(config, "prudence", None), "niveau", "libre")


def du_tour(config, nom: str, conf: dict) -> dict:
    """`appliquer` au niveau courant de la config en mémoire : relu à chaque tour, effet sans redémarrage."""
    return appliquer(niveau_de(config), nom, conf)


def recu(niveau) -> str:
    """Niveau reçu du poste principal par un ordinateur d'appoint. Absent (poste principal plus ancien) :
    « libre », comportement d'avant ; inconnu : « limite » (INV-PRUDENCE-1 : dans le doute, on restreint)."""
    return "libre" if not niveau else niveau if niveau in NIVEAUX else "limite"


def vue(niveau: str, harnais: dict[str, dict], noms) -> dict:
    """État lu par l'interface : niveau et, par harnais, ce que « limité » fait réellement ; `bac` dit si les
    commandes de Claude passent par le bac à sable (sinon elles sont refusées), `None` pour les autres."""
    bac = bac_a_sable()
    return {"niveau": niveau, "niveaux": list(NIVEAUX), "harnais": [
        {"nom": n, "limitable": n in LIMITE, "personnalise": personnalise(n, harnais.get(n, {})),
         "bac": bac if n == "claude" else None,
         "arguments": appliquer(niveau, n, harnais.get(n, {}), bac).get("arguments", [])} for n in noms]}
