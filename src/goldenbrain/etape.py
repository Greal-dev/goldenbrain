"""Enregistrement d'étape : retrouver l'arbre de travail et la branche d'un tour interrompu.

Rôle : à l'arrêt d'un tour de développement, repérer (journal de la tâche, puis git en lecture seule)
l'arbre de travail et la branche sur lesquels l'agent travaillait, les noter dans la ligne « Situation » de la fiche, et les
rappeler à l'agent dans le message de reprise ; porter la consigne « commit d'étape » de tout tour
de développement.
Frontières : git en lecture seule (`worktree list`, `status`, `log`) ; aucun harnais lancé ; la seule
écriture vault est la ligne « Situation » de la fiche ; sans dépôt déclaré, rien n'est noté.
Invariants portés : INV-REPRISE-2.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import logging
import os.path
import re
import shlex
import subprocess
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from . import depot, fiches, langues, sessions

log = logging.getLogger(__name__)
FENETRE_S = 6 * 3600  # sans heure de départ : un arbre touché dans les six dernières heures
MARQUE = "[étape]"  # préfixe de la ligne que GoldenBrain pose dans « Situation » (remplacée à chaque arrêt)
# INV-REPRISE-2 : seuls ces gestes désignent un arbre ; lire celui d'une autre tâche ne le rend pas sien
OUTILS_ECRIVANT = ("write", "edit", "patch", "replace")
CLES_CHEMIN = ("file_path", "notebook_path", "filePath", "path", "TargetFile")
GIT_ECRIVANT = {"add", "commit", "merge", "rebase", "cherry-pick", "apply", "am", "reset", "stash",
                "checkout", "switch", "restore", "revert", "pull", "mv", "rm"}


def _git(dossier: str, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", dossier, *args], capture_output=True, text=True,
                           encoding="utf-8", timeout=15)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def arbres(dossier: str) -> list[dict]:
    """Arbres de travail secondaires du dépôt (le premier, principal, est écarté)."""
    blocs = [b for b in _git(dossier, "worktree", "list", "--porcelain").split("\n\n") if b.strip()]
    out = []
    for b in blocs[1:]:
        champs = dict(ligne.partition(" ")[::2] for ligne in b.splitlines())
        if champs.get("worktree") and champs.get("branch"):
            out.append({"arbre": champs["worktree"], "branche": champs["branch"].removeprefix("refs/heads/")})
    return out


def _chemin(texte: str, depart: Path, variables: dict[str, str]) -> Path:
    texte = re.sub(r"\$\{?(\w+)\}?", lambda m: variables.get(m[1], m[0]), texte)
    return depart / os.path.expanduser(texte)  # n'échoue pas sur « ~inconnu »


class _Flux(io.StringIO):
    """`shlex` avale un commentaire par `readline` : la fin de ligne doit rester un séparateur."""

    def readline(self, *args) -> str:
        ligne = super().readline(*args)
        if ligne.endswith("\n"):
            self.seek(self.tell() - 1)
        return ligne


def _segments(commande: str) -> Iterator[list[str]]:
    """Commandes simples d'une ligne de shell ; le corps d'un « heredoc » n'en est pas une."""
    commande = re.sub(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$", r"\3", commande,
                      flags=re.S | re.M)
    commande = commande.replace("\\\n", " ")  # ligne continuée
    lex = shlex.shlex(_Flux(commande), posix=True, punctuation_chars=";&|\n")
    lex.whitespace, lex.whitespace_split = " \t\r", True
    mots: list[str] = []
    try:
        for mot in lex:
            if mot and not mot.strip(";&|\n"):
                yield mots
                mots = []
            else:
                mots.append(mot)
    except ValueError:  # guillemet non refermé : ce qui précède reste lisible
        pass
    yield mots


def _cibles_git(mots: list[str], ici: Path, variables: dict[str, str]) -> list[Path]:
    """Dossiers qu'un appel `git` modifie : `-C` ou dossier courant, ou l'arbre créé par `worktree add`."""
    i = 0
    while i < len(mots) and mots[i].startswith("-"):
        if mots[i] == "-C" and i + 1 < len(mots):
            ici = _chemin(mots[i + 1], ici, variables)
        i += 2 if mots[i] in ("-C", "-c") else 1
    verbe, suite = (mots[i], mots[i + 1:]) if i < len(mots) else ("", [])
    if verbe == "worktree" and suite[:1] == ["add"]:
        args = iter(suite[1:])
        for a in args:
            if a in ("-b", "-B"):
                next(args, None)
            elif not a.startswith("-"):
                return [_chemin(a, ici, variables)]
        return []
    if verbe == "stash" and suite[:1] in (["list"], ["show"]):
        return []
    return [ici] if verbe in GIT_ECRIVANT else []


def _cibles_shell(commande: str, depart: Path) -> list[Path]:
    """Ce qu'une commande écrit par git, en suivant ses `cd` et ses variables (d'elle seule)."""
    cibles, ici, variables = [], depart, {"HOME": str(Path.home())}
    for mots in _segments(commande):
        while mots and (m := re.fullmatch(r"(\w+)=(.*)", mots[0], re.S)) or mots[:1] == ["export"]:
            if mots[0] != "export":
                variables[m[1]] = str(_chemin(m[2], Path(), variables))
            mots = mots[1:]
        if not mots:
            continue
        nom = Path(mots[0]).name
        if nom == "cd" and len(mots) > 1:
            ici = _chemin(mots[1], ici, variables)
        elif nom in ("bash", "sh", "zsh"):
            for i, a in enumerate(mots[1:-1], 1):
                if a.startswith("-") and a.endswith("c"):
                    cibles += _cibles_shell(mots[i + 1], ici)
                    break
        elif nom == "git":
            cibles += _cibles_git(mots[1:], ici, variables)
    return cibles


def _cibles(noeud: object, depart: Path) -> Iterator[Path]:
    """Dossiers et fichiers écrits d'après un événement de journal, quel que soit le harnais."""
    if isinstance(noeud, list):
        for n in noeud:
            yield from _cibles(n, depart)
    if not isinstance(noeud, dict):
        return
    nom = str(noeud.get("name") or noeud.get("toolName") or noeud.get("tool") or "").lower()
    etat = noeud.get("state") if isinstance(noeud.get("state"), dict) else {}
    entree = noeud.get("input") or noeud.get("arguments") or etat.get("input") or noeud.get("parameters")
    if isinstance(entree, dict) and any(o in nom for o in OUTILS_ECRIVANT):
        yield from (depart / entree[c] for c in CLES_CHEMIN if isinstance(entree.get(c), str))
    if noeud.get("type") == "file_change":
        yield from (depart / c["path"] for c in noeud.get("changes") or []
                    if isinstance(c, dict) and isinstance(c.get("path"), str))
    for cle in ("command", "CommandLine"):  # CommandLine : Antigravity
        if isinstance(noeud.get(cle), str):
            yield from _cibles_shell(noeud[cle], depart)
    for v in noeud.values():
        yield from _cibles(v, depart)


def _tours_recents(donnees: Path, ident: str) -> Iterator[list[dict]]:
    """Événements de la tâche, tour par tour, du plus récent au plus ancien."""
    for fichier in reversed(sessions._journaux(donnees, ident)):
        tours: list[list[dict]] = [[]]
        for ligne in fichier.read_text("utf-8", errors="replace").splitlines():
            try:
                e = json.loads(ligne)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            if e.get("type") == "orch_message":
                tours.append([])
            elif not str(e.get("type")).startswith(("orch_", "result", "system", "user")):
                tours[-1].append(e)
        yield from reversed(tours)


def _gestes(donnees: Path, ident: str, depot_principal: Path, chemins: list[str]) -> Counter:
    """Gestes d'écriture par arbre, dans le dernier tour de la tâche qui en porte."""
    racines = sorted(((Path(c).resolve(), c) for c in chemins), key=lambda r: -len(r[0].parts))
    for tour in _tours_recents(donnees, ident):
        compte: Counter = Counter()
        for cible in _cibles(tour, depot_principal):
            cible = cible.resolve()
            arbre = next((c for r, c in racines if cible.is_relative_to(r)), None)
            if arbre:
                compte[arbre] += 1
        if compte:
            return compte
    return Counter()


def retrouver(moteur, ident: str, depuis: str | None = None) -> dict | None:
    """L'arbre de travail que la tâche a écrit (journal) et actif depuis `depuis` (date ISO du début
    du tour) : modifié et non enregistré (`sale`) ou enregistré depuis. None sans dépôt, sans geste
    de la tâche ou sans arbre actif : mieux vaut se taire que désigner l'arbre d'autrui."""
    dossier, _ = depot.dossier_de_travail(moteur.vault, ident)
    if not dossier:
        return None
    try:
        limite = dt.datetime.fromisoformat(depuis).timestamp() if depuis else dt.datetime.now().timestamp() - FENETRE_S
    except ValueError:
        limite = dt.datetime.now().timestamp() - FENETRE_S
    presents = [a for a in arbres(dossier) if Path(a["arbre"]).is_dir()]
    if not presents:
        return None
    try:
        compte = _gestes(Path(moteur.config.donnees), ident, Path(dossier), [a["arbre"] for a in presents])
    except (OSError, ValueError, RuntimeError) as e:  # un journal illisible ne gêne jamais l'arrêt ni la reprise
        log.warning("gestes de %s illisibles : %s", ident, e)
        return None
    actifs = []
    for a in presents:
        if not compte[a["arbre"]]:
            continue
        date = _git(a["arbre"], "log", "-1", "--format=%ct|%h %s")
        quand, _, sujet = date.partition("|")
        sale = bool(_git(a["arbre"], "status", "--porcelain"))
        if sale or (quand.isdigit() and int(quand) >= limite):
            actifs.append({**a, "dernier": sujet.strip(), "sale": sale, "_t": int(quand) if quand.isdigit() else 0})
    if not actifs:
        return None
    meilleur = max(actifs, key=lambda a: (compte[a["arbre"]], a["sale"], a["_t"]))
    meilleur.pop("_t")
    return meilleur


def phrase(info: dict) -> str:
    cle = "serveur.etape.note_sale" if info["sale"] else "serveur.etape.note"
    return langues.t(cle, arbre=info["arbre"], branche=info["branche"], dernier=info["dernier"] or "?")


def rappel(moteur, ident: str) -> str:
    """Fin du message de reprise : où retrouver le travail (vide si rien à retrouver)."""
    info = retrouver(moteur, ident)
    return " " + langues.t("serveur.etape.rappel", arbre=info["arbre"], branche=info["branche"]) if info else ""


def noter(moteur, ident: str, depuis: str | None) -> None:
    """INV-REPRISE-2 : l'arbre de travail et la branche, dans la « Situation » de la fiche."""
    info = retrouver(moteur, ident, depuis)
    if not info:
        return
    try:
        fiche = fiches.lire_fiche(fiches.lire(moteur.vault.tache(ident).chemin))
        reste = fiche.get("situation") or ""
        if reste.startswith(MARQUE):  # la note d'un arrêt précédent est remplacée, pas empilée
            reste = reste.partition(" | ")[2]
        fiche["situation"] = f"{MARQUE} {phrase(info)}" + (f" | {reste}" if reste else "")
        moteur.vault.modifier(ident, {}, fiche)
    except Exception as e:  # noqa: BLE001 — une note manquée ne gêne jamais l'arrêt d'un tour
        log.warning("étape de %s non notée : %s", ident, e)


def consigne(moteur, ident: str) -> str:
    """INV-REPRISE-2 : fin de la consigne d'un tour de développement (tâche d'un projet à dépôt)."""
    dossier, _ = depot.dossier_de_travail(moteur.vault, ident)
    return "\n" + langues.t("serveur.etape.consigne") if dossier else ""
