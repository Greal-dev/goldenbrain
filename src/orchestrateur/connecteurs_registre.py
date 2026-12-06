"""Registre des connecteurs déclarés dans GoldenBrain, et leurs secrets au coffre.

Rôle : lire et écrire `<donnees>/etat/connecteurs.toml` (nom, transport, commande et arguments ou
adresse, NOMS des variables secrètes) ; ranger chaque valeur secrète par `coffre.proteger` sous
`<donnees>/etat/connecteurs-secrets/<nom>.<cle>` ; dire si elle est présente, jamais ce qu'elle vaut.
Frontières : aucune traduction vers un assistant (`connecteurs_traduction.py`) ; aucune route
(`api_connecteurs.py`) ; une valeur de secret ne sort que par `valeur_secret`, appelée au lancement
d'un tour, et n'est ni journalisée, ni mise dans un message d'erreur.
Invariants portés : INV-CONN-2, INV-TELEGRAM-2, INV-PUB-1.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shlex
import threading
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import coffre, langues
from .vault import Invalide, NonTrouve

JOURNAL = logging.getLogger(__name__)
VERROU = threading.Lock()  # lecture-modification-écriture du registre : un seul geste à la fois
FICHIER = "connecteurs.toml"
DOSSIER_SECRETS = "connecteurs-secrets"
# Nom : lettre, puis minuscules, chiffres, tirets. Jamais de tiret en tête (option), de point (Codex),
# de barre (chemin) ni de souligné (deux noms ne donneraient pas la même variable).
NOM = re.compile(r"[a-z][a-z0-9-]{0,31}")
CLE = re.compile(r"[A-Z][A-Z0-9_]{0,39}")
# Variables qui ne sont pas des secrets de connecteur : Codex reçoit un secret sous son nom simple,
# il ne doit écraser ni son environnement, ni celui de GoldenBrain, ni un chargeur de bibliothèques.
RESERVEES = re.compile(r"(ORCH_|GB_|LD_|DYLD_|PYTHON|NODE_|SSL_|CODEX_|OPENAI_|ANTHROPIC_|CLAUDE|OPENCODE"
                       r"|XDG_|TMP|TEMP$|PATH$|HOME$|USER|SHELL$|LANG|LC_|TERM$|PWD$"
                       r"|BASH_ENV$|ENV$|IFS$|PS[1-4]$|PROMPT_COMMAND$|(?:ALL|HTTP|HTTPS|NO)_PROXY$|CURL_|GIT_|NPM_CONFIG|PIP_|UV_|JAVA_|RUBY(?:OPT|LIB)|PERL(?:5|LIB))")
# Un assistant remplace ces formes par une variable ou un fichier : jamais dans une valeur déclarée.
REFERENCES = ("${", "{env:", "{file:")
TRANSPORTS = ("stdio", "http")
BOUCLE = {"localhost", "127.0.0.1", "::1"}


@dataclass
class Entree:
    nom: str
    transport: str
    commande: str = ""
    arguments: list[str] = field(default_factory=list)
    url: str = ""
    secrets: list[str] = field(default_factory=list)  # NOMS de variables ; les valeurs sont au coffre


def variable(nom: str, cle: str) -> str:
    """`GB_MCP_<NOM>_<CLE>` : la variable d'environnement du tour qui porte ce secret."""
    return f"GB_MCP_{nom.upper().replace('-', '_')}_{cle}"


def apercu(e: Entree) -> str:
    """Ce qui s'exécutera ou sera appelé, en entier et sans ambiguïté (INV-CONN-2)."""
    base = shlex.join([e.commande, *e.arguments]) if e.transport == "stdio" else e.url
    return base + (f"\n{langues.t('serveur.connecteurs.apercu_variables')} {', '.join(e.secrets)}" if e.secrets else "")


def _texte(v, maxi: int, nettoyer: bool = True) -> str:
    """Valeur déclarée : imprimable, bornée, sans forme qu'un assistant remplacerait par une variable ou un fichier."""
    if v is None:
        return ""
    if not isinstance(v, str) or len(v) > maxi or not v.isprintable() or any(r in v for r in REFERENCES):
        raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
    return v.strip() if nettoyer else v


def valider(corps: dict) -> Entree:
    """Entrée contrôlée depuis un corps de requête ou une section du fichier ; lève `Invalide`.

    Aucun message d'erreur ne cite une valeur reçue (INV-CONN-2).
    """
    nom = corps.get("nom")
    if not isinstance(nom, str) or not NOM.fullmatch(nom):
        raise Invalide(langues.t("serveur.connecteurs.nom_registre_invalide"))
    transport = corps.get("transport")
    if transport not in TRANSPORTS:
        raise Invalide(langues.t("serveur.connecteurs.transport_invalide"))
    secrets = corps.get("secrets") or []
    if not isinstance(secrets, list) or len(secrets) > (10 if transport == "stdio" else 1) \
            or not all(isinstance(c, str) and CLE.fullmatch(c) and not RESERVEES.match(c) for c in secrets) \
            or len(set(secrets)) != len(secrets):
        raise Invalide(langues.t("serveur.connecteurs.secrets_invalides"))
    e = Entree(nom, transport, secrets=list(secrets))
    if transport == "stdio":
        e.commande = _texte(corps.get("commande"), 500)
        args = corps.get("arguments") or []
        if not isinstance(args, list) or len(args) > 50:
            raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
        e.arguments = [_texte(a, 1000, nettoyer=False) for a in args]
        if not e.commande or e.commande.startswith("-"):
            raise Invalide(langues.t("serveur.connecteurs.commande_invalide"))
    else:
        e.url = _texte(corps.get("url"), 2000)
        try:
            u = urlsplit(e.url)
            ok = u.scheme in ("http", "https") and bool(u.hostname) and not (u.username or u.password)
            ok = ok and (u.scheme == "https" or u.hostname in BOUCLE or not e.secrets)  # un secret ne circule pas en clair
        except ValueError:
            ok = False
        if not ok or any(c.isspace() for c in e.url):
            raise Invalide(langues.t("serveur.connecteurs.url_invalide"))
    return e


def _chemin(donnees) -> Path:
    return Path(donnees) / "etat" / FICHIER


def lire(donnees, strict: bool = False) -> list[Entree]:
    """Entrées du registre. À la lecture, un fichier ou une section illisible est ignoré ; `strict`
    (avant d'écrire) le refuse, pour ne jamais écraser ce que la personne a écrit à la main."""
    fichier = _chemin(donnees)
    if not fichier.is_file():
        return []
    try:
        sections = tomllib.loads(fichier.read_text(encoding="utf-8")).get("connecteur", [])
    except (OSError, ValueError):  # TOMLDecodeError et UnicodeDecodeError sont des ValueError
        sections = None
    if not isinstance(sections, list):
        JOURNAL.warning("registre des connecteurs illisible : %s", fichier.name)
        if strict:
            raise Invalide(langues.t("serveur.connecteurs.registre_illisible"))
        return []
    entrees = []
    for s in sections:
        try:
            entrees.append(valider(s))
        except (Invalide, AttributeError):
            JOURNAL.warning("entrée du registre des connecteurs ignorée")
            if strict:
                raise Invalide(langues.t("serveur.connecteurs.registre_illisible")) from None
    return list({e.nom: e for e in entrees}.values())


def _chaine(v: str) -> str:
    return json.dumps(v, ensure_ascii=False)  # échappements JSON = chaîne de base TOML ; pas de \u : une paire de substitution (emoji) n'est pas du TOML


def _ecrire(donnees, entrees: list[Entree]) -> None:
    lignes = ["# Connecteurs déclarés dans GoldenBrain. Noms de variables seulement : les valeurs sont au coffre.\n"]
    for e in entrees:
        lignes += ["\n[[connecteur]]\n", f"nom = {_chaine(e.nom)}\n", f"transport = {_chaine(e.transport)}\n"]
        if e.transport == "stdio":
            lignes += [f"commande = {_chaine(e.commande)}\n",
                       f"arguments = [{', '.join(_chaine(a) for a in e.arguments)}]\n"]
        else:
            lignes.append(f"url = {_chaine(e.url)}\n")
        lignes.append(f"secrets = [{', '.join(_chaine(c) for c in e.secrets)}]\n")
    fichier = _chemin(donnees)
    fichier.parent.mkdir(parents=True, exist_ok=True)
    tmp = fichier.with_name(fichier.name + ".tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # adresses et commandes : lisibles du seul utilisateur
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("".join(lignes))
    os.replace(tmp, fichier)


def fichier_secret(donnees, nom: str, cle: str) -> Path:
    """Chemin du secret au coffre ; `nom` et `cle` sont déjà des identifiants contrôlés."""
    if not NOM.fullmatch(nom) or not CLE.fullmatch(cle):
        raise Invalide(langues.t("serveur.connecteurs.secrets_invalides"))
    return Path(donnees) / "etat" / DOSSIER_SECRETS / f"{nom}.{cle}"


def valeur_secret(donnees, nom: str, cle: str) -> str:
    """La valeur : réservée au lancement d'un tour (INV-CONN-2)."""
    return coffre.lire("", fichier_secret(donnees, nom, cle))[0]


def etat_secret(donnees, nom: str, cle: str) -> dict:
    """Ce que l'API peut dire d'un secret : présent ou non, et d'où il vient."""
    _, source = coffre.lire("", fichier_secret(donnees, nom, cle))
    return {"cle": cle, "secret_present": bool(source), "source": "coffre" if source else "absent"}


def secrets_presents(donnees, e: Entree) -> bool:
    return all(etat_secret(donnees, e.nom, c)["secret_present"] for c in e.secrets)


def enregistrer(donnees, e: Entree, valeurs: dict[str, str], creation: bool) -> None:
    """Crée (`creation`) ou remplace l'entrée. `valeurs` : secrets saisis, un vide laisse l'existant ;
    ceux que l'entrée ne déclare plus sont effacés du coffre."""
    if not isinstance(valeurs, dict) or any(  # un jeton d'une ligne : ni saut de ligne ni caractère de contrôle
            not isinstance(v, str) or len(v) > 8192 or not v.strip().isprintable() for v in valeurs.values()):
        raise Invalide(langues.t("serveur.connecteurs.secrets_invalides"))
    with VERROU:
        entrees = lire(donnees, strict=True)
        ancien = next((x for x in entrees if x.nom == e.nom), None)
        if creation and ancien:
            raise Invalide(langues.t("serveur.connecteurs.nom_pris"))
        if not creation and not ancien:
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        pris = {variable(x.nom, c) for x in entrees if x.nom != e.nom for c in x.secrets}
        if any(variable(e.nom, c) in pris for c in e.secrets):  # `a-b`+`C_D` et `a`+`B_C_D` : même variable, un secret pour deux
            raise Invalide(langues.t("serveur.connecteurs.variable_prise"))
        if creation:  # un secret resté au coffre d'un connecteur disparu n'est pas celui du nouveau
            for reste in (Path(donnees) / "etat" / DOSSIER_SECRETS).glob(f"{e.nom}.*"):  # NOM et CLE sans point : préfixe sans ambiguïté
                reste.unlink(missing_ok=True)
        _ecrire(donnees, [x for x in entrees if x.nom != e.nom] + [e])
        for cle in e.secrets:
            if v := valeurs.get(cle, "").strip():  # l'espace collé avec un jeton n'en fait pas partie
                coffre.proteger(v, fichier_secret(donnees, e.nom, cle))
        for cle in (ancien.secrets if ancien else []):
            if cle not in e.secrets:
                coffre.proteger("", fichier_secret(donnees, e.nom, cle))


def retirer(donnees, nom: str) -> bool:
    """Retire l'entrée et ses secrets ; faux si elle n'existait pas."""
    with VERROU:
        entrees = lire(donnees, strict=True)
        e = next((x for x in entrees if x.nom == nom), None)
        if e is None:
            return False
        _ecrire(donnees, [x for x in entrees if x.nom != nom])
        for cle in e.secrets:
            coffre.proteger("", fichier_secret(donnees, nom, cle))
    return True
