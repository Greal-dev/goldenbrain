"""Registre des connecteurs déclarés dans GoldenBrain, et leurs secrets au coffre.

Rôle : lire et écrire `<donnees>/etat/connecteurs.toml` (nom, transport, commande et arguments ou
adresse, NOMS des variables secrètes) ; ranger chaque valeur secrète par `coffre.proteger` sous
`<donnees>/etat/connecteurs-secrets/<nom>.<cle>` ; dire si elle est présente, jamais ce qu'elle vaut.
Frontières : aucune traduction vers un assistant (`connecteurs_traduction.py`) ; aucune route
(`api_connecteurs.py`) ; une valeur de secret ne sort que par `valeur_secret`, appelée au lancement
d'un tour, et n'est ni journalisée, ni mise dans un message d'erreur.
Ordre d'une écriture (INV-CONN-2, tout ou rien) : 1. reprise d'une écriture interrompue ; 2. valeurs saisies
mises en attente sous `<nom>.<CLE>.<jeton>.neuf` (rien de visible, le registre est inchangé) ; 3. UN SEUL
remplacement du registre, qui porte le jeton de l'écriture (`# écriture <jeton>`) : c'est le point de
validation ; 4. reprise : les valeurs en attente du jeton courant prennent leur nom définitif, tout le
reste (attentes d'un autre jeton, fichiers `.tmp`, secrets d'une variable ou d'un connecteur retiré) est
purgé. Un arrêt avant 3 laisse l'ancien état ; après 3, la reprise (au geste suivant ou au démarrage)
achève le nouveau, et tant qu'elle n'a pas eu lieu `etat_secret` dit « absent » : aucun jeton ne sert à une
destination que la personne n'a pas confirmée.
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
from dataclasses import dataclass, field, replace
from pathlib import Path
from secrets import token_hex
from urllib.parse import urlsplit

from . import coffre, langues
from . import connecteurs_classement as classement
from .vault import Invalide, NonTrouve

JOURNAL = logging.getLogger(__name__)
VERROU = threading.Lock()  # lecture-modification-écriture du registre : un seul geste à la fois
FICHIER = "connecteurs.toml"
DOSSIER_SECRETS = "connecteurs-secrets"
ATTENTE = ".neuf"  # `<nom>.<CLE>.<jeton>.neuf` : valeur saisie, pas encore validée par le registre
JETON = re.compile(r"^# écriture ([0-9a-f]{16})$", re.M)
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
    surcharges: dict[str, str] = field(default_factory=dict)  # classement posé par la personne : outil -> lecture|ecriture
    vus: list[str] = field(default_factory=list)  # noms d'outils de la dernière sonde (noms seuls, jamais de description)


def variable(nom: str, cle: str) -> str:
    """`GB_MCP_<NOM>_<CLE>` : la variable d'environnement du tour qui porte ce secret."""
    return f"GB_MCP_{nom.upper().replace('-', '_')}_{cle}"


def cible(e: Entree) -> tuple:
    """Là où un jeton ira : le même jeton ne vaut que pour la même cible (INV-CONN-2)."""
    return (e.transport, e.commande, tuple(e.arguments), e.url)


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


def _vus(v) -> list[str]:
    """Noms d'outils mémorisés par la dernière sonde : seuls des noms bien formés, bornés, sans doublon."""
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > 200 or not all(isinstance(n, str) and classement.NOM_OUTIL.fullmatch(n) for n in v) \
            or len(set(v)) != len(v):
        raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
    return list(v)


def _surcharges(v) -> dict[str, str]:
    """Classement posé par la personne, relu du registre : un nom mal formé ou une classe inconnue refuse la section."""
    if v is None:
        return {}
    if not isinstance(v, list) or len(v) > 200:
        raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
    sortie: dict[str, str] = {}
    for x in v:
        if not isinstance(x, dict) or set(x) != {"nom", "classe"} or not isinstance(x["nom"], str) \
                or not classement.NOM_OUTIL.fullmatch(x["nom"]) or x["classe"] not in classement.CLASSES \
                or x["nom"] in sortie:
            raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
        sortie[x["nom"]] = x["classe"]
    return sortie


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
    e.surcharges = _surcharges(corps.get("outils"))
    e.vus = _vus(corps.get("vus"))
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


def _rendu(entrees: list[Entree], jeton: str) -> str:
    lignes = ["# Connecteurs déclarés dans GoldenBrain. Noms de variables seulement : les valeurs sont au coffre.\n",
              f"# écriture {jeton}\n"]
    for e in entrees:
        lignes += ["\n[[connecteur]]\n", f"nom = {_chaine(e.nom)}\n", f"transport = {_chaine(e.transport)}\n"]
        if e.transport == "stdio":
            lignes += [f"commande = {_chaine(e.commande)}\n",
                       f"arguments = [{', '.join(_chaine(a) for a in e.arguments)}]\n"]
        else:
            lignes.append(f"url = {_chaine(e.url)}\n")
        lignes.append(f"secrets = [{', '.join(_chaine(c) for c in e.secrets)}]\n")
        if e.vus:
            lignes.append("vus = [" + ", ".join(_chaine(n) for n in e.vus) + "]\n")
        if e.surcharges:
            lignes.append("outils = [" + ", ".join(f"{{nom = {_chaine(n)}, classe = {_chaine(c)}}}"
                                                   for n, c in sorted(e.surcharges.items())) + "]\n")
    return "".join(lignes)


def _poser(donnees, texte: str) -> None:
    """Le remplacement atomique du registre : le point de validation d'une écriture, durable (fsync)."""
    fichier = _chemin(donnees)
    fichier.parent.mkdir(parents=True, exist_ok=True)
    tmp = fichier.with_name(fichier.name + ".tmp")
    tmp.unlink(missing_ok=True)
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # adresses et commandes : lisibles du seul utilisateur
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, fichier)
        coffre.fsync_dossier(fichier.parent)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _jeton(donnees) -> str:
    """Jeton de la dernière écriture du registre ; vide si le fichier manque ou n'en porte pas."""
    try:
        trouve = JETON.search(_chemin(donnees).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    return trouve.group(1) if trouve else ""


def _dossier_secrets(donnees) -> Path:
    return Path(donnees) / "etat" / DOSSIER_SECRETS


def dossier_prive(donnees) -> bool:
    """Le dossier des secrets en 0700 (INV-CONN-2) ; vrai si des droits trop larges ont été corrigés."""
    return coffre.dossier_prive(_dossier_secrets(donnees))


def _attente(donnees, nom: str, cle: str, jeton: str) -> Path:
    return _dossier_secrets(donnees) / f"{nom}.{cle}.{jeton}{ATTENTE}"


def reprise(donnees) -> None:
    """Achève ou défait une écriture interrompue ; idempotente, sans effet si le registre est illisible.

    Une valeur en attente du jeton courant prend son nom définitif si le registre déclare sa variable ;
    tout autre fichier du coffre des connecteurs (attente d'un autre jeton, `.tmp`, secret d'une
    variable ou d'un connecteur que le registre ne déclare plus) est supprimé. Lève `OSError` si un
    fichier n'a pu être traité (les autres le sont) ; le registre est la seule source de vérité.
    """
    dossier = _dossier_secrets(donnees)
    if not dossier.is_dir():
        return
    try:
        declares = {(e.nom, c) for e in lire(donnees, strict=True) for c in e.secrets}
    except Invalide:
        return  # registre écrit à la main et illisible : on ne purge rien dont on ne sait pas la raison
    jeton, inacheve, change = _jeton(donnees), False, False
    for f in sorted(dossier.iterdir()):
        try:
            if f.name.endswith(".tmp"):
                change = True
                f.unlink(missing_ok=True)
            elif f.name.endswith(ATTENTE):
                nom, cle, jeune = (f.name[:-len(ATTENTE)].split(".") + ["", "", ""])[:3]
                change = True
                if jeton and jeune == jeton and (nom, cle) in declares:
                    os.replace(f, fichier_secret(donnees, nom, cle))
                else:
                    f.unlink(missing_ok=True)
            else:
                nom, _, cle = f.name.partition(".")
                if NOM.fullmatch(nom) and CLE.fullmatch(cle) and (nom, cle) not in declares:
                    change = True
                    f.unlink(missing_ok=True)
        except (OSError, Invalide):
            JOURNAL.warning("reprise du coffre des connecteurs inachevée")
            inacheve = True
    if change:
        coffre.fsync_dossier(dossier)  # les renommages et suppressions sont durables avant de répondre
    if inacheve:
        raise OSError("reprise du coffre des connecteurs inachevée")


def fichier_secret(donnees, nom: str, cle: str) -> Path:
    """Chemin du secret au coffre ; `nom` et `cle` sont déjà des identifiants contrôlés."""
    if not NOM.fullmatch(nom) or not CLE.fullmatch(cle):
        raise Invalide(langues.t("serveur.connecteurs.secrets_invalides"))
    return _dossier_secrets(donnees) / f"{nom}.{cle}"


def valeur_secret(donnees, nom: str, cle: str) -> str:
    """La valeur : réservée au lancement d'un tour (INV-CONN-2)."""
    return coffre.lire("", fichier_secret(donnees, nom, cle))[0]


def instantane(donnees, nom: str) -> tuple[Entree, dict[str, str]] | None:
    """L'entrée et les valeurs de ses secrets, lues d'un seul geste sous le verrou (INV-CONN-3).

    Un lancement qui vérifie la cible puis lit les secrets ne doit pas voir une écriture entre les deux :
    la commande exécutée et les valeurs fournies viennent de la même version du registre. Rend
    `{variable: valeur}` pour l'environnement (le nom simple et `GB_MCP_…`) ; `None` si l'entrée manque.
    """
    with VERROU:
        e = next((x for x in lire(donnees) if x.nom == nom), None)
        if e is None:
            return None
        env: dict[str, str] = {}
        for cle in e.secrets:
            if etat_secret(donnees, e.nom, cle)["secret_present"]:  # une valeur en attente de validation ne sert pas
                env[cle] = env[variable(e.nom, cle)] = valeur_secret(donnees, e.nom, cle)
        return e, env


def _en_attente(donnees, nom: str) -> bool:
    """Une écriture validée au registre n'est pas achevée : le coffre de `nom` ne vaut pas encore."""
    jeton = _jeton(donnees)
    dossier = _dossier_secrets(donnees)
    return bool(jeton) and dossier.is_dir() and any(dossier.glob(f"{nom}.*.{jeton}{ATTENTE}"))


def etat_secret(donnees, nom: str, cle: str) -> dict:
    """Ce que l'API peut dire d'un secret : présent ou non, et d'où il vient."""
    _, source = coffre.lire("", fichier_secret(donnees, nom, cle))
    source = "" if source and _en_attente(donnees, nom) else source  # jamais un jeton d'avant sur une cible d'après
    return {"cle": cle, "secret_present": bool(source), "source": "coffre" if source else "absent"}


def secrets_presents(donnees, e: Entree) -> bool:
    return all(etat_secret(donnees, e.nom, c)["secret_present"] for c in e.secrets)


def enregistrer(donnees, e: Entree, valeurs: dict[str, str], creation: bool) -> None:
    """Crée (`creation`) ou remplace l'entrée, registre et coffre ensemble (voir l'en-tête : tout ou rien).

    `valeurs` : secrets saisis. Une valeur vide garde celle du coffre, SEULEMENT si la cible (programme,
    arguments, adresse, transport) est celle déjà enregistrée : sinon chaque secret déclaré doit être
    ressaisi, un jeton ne changeant pas de destination sans la personne. Les variables que l'entrée ne
    déclare plus sont effacées du coffre.
    """
    if not isinstance(valeurs, dict) or any(  # un jeton d'une ligne : ni saut de ligne ni caractère de contrôle
            not isinstance(v, str) or len(v) > 8192 or not v.strip().isprintable() for v in valeurs.values()):
        raise Invalide(langues.t("serveur.connecteurs.secrets_invalides"))
    with VERROU:
        dossier_prive(donnees)
        reprise(donnees)
        entrees = lire(donnees, strict=True)
        ancien = next((x for x in entrees if x.nom == e.nom), None)
        if creation and ancien:
            raise Invalide(langues.t("serveur.connecteurs.nom_pris"))
        if not creation and not ancien:
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        if ancien:  # le classement pose à l'écran survit à une modification de la déclaration
            e = replace(e, surcharges=dict(ancien.surcharges), vus=list(ancien.vus))
        pris = {variable(x.nom, c) for x in entrees if x.nom != e.nom for c in x.secrets}
        if any(variable(e.nom, c) in pris for c in e.secrets):  # `a-b`+`C_D` et `a`+`B_C_D` : même variable, un secret pour deux
            raise Invalide(langues.t("serveur.connecteurs.variable_prise"))
        saisis = {c: v for c in e.secrets if (v := valeurs.get(c, "").strip())}  # l'espace collé avec un jeton n'en fait pas partie
        if ancien and cible(ancien) != cible(e) and len(saisis) < len(e.secrets):
            raise Invalide(langues.t("serveur.connecteurs.jeton_a_ressaisir"))
        jeton = token_hex(8)
        attentes = [_attente(donnees, e.nom, c, jeton) for c in saisis]
        try:
            for fichier, valeur in zip(attentes, saisis.values()):
                coffre.proteger(valeur, fichier)
            _poser(donnees, _rendu([x for x in entrees if x.nom != e.nom] + [e], jeton))  # point de validation
        except BaseException:  # avant la validation : l'ancien état, sans rien laisser ; après un remplacement
            if _jeton(donnees) != jeton:  # déjà fait (exception tardive) : le registre a validé, la reprise tranche
                for fichier in attentes:
                    fichier.unlink(missing_ok=True)
                    fichier.with_name(fichier.name + ".tmp").unlink(missing_ok=True)
            raise
        try:
            reprise(donnees)
        except OSError:  # une seconde passe : un blocage passager (verrou d'antivirus, par exemple)
            reprise(donnees)


def retirer(donnees, nom: str) -> bool:
    """Retire l'entrée puis ses secrets ; faux si elle n'existait pas. Un secret resté faute d'avoir pu
    être effacé n'est lu par personne (le registre ne le déclare plus) et la reprise l'efface."""
    with VERROU:
        reprise(donnees)
        entrees = lire(donnees, strict=True)
        if not any(x.nom == nom for x in entrees):
            return False
        _poser(donnees, _rendu([x for x in entrees if x.nom != nom], token_hex(8)))
        try:
            reprise(donnees)
        except OSError:
            JOURNAL.warning("secrets d'un connecteur retiré : effacement repris au prochain geste")
    return True


def classer(donnees, nom: str, outil: str, classe: str) -> Entree:
    """Pose le classement d'un outil d'un connecteur, seule action de la personne sur ce réglage (INV-CONN-3).

    Le jeton et les secrets ne bougent pas : seule la section change, en une écriture validée (tout ou rien).
    Lève `Invalide` pour un nom d'outil ou une classe mal formés, `NonTrouve` pour un connecteur absent.
    """
    if not classement.NOM_OUTIL.fullmatch(outil) or classe not in classement.CLASSES:
        raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
    with VERROU:
        reprise(donnees)
        entrees = lire(donnees, strict=True)
        ancien = next((x for x in entrees if x.nom == nom), None)
        if ancien is None:
            raise NonTrouve(langues.t("serveur.connecteurs.inconnu"))
        if len(ancien.surcharges) >= 200 and outil not in ancien.surcharges:
            raise Invalide(langues.t("serveur.connecteurs.valeur_invalide"))
        nouveau = replace(ancien, surcharges={**ancien.surcharges, outil: classe})
        _poser(donnees, _rendu([x for x in entrees if x.nom != nom] + [nouveau], token_hex(8)))
    return nouveau


def memoriser_vus(donnees, nom: str, noms: list[str]) -> None:
    """Mémorise les noms d'outils que la sonde vient de lire (INV-CONN-3) : ce sont eux que la garde autorise.

    Seuls les noms bien formés entrent (la sonde les a déjà filtrés) ; une entrée absente ne fait rien. Le
    registre n'en est réécrit que si la liste change.
    """
    propres = sorted({n for n in noms if classement.NOM_OUTIL.fullmatch(n)})[:200]
    with VERROU:
        reprise(donnees)
        entrees = lire(donnees, strict=True)
        ancien = next((x for x in entrees if x.nom == nom), None)
        if ancien is None or sorted(ancien.vus) == propres:
            return
        nouveau = replace(ancien, vus=propres)
        _poser(donnees, _rendu([x for x in entrees if x.nom != nom] + [nouveau], token_hex(8)))
