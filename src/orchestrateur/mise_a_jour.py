"""Mise à jour de GoldenBrain depuis la branche de diffusion : contrôle, avance rapide, commande.

Rôle : dire de combien de commits le dépôt local est en retard sur `<distant>/<branche>`, et
l'avancer en avance rapide seulement ; sert la route `/api/mise-a-jour` et `mettre-a-jour.cmd`.
Frontières : `git` par liste d'arguments, jamais de shell ; ni réécriture d'historique, ni `stash`, ni
`push` ; fusion seulement par la voie « à vos risques » (INV-MAJ-6) ; ne touche que les fichiers suivis par
git (donc jamais `config.toml`, `etat/`, `journal/`, `equipe/`, ignorés) ; aucune action hors d'un dépôt git.
Source (INV-MAJ-5) : le dépôt officiel par défaut, quelle que soit l'origine du clone (fork compris).
Canal (INV-MAJ-4) : « stable » suit `[mise_a_jour] branche`, « bêta » suit `beta` ; changer de canal
bascule le checkout d'une branche de diffusion à l'autre, jamais depuis une autre branche.
Invariants portés : INV-MAJ-1 (avance rapide seule, refus clair), INV-MAJ-2 (git sans shell), INV-MAJ-4,
INV-MAJ-5 (source officielle), INV-MAJ-6 (copie modifiée : sauvegarde puis fusion, abandon sur conflit),
INV-MAJ-7 (copie qui suit un autre dépôt : dite, avec le remède `distant = "origin"`).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import dataclasses
import subprocess
import sys
import urllib.error
import urllib.request

from . import langues
from .config import RACINE_DEPOT, ConfigMiseAJour
from .vault import ErreurOrch

DELAI_GIT_S = 60
FICHIER_RETOUR = ".maj_retour"  # racine du dépôt (non suivi) : version à rétablir si le serveur relancé ne démarre pas (lancer.sh)
EMPREINTE = re.compile(r"[0-9a-f]{7,40}")
SUR = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*")
CANAUX = ("stable", "beta")
BRANCHE_BETA = "beta"  # branche du dépôt public qui reçoit les versions en essai (INV-MAJ-4)
DISTANT_OFFICIEL = "goldenbrain"  # INV-MAJ-5 : nom réservé de `[mise_a_jour] distant` = le dépôt officiel
DEPOT_OFFICIEL = "https://github.com/Greal-dev/goldenbrain.git"
SANS_IDENTITE = ("-c", "user.name=GoldenBrain", "-c", "user.email=goldenbrain@example.org")


class Refus(ErreurOrch):
    """Mise à jour refusée pour une raison que l'utilisateur peut lever (409 dans l'API)."""
    code = 409


class BrancheAbsente(Refus):
    """La branche du canal choisi n'existe pas sur le dépôt distant (ex. bêta pas encore ouverte)."""


def _git(depot, *args: str, delai: float = DELAI_GIT_S) -> str:
    # INV-MAJ-2 : liste d'arguments, jamais de shell ; pas d'invite d'identifiants qui bloquerait.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    try:
        r = subprocess.run(["git", "-C", str(depot), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=delai, env=env)
    except FileNotFoundError as e:
        raise ErreurOrch(langues.t("serveur.mise_a_jour.git_introuvable")) from e
    except subprocess.TimeoutExpired as e:
        raise ErreurOrch(langues.t("serveur.mise_a_jour.git_muet", delai=int(delai),
                                       commande=" ".join(args[:2]))) from e
    if r.returncode:
        raise ErreurOrch((r.stderr or r.stdout).strip() or langues.t("serveur.mise_a_jour.git_echec", commande=args[0]))
    return r.stdout.rstrip()  # pas de strip() gauche : « git status --porcelain » commence par une espace


def _noms_sains(c: ConfigMiseAJour) -> None:
    # Un nom qui commencerait par « - » passerait pour une option de git.
    for n in (c.branche, c.distant):
        if not SUR.fullmatch(n or ""):
            raise ErreurOrch(langues.t("serveur.mise_a_jour.nom_invalide", nom=repr(n)))


def suivie(c: ConfigMiseAJour, canal: str) -> tuple[ConfigMiseAJour, tuple[str, ...]]:
    """INV-MAJ-4 : configuration du canal choisi, et les branches de diffusion entre lesquelles on bascule."""
    if canal not in CANAUX:
        raise ErreurOrch(langues.t("serveur.mise_a_jour.canal_inconnu", canal=repr(canal), canaux=", ".join(CANAUX)))
    effective = dataclasses.replace(c, branche=BRANCHE_BETA) if canal == "beta" else c
    return effective, (c.branche, BRANCHE_BETA)


def est_depot(depot) -> bool:
    return (depot / ".git").exists()


def _adresse(url: str) -> str:
    # Même dépôt sous ses écritures usuelles : https ou ssh, « .git » ou non, casse indifférente.
    u = url.strip().lower().rstrip("/").removesuffix(".git")
    return re.sub(r"^(?:[a-z+]+://)?(?:[^@/]+@)?", "", u).replace(":", "/", 1)  # « hôte:chemin » de ssh


def source(depot, c: ConfigMiseAJour, creer: bool = True) -> ConfigMiseAJour:
    """INV-MAJ-5 : `distant = "goldenbrain"` désigne le dépôt officiel. Un distant existant qui y pointe déjà
    (`origin` d'une installation d'origine : rien ne change) est repris ; sinon le distant `goldenbrain` est
    ajouté (`creer`). Tout autre nom (un fork choisi par l'utilisateur) est suivi tel quel."""
    if c.distant != DISTANT_OFFICIEL or not est_depot(depot):
        return c
    try:
        lignes = _git(depot, "config", "--get-regexp", r"^remote\..*\.url$").splitlines()
    except ErreurOrch:  # aucun distant
        lignes = []
    distants = {cle[len("remote."):-len(".url")]: url for cle, _, url in (l.partition(" ") for l in lignes)}
    for nom, url in distants.items():
        if _adresse(url) == _adresse(DEPOT_OFFICIEL) and SUR.fullmatch(nom):
            return dataclasses.replace(c, distant=nom)
    if creer and DISTANT_OFFICIEL not in distants:
        _git(depot, "remote", "add", DISTANT_OFFICIEL, DEPOT_OFFICIEL)
    return c


def _autre_depot(depot, c: ConfigMiseAJour, courante: str) -> str:
    """INV-MAJ-7 : nom du distant que suit la branche courante quand ce n'est pas la source de mise à jour
    ni le dépôt officiel (poste de développement : `origin` = dépôt de travail) ; « » sinon."""
    try:
        nom = _git(depot, "config", "--get", f"branch.{courante}.remote")
        url = _git(depot, "config", "--get", f"remote.{nom}.url")
    except ErreurOrch:  # HEAD détaché, ou branche sans suivi
        return ""
    return "" if nom == c.distant or not SUR.fullmatch(nom) or _adresse(url) == _adresse(DEPOT_OFFICIEL) else nom


def etat(depot, c: ConfigMiseAJour, recuperer: bool = True, canaux: tuple[str, ...] = ()) -> dict:
    """Version locale, version distante, retard. `recuperer` : `git fetch` d'abord. `bascule` : le checkout
    est sur l'autre branche de diffusion (`canaux`) — le canal choisi attend d'être rejoint (INV-MAJ-4).
    `modifiee` : commits locaux absents de la source ou fichiers suivis modifiés (INV-MAJ-6)."""
    _noms_sains(c)
    if not est_depot(depot):
        return {"depot": False, "branche": c.branche}
    c = source(depot, c, creer=recuperer)  # sans `fetch`, aucune écriture dans le dépôt (INV-FROID-1)
    ref = f"{c.distant}/{c.branche}"
    if recuperer:
        # Refspec explicite : met à jour `<distant>/<branche>` même sans suivi configuré.
        try:
            _git(depot, "fetch", "--quiet", c.distant, f"+refs/heads/{c.branche}:refs/remotes/{ref}")
        except ErreurOrch:
            # Réseau en panne ou branche absente ? Seule une réponse vide du distant prouve l'absence.
            if not _git(depot, "ls-remote", "--heads", c.distant, c.branche):
                raise BrancheAbsente(langues.t("serveur.mise_a_jour.branche_absente", branche=c.branche)) from None
            raise
    locale = _git(depot, "rev-parse", "--short", "HEAD")
    distante = _git(depot, "rev-parse", "--short", ref)
    retard = int(_git(depot, "rev-list", "--count", f"HEAD..{ref}"))
    avance = int(_git(depot, "rev-list", "--count", f"{ref}..HEAD"))
    courante = _git(depot, "rev-parse", "--abbrev-ref", "HEAD")
    modifies = [l[3:] for l in _git(depot, "status", "--porcelain", "--untracked-files=no").splitlines()]
    bascule = courante != c.branche and courante in canaux
    return {"depot": True, "branche": c.branche, "distant": c.distant, "branche_courante": courante,
            "locale": locale, "distante": distante, "retard": max(retard, 1) if bascule else retard,
            "avance": avance, "modifies": modifies, "bascule": bascule, "modifiee": bool(modifies or avance),
            "autre_depot": _autre_depot(depot, c, courante) if avance else ""}


def _basculer(depot, c: ConfigMiseAJour) -> None:
    """INV-MAJ-4 : rejoint la branche du canal, puis l'avance rapide ; une copie locale divergente est refusée."""
    ref = f"{c.distant}/{c.branche}"
    try:
        _git(depot, "rev-parse", "--verify", "--quiet", f"refs/heads/{c.branche}")
    except ErreurOrch:  # première venue sur ce canal : branche locale neuve qui suit le distant
        _git(depot, "switch", "--quiet", "-c", c.branche, "--track", ref)
        return
    if int(_git(depot, "rev-list", "--count", f"{ref}..refs/heads/{c.branche}")):
        raise Refus(langues.t("serveur.mise_a_jour.locale_divergente", version=c.branche, ref=ref))
    _git(depot, "switch", "--quiet", c.branche)
    _git(depot, "merge", "--ff-only", "--quiet", ref)


def _identite(depot) -> tuple[str, ...]:
    # Un commit sans identité git configurée échouerait ; la signature (gpg) attendrait une saisie.
    try:
        _git(depot, "var", "GIT_COMMITTER_IDENT")
        ident = ()
    except ErreurOrch:
        ident = SANS_IDENTITE
    return (*ident, "-c", "commit.gpgsign=false")


def _fusion_risquee(depot, c: ConfigMiseAJour, e: dict) -> str:
    """INV-MAJ-6 : sauvegarde d'abord (fichiers modifiés enregistrés, puis branche `sauvegarde/avant-maj-<date>`),
    ensuite fusion ; au moindre échec, `merge --abort` et retour à l'état d'avant. Rend le nom de la sauvegarde."""
    ident, date = _identite(depot), dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    sauvegarde, ref = f"sauvegarde/avant-maj-{date}", f"{c.distant}/{c.branche}"
    if e["modifies"]:  # un commit plutôt qu'un `stash` : la pile des stash est partagée et s'écrase par mégarde
        _git(depot, *ident, "commit", "--quiet", "--no-verify", "--all",
             "-m", langues.t("serveur.mise_a_jour.commit_sauvegarde", date=date))
    try:
        _git(depot, "branch", sauvegarde)
        try:
            _git(depot, *ident, "merge", "--no-edit", "--no-verify", "--quiet", ref)
        except ErreurOrch:
            try:
                _git(depot, "rev-parse", "--quiet", "--verify", "MERGE_HEAD")
                _git(depot, "merge", "--abort")
            except ErreurOrch:
                pass  # pas de fusion en cours : rien à défaire
            raise Refus(langues.t("serveur.mise_a_jour.conflit", ref=ref, sauvegarde=sauvegarde)) from None
    except ErreurOrch:
        if e["modifies"]:  # les fichiers redeviennent « modifiés, non enregistrés » ; l'arbre n'est pas touché
            _git(depot, "reset", "--mixed", "--quiet", "HEAD~1")
        raise
    return sauvegarde


def appliquer(depot, c: ConfigMiseAJour, canaux: tuple[str, ...] = (), risque: bool = False) -> dict:
    """INV-MAJ-1 : avance le checkout en avance rapide seulement. Refus (`Refus`) s'il y a des
    modifications locales, une autre branche en cours, ou un historique divergent. INV-MAJ-4 : depuis
    l'autre branche de diffusion (`canaux`), bascule sur celle du canal choisi. INV-MAJ-6 : `risque`
    (geste humain confirmé) fusionne une copie modifiée après sauvegarde, au lieu du refus."""
    c = source(depot, c)
    e = etat(depot, c, canaux=canaux)
    if not e["depot"]:
        raise Refus(langues.t("serveur.mise_a_jour.pas_depot"))
    if risque and e["modifiee"] and e["retard"] and not e["bascule"] and e["branche_courante"] == c.branche:
        sauvegarde = _fusion_risquee(depot, c, e)
        return {**etat(depot, c, recuperer=False), "appliquee": True, "sauvegarde": sauvegarde}
    if e["modifies"]:
        fichiers = ", ".join(e["modifies"][:5]) + (" …" if len(e["modifies"]) > 5 else "")
        raise Refus(langues.t("serveur.mise_a_jour.modifs_locales", fichiers=fichiers))
    if e["bascule"]:
        _basculer(depot, c)
        return {**etat(depot, c, recuperer=False, canaux=canaux), "appliquee": True}
    if e["branche_courante"] != c.branche:
        raise Refus(langues.t("serveur.mise_a_jour.autre_version", courante=e["branche_courante"],
                              attendue=c.branche))
    if e["retard"] and e["avance"]:
        raise Refus(langues.t("serveur.mise_a_jour.diverge", avance=e["avance"], ref=f"{c.distant}/{c.branche}",
                              retard=e["retard"]))
    if not e["retard"]:
        return {**e, "appliquee": False}
    _git(depot, "merge", "--ff-only", "--quiet", f"{c.distant}/{c.branche}")
    return {**etat(depot, c, recuperer=False), "appliquee": True}


def revenir(depot, sha: str) -> None:
    """INV-MAJ-3 : rétablit la version d'avant une mise à jour automatique. Sans risque pour le travail de
    l'utilisateur : la mise à jour automatique n'avance qu'un dépôt sans modification locale suivie
    (jamais la voie « à vos risques », INV-MAJ-6)."""
    if not EMPREINTE.fullmatch(sha or ""):
        raise ErreurOrch(langues.t("serveur.mise_a_jour.version_invalide", sha=repr(sha)))
    _git(depot, "reset", "--hard", "--quiet", sha)


def verifier_import(depot) -> None:
    """INV-MAJ-3 : le code avancé se charge-t-il ? (interpréteur neuf, avant tout redémarrage)."""
    code = "import sys; sys.path.insert(0, sys.argv[1]); import orchestrateur.api"
    try:
        r = subprocess.run([sys.executable, "-c", code, str(depot / "src")], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=DELAI_GIT_S, cwd=str(depot))
    except subprocess.TimeoutExpired as e:
        raise ErreurOrch(langues.t("serveur.mise_a_jour.chargement_infini")) from e
    if r.returncode:
        raise ErreurOrch((r.stderr.strip().splitlines() or [langues.t("serveur.mise_a_jour.chargement_echec")])[-1])


def redemarrer_serveur(port: int) -> str:
    """Demande le redémarrage du serveur local ; rend une phrase pour l'utilisateur."""
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/redemarrer", data=b'{"par": "mise_a_jour"}', method="POST",
                                 headers={"X-Orchestrateur": "1", "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10).close()
    except urllib.error.HTTPError as e:
        if e.code in (409, 429):  # 429 : serveur lancé depuis moins de 60 s (INV-VERSION-2)
            try:
                motif = json.loads(e.read())["detail"]
            except (ValueError, KeyError):
                motif = "un tour tourne"
            return f"Serveur non redémarré ({motif}) : utilisez « Redémarrer » dans l'interface après."
        return f"Serveur non redémarré (HTTP {e.code}) : relancez lancer.cmd."
    except (urllib.error.URLError, OSError):
        return "Le serveur ne tourne pas : lancez lancer.cmd pour utiliser la nouvelle version."
    return "Serveur redémarré : rechargez la page."


def main() -> int:
    from .config import charger
    from .maj_auto import canal_enregistre
    try:
        config = charger()
        c, port = config.mise_a_jour, config.port
        c, canaux = suivie(c, canal_enregistre(config.donnees / "etat" / "maj_auto.json"))
    except (FileNotFoundError, KeyError):  # pas encore de config.toml : réglages par défaut
        (c, canaux), port = suivie(ConfigMiseAJour(), "stable"), 8300
    try:
        r = appliquer(RACINE_DEPOT, c, canaux)
    except Refus as e:
        print(f"Mise à jour refusée : {e}")
        return 1
    except ErreurOrch as e:
        print(f"Mise à jour impossible : {e}")
        return 2
    if not r["appliquee"]:
        print(f"Déjà à jour ({r['locale']}).")
        return 0
    print(f"Mis à jour : {r['locale']} ({r['distant']}/{c.branche}).")
    print(redemarrer_serveur(port))
    return 0


if __name__ == "__main__":
    sys.exit(main())
