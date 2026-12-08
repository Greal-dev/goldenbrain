"""Accès au dépôt de configuration : vérifier, se connecter à GitHub, confier un jeton au gestionnaire du système.

Rôle : `git ls-remote` borné → accessible / vide / introuvable / connexion requise ; connexion par `gh auth login
--web` (code à usage unique relayé à l'interface) puis `gh auth setup-git` ; à défaut, jeton remis au
gestionnaire d'identifiants de git (`git credential approve`), refusé si aucun n'est configuré ou s'il
stocke en clair (`store`).
Frontières : aucun jeton n'est écrit par GoldenBrain (ni config.toml, ni vault, ni journal) ni rendu dans une
réponse ou une erreur : il transite en mémoire jusqu'au gestionnaire ; git et gh par liste d'arguments.
Invariants portés : INV-SYNCCFG-2, INV-MAJ-2.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from urllib.parse import urlsplit

from .synchro_config import environnement

DELAI_S = 30
CODE = re.compile(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b")
ADRESSE_WEB = re.compile(r"https://\S+/login/device\S*")
PAGE_JETON = "https://github.com/settings/personal-access-tokens/new"


class Refus(Exception):
    """Motif lisible (clé de langue `serveur.synchro.<motif>`)."""

    def __init__(self, motif: str):
        super().__init__(motif)
        self.motif = motif


def gh() -> str | None:
    return shutil.which("gh")


def verifier(depot: str) -> dict:
    """État d'accès sans rien écrire : `git ls-remote`, sans invite, délai borné."""
    try:
        r = subprocess.run(["git", "ls-remote", "--", depot], capture_output=True, timeout=DELAI_S,
                           env=environnement())
    except FileNotFoundError:
        return {"acces": "sans_git", "gh": bool(gh())}
    except subprocess.TimeoutExpired:
        return {"acces": "injoignable", "gh": bool(gh())}
    err = r.stderr.decode("utf-8", "replace").lower()
    if r.returncode == 0:
        acces = "accessible" if r.stdout.strip() else "vide"
    elif any(x in err for x in ("authentication", "could not read username", "terminal prompts disabled",
                                "permission denied", "403", "401", "credential")):
        acces = "connexion_requise"
    elif any(x in err for x in ("not found", "does not appear to be a git repository", "does not exist", "404")):
        # GitHub répond « introuvable » à un dépôt privé quand on n'est pas connecté : on le dit.
        acces = "introuvable"
    else:
        acces = "injoignable"
    return {"acces": acces, "gh": bool(gh()), "page_jeton": PAGE_JETON if _hote(depot) == "github.com" else ""}


def _hote(depot: str) -> str:
    if depot.startswith("git@"):
        return depot[4:].split(":", 1)[0]
    return urlsplit(depot).hostname or ""


def deposer_jeton(depot: str, jeton: str) -> dict:
    """INV-SYNCCFG-2 : le jeton va au seul gestionnaire d'identifiants ; jamais écrit ni renvoyé ici."""
    if not depot.startswith("https://") or not (hote := _hote(depot)):
        raise Refus("jeton_https")
    if not jeton or len(jeton) > 400 or any(c in jeton for c in "\r\n\x00 "):
        raise Refus("jeton_invalide")
    try:
        aides = subprocess.run(["git", "config", "--get-all", "credential.helper"], capture_output=True,
                               timeout=DELAI_S, env=environnement()).stdout.decode("utf-8", "replace").split()
    except (OSError, subprocess.TimeoutExpired):
        aides = []
    if not [a for a in aides if a and a != "store"]:  # aucun gestionnaire, ou stockage en clair : refus
        raise Refus("sans_gestionnaire")
    entree = f"protocol=https\nhost={hote}\nusername=x-access-token\npassword={jeton}\n\n".encode("utf-8")
    try:
        r = subprocess.run(["git", "credential", "approve"], input=entree, capture_output=True, timeout=DELAI_S,
                           env=environnement())
    except (OSError, subprocess.TimeoutExpired):
        raise Refus("gestionnaire_echec") from None  # `from None` : pas de trace qui porterait l'entrée
    if r.returncode:
        raise Refus("gestionnaire_echec")
    return verifier(depot)


class ConnexionGh:
    """`gh auth login --web` en arrière-plan : le code à usage unique est relevé pour l'interface ;
    gh ouvre lui-même le navigateur. Fin réussie → `gh auth setup-git`."""

    def __init__(self):
        self.etat = {"etape": "", "code": "", "adresse": "", "erreur": ""}
        self.pret = threading.Event()
        self.fil: threading.Thread | None = None

    def lancer(self, attente: float = 15) -> dict:
        if not (commande := gh()):
            raise Refus("sans_gh")
        if self.fil and self.fil.is_alive():
            return dict(self.etat)
        self.etat = {"etape": "en_cours", "code": "", "adresse": "", "erreur": ""}
        self.pret.clear()
        self.fil = threading.Thread(target=self._suivre, args=(commande,), daemon=True, name="gh-connexion")
        self.fil.start()
        self.pret.wait(attente)
        return dict(self.etat)

    def _suivre(self, commande: str) -> None:
        try:
            p = subprocess.Popen([commande, "auth", "login", "--web", "--git-protocol", "https", "--hostname",
                                  "github.com"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, env=environnement())
            for brut in iter(p.stdout.readline, b""):
                ligne = brut.decode("utf-8", "replace")
                if (m := CODE.search(ligne)) and not self.etat["code"]:
                    self.etat["code"] = m.group(1)
                if m := ADRESSE_WEB.search(ligne):
                    self.etat["adresse"] = m.group(0)
                if "enter" in ligne.lower() or "?" in ligne:  # « Press Enter… » : gh ouvre alors le navigateur
                    p.stdin.write(b"\n")
                    p.stdin.flush()
                    self.pret.set()
            code = p.wait(timeout=900)
            if code == 0:
                subprocess.run([commande, "auth", "setup-git"], capture_output=True, timeout=DELAI_S,
                               env=environnement())
                self.etat["etape"] = "fait"
            else:
                self.etat.update(etape="echec", erreur="gh")
        except (OSError, subprocess.SubprocessError):
            self.etat.update(etape="echec", erreur="gh")
        finally:
            self.pret.set()
