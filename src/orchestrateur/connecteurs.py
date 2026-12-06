"""Connecteurs des assistants : inventaire sans secret, sonde, choix d'un tour d'après la tâche.

Rôle : tirer de `connecteurs_sources.py` la vue montrée à l'écran ; éprouver qu'un connecteur est
joignable sans le lancer ni rien lui envoyer ; traduire la clé `connecteurs:` d'une tâche en
section de conf du tour.
Frontières : aucune écriture dans une configuration d'assistant ni dans le vault ; la traduction en
ligne de commande appartient aux adaptateurs ; les routes sont à `api_connecteurs.py`.
Invariants portés : INV-CONN-1, INV-MCP-1.
"""

from __future__ import annotations

import logging
import re
import socket
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import connecteurs_sources as sources
from . import langues
from .connecteurs_sources import ASSISTANTS, Declaration, maison
from .harnais.processus import resoudre

__all__ = ["ASSISTANTS", "maison", "inventaire", "tester", "demandes", "conf_tour", "non_fournis"]

JOURNAL = logging.getLogger(__name__)
PAR_TACHE = ("claude", "codex", "opencode")  # assistants dont le tour se règle sans toucher leur conf
NAVIGATEUR = re.compile(r"playwright|puppeteer|chrom(e|ium)|browser|navigateur", re.I)
VARIABLES = ("env", "environment", "headers", "http_headers", "env_http_headers", "env_vars")


def _est_fichier(texte: str) -> bool:
    try:
        return Path(texte).is_file()
    except OSError:  # ligne de commande trop longue pour être un nom de fichier
        return False


def _commande(d: Declaration) -> str:
    """Premier élément de la commande (OpenCode la donne en liste)."""
    c = d.definition.get("command")
    return str((c[0] if c else "") if isinstance(c, list) else c or "")


def _cible(d: Declaration) -> str:
    """Ce qu'on peut montrer : nom du programme, ou schéma, hôte et port de l'adresse (INV-CONN-1)."""
    if d.transport == "stdio":
        texte = _commande(d).strip()
        if not _est_fichier(texte):  # une ligne de commande entière : les arguments peuvent porter un jeton
            texte = (texte.split() or [""])[0]
        return "" if "=" in texte else re.split(r"[/\\]", texte)[-1]
    if d.transport == "http":
        try:
            u = urlsplit(str(d.definition.get("url") or d.definition.get("serverUrl")
                             or d.definition.get("httpUrl") or ""))
            port = f":{u.port}" if u.port else ""
        except ValueError:
            return ""
        # Le chemin porte souvent un jeton, sous des formes qu'aucun filtre ne reconnaît toutes.
        return f"{u.scheme}://{u.hostname}{port}" if u.hostname else ""
    return ""


def _lourd(d: Declaration) -> bool:
    """Serveur local qui pilote un navigateur : environ 200 Mo de mémoire par tour."""
    if d.transport != "stdio":
        return False
    c, a = d.definition.get("command"), d.definition.get("args")
    mots = [d.nom, *(c if isinstance(c, list) else [c]), *(a if isinstance(a, list) else [])]
    return any(NAVIGATEUR.search(str(m)) for m in mots)


def _nom_visable(nom: str) -> bool:
    """Codex ne sait pas désigner en ligne de commande un serveur au nom portant `.`, `=` ou `"`."""
    return not any(c in nom for c in '.="')


def _choisissable(d: Declaration) -> bool:
    """Cocher ce connecteur sur une tâche de cet assistant a-t-il un effet sur ses tours ?"""
    if d.assistant == "codex":
        return d.source == "editeur" or (d.source == "utilisateur" and _nom_visable(d.nom))
    return d.assistant in PAR_TACHE and d.source == "utilisateur"


def _vue(d: Declaration) -> dict:
    nb = sum(len(v) for k in VARIABLES if isinstance(v := d.definition.get(k), (dict, list)))
    return {"transport": d.transport, "cible": _cible(d), "source": d.source,
            "transposable": d.source == "utilisateur" and bool(d.transport),
            "lourd": _lourd(d), "nb_variables": nb}


def _court(base: Path, chemin: Path) -> str:
    try:
        return "~/" + chemin.relative_to(base).as_posix()
    except ValueError:
        return str(chemin)


def _defaut(assistant: str, reglage: dict) -> str:
    """Ce que reçoit une tâche sans `connecteurs:` : INV-MCP-1 sur Claude, sinon la conf de l'assistant."""
    if assistant == "claude":
        return "heritage" if reglage.get("mcp") == "heritage" else "aucun"
    return "aucun" if assistant in PAR_TACHE and reglage.get("mcp") == "aucun" else "heritage"


def inventaire(base: Path, config) -> dict:
    """Vue de `GET /api/connecteurs` ; aucune valeur d'environnement, d'en-tête ni d'argument."""
    assistants, lus = [], {}
    for nom in ASSISTANTS:
        reglage = config.harnais.get(nom, {}) if config else {}
        try:
            resoudre(str(reglage.get("commande", nom)))
            disponible = True
        except (OSError, ValueError):
            disponible = False
        lus[nom] = sources.declarations(base, nom)
        assistants.append({"nom": nom, "disponible": disponible, "defaut": _defaut(nom, reglage),
                           "isolation": "par_tache" if nom in PAR_TACHE else "config_seule",
                           "config": _court(base, sources.chemin_config(base, nom))})
    connecteurs = []
    for nom in sorted({d.nom for liste in lus.values() for d in liste}, key=str.lower):
        par, resume = {}, None
        for assistant in ASSISTANTS:
            d = next((d for d in lus[assistant] if d.nom == nom), None)
            if d is None:
                par[assistant] = {"present": False, "etat": "absent"}
                continue
            vue = _vue(d)
            if resume is None or (vue["transport"] and not resume["transport"]):
                resume = vue
            par[assistant] = {"present": True, "etat": "pret" if d.actif else "desactive",
                              "choisissable": _choisissable(d), **vue}
        connecteurs.append({"nom": nom, **resume, "par_harnais": par})
    return {"harnais": assistants, "connecteurs": connecteurs,
            "assistant_defaut": config.moteur.harnais_defaut if config else "claude"}


def _sonder(d: Declaration) -> tuple[bool, str]:
    cible = _cible(d)
    if d.transport == "stdio":
        try:
            resoudre(_commande(d).strip())
        except (OSError, ValueError):
            return False, langues.t("serveur.connecteurs.programme_introuvable", cible=cible)
        return True, langues.t("serveur.connecteurs.programme_present", cible=cible)
    if d.transport == "http":
        try:
            u = urlsplit(str(d.definition.get("url") or d.definition.get("serverUrl")
                             or d.definition.get("httpUrl") or ""))
            hote, port = u.hostname, u.port or (80 if u.scheme == "http" else 443)
        except ValueError:
            hote, port = None, 0
        if not hote:
            return False, langues.t("serveur.connecteurs.adresse_illisible")
        lieu = f"{hote}:{port}"
        try:  # connexion seule : aucune donnée ni secret envoyés (INV-CONN-1)
            socket.create_connection((hote, port), timeout=5).close()
        except (OSError, ValueError):
            return False, langues.t("serveur.connecteurs.injoignable", lieu=lieu)
        return True, langues.t("serveur.connecteurs.joignable", lieu=lieu)
    return False, langues.t("serveur.connecteurs.rien_a_tester")


def tester(assistant: str, nom: str, base: Path) -> dict | None:
    """Sonde d'un connecteur de l'inventaire ; None hors inventaire (rien d'arbitraire n'est essayé)."""
    liste = sources.declarations(base, assistant) if assistant in ASSISTANTS else []
    if not (d := next((d for d in liste if d.nom == nom), None)):
        return None
    debut = time.monotonic()
    ok, detail = _sonder(d)
    return {"ok": ok, "detail": detail, "duree_ms": int((time.monotonic() - debut) * 1000)}


def demandes(fm: dict) -> list[str]:
    """Connecteurs accordés à la tâche par sa fiche (`connecteurs:`), sans doublon."""
    v = fm.get("connecteurs")
    liste = [v] if isinstance(v, str) else v if isinstance(v, list) else []
    # Un élément vide, booléen ou imbriqué n'est pas un nom ; un saut de ligne forgerait le journal.
    return list(dict.fromkeys(s for x in liste if isinstance(x, str) and (s := x.strip()) and s.isprintable()))


def non_fournis(assistant: str, noms: list[str], base: Path) -> list[str]:
    """Connecteurs demandés que le choix par tâche ne donnera pas à cet assistant."""
    connus = {d.nom for d in sources.declarations(base, assistant) if _choisissable(d)}
    return [n for n in noms if n not in connus]


def _conf_claude(conf: dict, choix: list[str], base: Path, donnees) -> dict:
    serveurs = {d.nom: d.definition for d in sources.declarations(base, "claude")
                if d.source == "utilisateur" and d.nom in choix}
    sortie = {**conf, "mcp": "aucun"}  # la sélection prime sur un `heritage` du poste
    # Au codespace, les définitions du poste (chemins, secrets) ne partent pas.
    if serveurs and donnees and not conf.get("distant"):
        sortie |= {"mcp_serveurs": serveurs, "mcp_dossier": str(Path(donnees) / "etat")}
    return sortie


def _conf_codex(conf: dict, choix: list[str], base: Path) -> dict:
    deja = [str(a) for a in conf.get("arguments", [])]  # ce que la personne a posé à la main prime
    # Désigner un serveur absent fait échouer Codex : seuls ceux qu'il déclare sont nommés, et au
    # codespace (conf distante inconnue d'ici) aucun.
    liste = [] if conf.get("distant") else sources.declarations(base, "codex")
    serveurs = {d.nom for d in liste if d.source == "utilisateur"}
    paires: list[str] = []
    for nom in sorted(serveurs):
        cle = f"mcp_servers.{nom}.enabled"
        if _nom_visable(nom) and not any(cle in a for a in deja):
            paires += ["-c", f"{cle}={'true' if nom in choix else 'false'}"]
    apps = any(d.source == "editeur" and d.nom in choix and d.nom not in serveurs for d in liste)
    if not apps and not any("features.apps" in a for a in deja):
        paires += ["-c", "features.apps=false"]
    return {**conf, "mcp_overrides": paires}


def _conf_opencode(conf: dict, choix: list[str], base: Path) -> dict:
    """Seuls des drapeaux partent : une définition copiée dans l'environnement serait lisible par l'agent."""
    noms = [d.nom for d in sources.declarations(base, "opencode")]
    if not noms or conf.get("distant"):
        return conf
    if sources.opencode_serveurs(base)[1]:
        contenu = {"mcp": {"servers": {n: {"disabled": n not in choix} for n in noms}}}
    else:
        contenu = {"mcp": {n: {"enabled": n in choix} for n in noms}}
    return {**conf, "opencode_mcp_env": contenu}


def conf_tour(assistant: str, conf: dict, fm: dict, base: Path, donnees=None) -> dict:
    """Section de conf du harnais pour ce tour.

    `mcp: heritage` sur la tâche : rien ne change. Sans `connecteurs:`, Claude Code garde son
    défaut (INV-MCP-1) et les autres ne coupent rien, sauf réglage `mcp = "aucun"` du poste.
    """
    if fm.get("mcp") == "heritage":
        return conf
    choix = demandes(fm)
    if not choix and (assistant == "claude" or conf.get("mcp") != "aucun"):
        return conf
    if choix and (manquants := non_fournis(assistant, choix, base)):
        JOURNAL.warning("connecteurs non fournis par %s : %s", assistant, ", ".join(manquants))
    if assistant == "claude":
        return _conf_claude(conf, choix, base, donnees)
    if assistant == "codex":
        return _conf_codex(conf, choix, base)
    if assistant == "opencode":
        return _conf_opencode(conf, choix, base)
    return conf  # Copilot et Antigravity gardent leur configuration (lot 1)
