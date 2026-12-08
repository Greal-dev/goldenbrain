"""Connecteurs des assistants : inventaire sans secret, sonde, choix d'un tour d'après la tâche.

Rôle : tirer de `connecteurs_sources.py` et du registre GoldenBrain la vue montrée à l'écran ;
éprouver qu'un connecteur est joignable sans le lancer ni rien lui envoyer ; traduire la clé
`connecteurs:` d'une tâche en section de conf du tour ; dire ce que ce choix donnerait (`profils`, pour l'alerte).
Frontières : aucune écriture dans une configuration d'assistant ni dans le vault ; le registre et ses
secrets sont à `connecteurs_registre.py`, leur traduction à `connecteurs_traduction.py`, la ligne de
commande aux adaptateurs ; les routes sont à `api_connecteurs.py`.
Invariants portés : INV-CONN-1, INV-CONN-2, INV-CONN-5, INV-MCP-1.
"""

from __future__ import annotations

import logging
import re
import socket
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import connecteurs_classement as classement
from . import connecteurs_registre as registre
from . import connecteurs_sources as sources
from . import connecteurs_traduction as traduction
from . import langues
from .connecteurs_sources import ASSISTANTS, Declaration, maison
from .harnais.processus import resoudre

__all__ = ["ASSISTANTS", "maison", "inventaire", "tester", "demandes", "conf_tour", "non_fournis", "profils"]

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


def _definition(e: registre.Entree) -> dict:
    """Forme commune d'une entrée du registre pour `_cible`, `_sonder` et le décompte des variables."""
    return {"command": e.commande, "args": e.arguments, "env_vars": list(e.secrets)} if e.transport == "stdio" \
        else {"url": e.url, "env_vars": list(e.secrets)}


def _declarations(assistant: str, base: Path, donnees) -> list[Declaration]:
    """Connecteurs de l'assistant, ceux du registre GoldenBrain en tête. Un nom que l'assistant déclare
    lui-même garde sa propre définition : deux définitions d'un serveur ne se mêlent pas."""
    propres = sources.declarations(base, assistant)
    if donnees is None or assistant not in PAR_TACHE:
        return propres
    pris = {d.nom for d in propres}
    return [Declaration(e.nom, assistant, "goldenbrain", e.transport, _definition(e),
                        registre.secrets_presents(donnees, e))  # actif : tous ses secrets sont au coffre
            for e in registre.lire(donnees) if e.nom not in pris] + propres


def _choisissable(d: Declaration) -> bool:
    """Cocher ce connecteur sur une tâche de cet assistant a-t-il un effet sur ses tours ?"""
    if d.source == "goldenbrain":
        return d.actif
    if d.assistant == "codex":
        return d.source == "editeur" or (d.source == "utilisateur" and _nom_visable(d.nom))
    return d.assistant in PAR_TACHE and d.source == "utilisateur"


def _vue(d: Declaration) -> dict:
    nb = sum(len(v) for k in VARIABLES if isinstance(v := d.definition.get(k), (dict, list)))
    return {"transport": d.transport, "cible": _cible(d), "source": d.source,
            "transposable": d.source in ("utilisateur", "goldenbrain") and bool(d.transport),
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
        lus[nom] = _declarations(nom, base, getattr(config, "donnees", None))
        assistants.append({"nom": nom, "disponible": disponible, "defaut": _defaut(nom, reglage),
                           "isolation": "par_tache" if nom in PAR_TACHE else "config_seule",
                           "accord": nom == "claude",  # INV-CONN-4 : seul Claude Code a la demande d'accord (hook éprouvé)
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
            etat = "pret" if d.actif else "secret_manquant" if d.source == "goldenbrain" else "desactive"
            # INV-CONN-4 : la demande d'accord ne couvre que les connecteurs GoldenBrain de Claude Code, et Codex ou
            # OpenCode ne reçoivent d'eux que la lecture ; ce que l'assistant déclare lui-même agit sans accord,
            # choisi par tâche ou hérité.
            par[assistant] = {"present": True, "etat": etat, "choisissable": _choisissable(d),
                              "sans_accord": d.source != "goldenbrain", **vue}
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


def tester(assistant: str, nom: str, base: Path, donnees=None) -> dict | None:
    """Sonde d'un connecteur de l'inventaire ; None hors inventaire (rien d'arbitraire n'est essayé)."""
    liste = _declarations(assistant, base, donnees) if assistant in ASSISTANTS else []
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


def non_fournis(assistant: str, noms: list[str], base: Path, donnees=None) -> list[str]:
    """Connecteurs demandés que le choix par tâche ne donnera pas à cet assistant."""
    connus = {d.nom for d in _declarations(assistant, base, donnees) if _choisissable(d)}
    return [n for n in noms if n not in connus]


def _profil(nom: str, definition: dict, ecriture: bool, garde: bool) -> dict:
    """`texte` ne sert qu'à chercher une source externe (INV-CONN-5) : il n'est jamais rendu."""
    c, a = definition.get("command"), definition.get("args")
    mots = [nom, *(c if isinstance(c, list) else [c]), *(a if isinstance(a, list) else []),
            *(definition.get(k) for k in ("url", "serverUrl", "httpUrl"))]
    return {"nom": nom, "texte": " ".join(str(m) for m in mots if m), "ecriture": ecriture, "garde": garde}


def profils(assistant: str, fm: dict, choix: list[str], base: Path, donnees=None, reglage: dict | None = None) -> list[dict]:
    """Ce que le tour recevrait pour ce choix, vu par l'alerte de combinaison (INV-CONN-5).

    Par connecteur : le texte où chercher une source externe, si une écriture est atteignable, si la garde
    d'accord (INV-CONN-4) la couvre. Un connecteur de l'assistant n'a pas de garde et sa nature d'outils est
    inconnue : il compte comme pouvant écrire. Sur l'héritage (tâche `mcp: heritage`, assistant sans choix par
    tâche, ou choix vide dont le défaut est l'héritage) toute la configuration de l'assistant s'applique.
    """
    if fm.get("mcp") == "heritage" or assistant not in PAR_TACHE or (not choix and _defaut(assistant, reglage or {}) == "heritage"):
        return [_profil(d.nom, d.definition, True, False) for d in sources.declarations(base, assistant) if d.actif]
    propres = traduction.fournis(assistant, choix, base, donnees, reglage or {})  # Codex et OpenCode : lecture seule déjà exigée
    sortie = [_profil(e.nom, _definition(e), not traduction.lecture_seule(e), assistant == "claude") for e in propres]
    pris = {e.nom for e in propres}
    return sortie + [_profil(d.nom, d.definition, True, False) for d in sources.declarations(base, assistant)
                     if d.nom in choix and d.nom not in pris and _choisissable(d)]


def _secrets(conf: dict, assistant: str, propres: list, donnees) -> dict:
    """Références (variable -> fichier du coffre) des connecteurs GoldenBrain du tour ; des chemins, jamais des valeurs."""
    refs = {k: v for e in propres for k, v in traduction.references(assistant, e, donnees).items()}
    return {"mcp_secrets": {**conf.get("mcp_secrets", {}), **refs}} if refs else {}


def _garde(propres: list) -> dict:
    """Liste blanche des outils d'un tour (INV-CONN-3) : les outils que la dernière sonde a vus ET que la personne
    a classés lecture. Un connecteur jamais sondé n'expose aucun outil ; un nom inconnu ou nouveau est refusé."""
    if not propres:
        return {}
    autorises, soumis = [], []  # INV-CONN-4 : la lecture passe ; l'écriture (ou l'inconnu) attend l'accord de la personne
    for e in propres:
        for n in sorted(e.vus):
            (autorises if classement.effectif(n, e.surcharges) == classement.LECTURE else soumis).append(f"mcp__{e.nom}__{n}")
    return {"mcp_garde": {"serveurs": [e.nom for e in propres], "autorises": autorises, "soumis": soumis}}


def _conf_claude(conf: dict, choix: list[str], base: Path, donnees, propres: list) -> dict:
    serveurs = {d.nom: d.definition for d in sources.declarations(base, "claude")
                if d.source == "utilisateur" and d.nom in choix}
    serveurs |= {e.nom: traduction.claude(e) for e in propres}
    sortie = {**conf, "mcp": "aucun"}  # la sélection prime sur un `heritage` du poste
    # Au codespace, les définitions du poste (chemins, secrets) ne partent pas.
    if serveurs and donnees and not conf.get("distant"):
        sortie |= {"mcp_serveurs": serveurs, "mcp_dossier": str(Path(donnees) / "etat"),
                   **_secrets(conf, "claude", propres, donnees), **_garde(propres)}
    return sortie


def _conf_codex(conf: dict, choix: list[str], base: Path, propres: list, donnees) -> dict:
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
    for e in propres:  # INV-CONN-2 : définis par -c, références de variables seulement
        paires += traduction.codex(e)
    return {**conf, "mcp_overrides": paires, **_secrets(conf, "codex", propres, donnees)}


def _conf_opencode(conf: dict, choix: list[str], base: Path, propres: list, donnees) -> dict:
    """Seuls des drapeaux et des références partent : une définition copiée ou un secret dans
    l'environnement de configuration serait lisible par l'agent."""
    if conf.get("distant"):
        return conf
    noms = [d.nom for d in sources.declarations(base, "opencode")]
    sortie = conf
    if noms:
        if sources.opencode_serveurs(base)[1]:
            contenu = {"mcp": {"servers": {n: {"disabled": n not in choix} for n in noms}}}
        else:
            contenu = {"mcp": {n: {"enabled": n in choix} for n in noms}}
        sortie = {**conf, "opencode_mcp_env": contenu}
    if propres:  # la forme (format 1 ou 2) est celle de l'OpenCode qui sera lancé : choisie par l'adaptateur
        sortie = {**sortie, "opencode_mcp_definitions": {e.nom: traduction.opencode(e) for e in propres},
                  **_secrets(conf, "opencode", propres, donnees)}
    return sortie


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
    if choix and (manquants := non_fournis(assistant, choix, base, donnees)):
        JOURNAL.warning("connecteurs non fournis par %s : %s", assistant, ", ".join(manquants))
    propres = traduction.fournis(assistant, choix, base, donnees, conf) if assistant in PAR_TACHE else []
    if assistant == "claude":
        return _conf_claude(conf, choix, base, donnees, propres)
    if assistant == "codex":
        return _conf_codex(conf, choix, base, propres, donnees)
    if assistant == "opencode":
        return _conf_opencode(conf, choix, base, propres, donnees)
    return conf  # Copilot et Antigravity gardent leur configuration (lot 1)
