"""Synchronisation de la configuration des assistants entre postes : le clone d'un dépôt git privé est la source.

Rôle : tenir le clone ; une fois le poste branché (`synchro_branchement`), toute écriture d'un outil tombe dans
le clone : une passe courte (1 min) la committe et l'envoie ; une récupération (démarrage, 5 min, à la
demande) intègre le distant si la fusion est propre, sinon liste les conflits sans rien toucher (choix « garder
ce poste / garder l'autre / voir les deux »). Anti-secret avant chaque commit, historique d'un fichier,
« Revenir à cette version » (nouveau commit), `liens.toml`.
Persistance : `<etat>` JSON (branchements, conflits, dernier résultat) ; clone dans `dossier`.
Frontières : git par liste d'arguments, jamais de shell, jamais de force ; n'importe ni le moteur ni le vault
(l'exécuteur distant s'en sert) ; aucune route ici (`api_synchro.py`).
Invariants portés : INV-SYNCCFG-1, INV-MAJ-2.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import platform
import re
import subprocess
import threading
import time
from pathlib import Path

from . import synchro_branchement as br
from . import synchro_registre as reg
from .config_synchro import ADRESSE, ConfigSynchro

log = logging.getLogger(__name__)
DELAI_GIT_S = 120
VEILLE_S, RECUPERATION_S = 60, 300
IDENTITE = ("-c", "user.name=GoldenBrain", "-c", "user.email=goldenbrain@example.org")
SHA = re.compile(r"[0-9a-f]{7,40}")
SEP, FIN = "\x1f", "\x1e"


class ErreurSynchro(Exception):
    pass


def _maintenant() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def environnement() -> dict:
    # INV-MAJ-2 : aucune invite d'identifiants qui bloquerait un processus sans terminal.
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


class Synchro:
    def __init__(self, reglage: ConfigSynchro, dossier: Path, etat: Path, maison=None, poste: str = ""):
        self.reglage, self.dossier, self.chemin_etat = reglage, Path(dossier), Path(etat)
        self.sauvegardes = self.chemin_etat.parent / "synchro-sauvegardes"
        self._maison = maison
        self.poste = poste or platform.node() or "poste"
        self.verrou = threading.RLock()
        self.recupere_a = 0.0

    def maison(self) -> Path:
        if self._maison is not None:
            return Path(self._maison)
        from .reflexes import maison  # import tardif : reflexes importe langues → config
        return maison()

    def actif(self) -> bool:
        return bool(self.reglage.actif and self.reglage.depot)

    # --- état persistant ---------------------------------------------------------------------------
    def etat(self) -> dict:
        try:
            e = json.loads(self.chemin_etat.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            e = {}
        e = e if isinstance(e, dict) else {}
        for k, v in (("conflits", {}), ("bloques", []), ("liens", []), ("branchements", []), ("genere", {})):
            e.setdefault(k, v)
        return e

    def _noter(self, e: dict) -> None:
        self.chemin_etat.parent.mkdir(parents=True, exist_ok=True)
        br._ecrire(self.chemin_etat, json.dumps(e, ensure_ascii=False, indent=1).encode("utf-8"))

    # --- git ---------------------------------------------------------------------------------------
    def git(self, *args: str, entree: bytes | None = None, ok: tuple[int, ...] = (0,), ici: bool = True) -> bytes:
        avant = ["-C", str(self.dossier)] if ici else []
        try:
            r = subprocess.run(["git", *avant, *args], input=entree, capture_output=True, timeout=DELAI_GIT_S,
                               env=environnement())
        except FileNotFoundError as e:
            raise ErreurSynchro("git introuvable") from e
        except subprocess.TimeoutExpired as e:
            raise ErreurSynchro(f"git {args[0]} : délai dépassé") from e
        if r.returncode not in ok:
            raise ErreurSynchro((r.stderr or r.stdout).decode("utf-8", "replace").strip()[:500] or f"git {args[0]}")
        return r.stdout

    def _texte(self, *args: str) -> str:
        return self.git(*args).decode("utf-8", "replace").strip()

    def cloner(self, changer: bool = False) -> None:
        if not ADRESSE.fullmatch(self.reglage.depot):
            raise ErreurSynchro("adresse de dépôt invalide")
        if (self.dossier / ".git").exists() and self._texte("remote", "get-url", "origin") != self.reglage.depot:
            if not changer:  # poste branché : ses liens visent ce clone, on ne le déplace pas sous eux
                raise ErreurSynchro("adresse du dépôt changée : débranchez puis rebranchez ce poste")
            # Autre dépôt : l'ancien clone est mis de côté (jamais effacé), le nouveau part de zéro.
            self.dossier.rename(self.dossier.with_name(f"{self.dossier.name}-{dt.datetime.now():%Y%m%d-%H%M%S}"))
        if not (self.dossier / ".git").exists():
            self.dossier.parent.mkdir(parents=True, exist_ok=True)
            self.git("clone", "--quiet", "--", self.reglage.depot, str(self.dossier), ici=False)
            if not self.git("branch", "-r").strip():  # dépôt vide : la branche s'appelle main partout
                self.git("symbolic-ref", "HEAD", "refs/heads/main")
        # Octets tels quels sur chaque OS : une conversion de fins de ligne ferait voir un changement partout.
        self.git("config", "core.autocrlf", "false")
        self.git("config", "core.symlinks", "true")

    def branche(self) -> str:
        return self._texte("symbolic-ref", "--short", "HEAD")

    def _ref(self, nom: str) -> str | None:
        return nom if self.git("rev-parse", "--verify", "--quiet", nom, ok=(0, 1)).strip() else None

    def distante(self) -> str | None:
        return self._ref(f"refs/remotes/origin/{self.branche()}")

    def _identite(self) -> tuple[str, ...]:
        ident = () if self.git("var", "GIT_COMMITTER_IDENT", ok=(0, 128)).strip() else IDENTITE
        return (*ident, "-c", "commit.gpgsign=false")

    def _message(self, raison: str) -> str:
        return f"{raison or 'Synchronisation'}\n\nPoste: {self.poste}\n"

    # --- brancher / débrancher -------------------------------------------------------------------------
    def brancher(self) -> dict:
        """Clone (ou reprend) le dépôt, intègre la configuration du poste, puis la fait renvoyer au clone."""
        with self.verrou:
            self.cloner(changer=not self.etat().get("branche"))
            self.git("fetch", "--quiet", "--prune", "origin")
            if (ref := self.distante()) and not self._ref("HEAD"):
                self.git("reset", "--quiet", "--hard", ref)
            e = self.etat()
            if e.get("depot") != self.reglage.depot:  # appariement neuf : rien de l'ancien dépôt n'est présumé
                e.update(conflits={}, liens=[], bloques=[], depot=self.reglage.depot)
            self._migrate_shared()
            br.brancher(e, self.maison(), self.dossier, self.sauvegardes)
            self._noter(e)
        return self.passe(True, f"Branchement de {self.poste}")

    def _migrate_shared(self) -> None:
        """INV-SYNCCFG-1 : `consignes/communes.md` devient `consignes/AGENTS.md`, sans perte, à la première passe.
        Sans effet si le nom nouveau existe déjà (rien n'est écrasé) ou si l'ancien est absent."""
        old, new = self.dossier / reg.LEGACY_SHARED, self.dossier / reg.COMMUNES
        if not old.exists() or new.exists():
            return
        if self._texte("ls-files", "--", reg.LEGACY_SHARED):  # suivi : le renommage passe par git (historique)
            self.git("mv", "--", reg.LEGACY_SHARED, reg.COMMUNES)
        else:
            old.rename(new)

    def debrancher(self) -> dict:
        with self.verrou:
            e = self.etat()
            br.debrancher(e, self.dossier)
            self._noter(e)
            return self.public(e)

    # --- passe -------------------------------------------------------------------------------------------
    def passe(self, recuperer: bool = False, raison: str = "") -> dict:
        """Committe et envoie ce qui a changé dans le clone ; avec `recuperer`, intègre d'abord le distant.
        Réseau absent : rien n'est perdu (le commit attend), état « en retard »."""
        with self.verrou:
            e = self.etat()
            if not self.actif() or not e.get("branche"):
                return self.public(e)
            e.update(essai=_maintenant(), erreur="")
            try:
                self.cloner()
                self._migrate_shared()
                br.entretenir(e, self.maison(), self.dossier, self.sauvegardes)
                self._liens(e)
                self._exclure()
                self._committer(e, raison)
                if recuperer:
                    self.recupere_a = time.monotonic()
                    self.git("fetch", "--quiet", "--prune", "origin")
                    self._integrer(e)
                    br.lier_skills(self.maison(), self.dossier)  # skills reçus ou retirés à l'instant
                if not e["bloques"]:
                    self._envoyer()
                e.update(resultat="en_retard" if e["bloques"] else "a_jour",
                         **({} if e["bloques"] else {"derniere": _maintenant()}))
            except (ErreurSynchro, OSError) as err:
                e.update(resultat="en_retard", erreur=str(err))
            self._noter(e)
            return self.public(e)

    def _exclure(self) -> None:
        """Exclusions dures et liens de skills : dans `.git/info/exclude`, jamais versionnés."""
        lignes = reg.motifs_exclusion() + [f"/{x['chemin']}" for x in self._liens_clone()]
        br._ecrire(self.dossier / ".git" / "info" / "exclude", ("\n".join(lignes) + "\n").encode("utf-8"))

    def _liens_clone(self) -> list[dict]:
        sortie = []
        for d in sorted({d for d, _, _ in reg.DOSSIERS}):
            if (self.dossier / d).is_dir():
                _, liens = reg.parcourir(self.dossier / d)
                sortie += [{"chemin": f"{d}/{r}", "lien": p} for r, p in liens.items()]
        return sortie

    def _liens(self, e: dict) -> None:
        """INV-SYNCCFG-1 : union des liens consignés et de ceux de ce poste ; ceux qui manquent ici : « à installer »."""
        f = self.dossier / reg.LIENS
        avant = f.read_bytes() if f.is_file() else b""
        fusion = {x["chemin"]: x for x in reg.lire_liens(avant)}
        for x in self._liens_clone():
            fusion[x["chemin"]] = {"chemin": x["chemin"], "cible": reg.cible_lisible(x["lien"], self.maison()),
                                   "depot": self._origine(x["lien"])}
        if fusion and (texte := reg.ecrire_liens(list(fusion.values()))) != avant:
            br._ecrire(f, texte)
        e["liens"] = [{**x, "present": os.path.exists(self.dossier / x["chemin"])}
                      for x in sorted(fusion.values(), key=lambda x: x["chemin"])]

    @staticmethod
    def _origine(p: Path) -> str:
        try:
            r = subprocess.run(["git", "-C", os.path.realpath(p), "remote", "get-url", "origin"], capture_output=True,
                               timeout=20, env=environnement())
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""

    def _committer(self, e: dict, raison: str) -> None:
        self.git("add", "-A")
        noms = [x for x in self.git("diff", "--cached", "--name-only", "-z", "--no-renames", "--diff-filter=AM").decode(
            "utf-8", "replace").split("\x00") if x]
        e["bloques"] = [{"chemin": n, "motif": m} for n in noms
                        if (p := self.dossier / n).is_file() and (m := reg.suspect(p.read_bytes()))]
        if e["bloques"]:  # INV-SYNCCFG-1 : un fichier suspect bloque tout l'envoi ; rien n'est committé
            self.git("reset", "--quiet")
            e.update(resultat="en_retard")
            return
        if self._indexe_vide():
            return
        self.git(*self._identite(), "commit", "--quiet", "-m", self._message(raison))

    def _indexe_vide(self) -> bool:
        r = subprocess.run(["git", "-C", str(self.dossier), "diff", "--cached", "--quiet"], capture_output=True,
                           env=environnement())
        return r.returncode == 0

    def _integrer(self, e: dict) -> None:
        """Fusion du distant seulement si elle est propre, ou si chaque fichier en conflit a reçu « garder ce poste »."""
        ref = self.distante()
        conflits = e["conflits"]
        if not ref:
            return
        if not self._ref("HEAD"):
            self.git("reset", "--quiet", "--hard", ref)
            return
        if self._ancetre(ref):
            for r in [r for r, c in conflits.items() if c["genre"] == "fusion"]:
                conflits.pop(r)
            return
        r = subprocess.run(["git", "-C", str(self.dossier), "merge-tree", "--write-tree", "--name-only",
                            "--no-messages", "HEAD", ref], capture_output=True, env=environnement())
        if r.returncode not in (0, 1):
            raise ErreurSynchro(r.stderr.decode("utf-8", "replace").strip()[:500])
        noms = [x for x in r.stdout.decode("utf-8", "replace").splitlines()[1:] if x]
        for x in [x for x, c in conflits.items() if c["genre"] == "fusion" and x not in noms]:
            conflits.pop(x)
        restants = [x for x in noms if conflits.get(x, {}).get("choix") != "poste"]
        for x in restants:  # INV-SYNCCFG-1 : rien n'est fusionné ni écrasé ; les deux versions restent
            conflits.setdefault(x, {"genre": "fusion", "depuis": _maintenant()})
        if restants:
            return
        message = self._message(f"Intégration des changements distants sur {self.poste}")
        if not noms:
            self.git(*self._identite(), "merge", "--quiet", "--no-edit", "-m", message, ref)
            return
        renommes = self._renommes(ref)
        self.git(*self._identite(), "merge", "--quiet", "--no-ff", "--no-commit", ref, ok=(0, 1))
        for x in noms:
            if self._existe("HEAD", x):
                self.git("checkout", "--ours", "--", x)
                self.git("add", "--", x)
            else:
                self.git("rm", "--quiet", "--force", "--ignore-unmatch", "--", x)
                if (source := renommes.get(x)) and self._existe("HEAD", source):
                    self.git("checkout", "HEAD", "--", source)  # renommé là-bas : la version d'ici reste à son nom
            conflits.pop(x, None)
        self.git(*self._identite(), "commit", "--quiet", "-m", message)

    def _renommes(self, ref: str) -> dict[str, str]:
        """Renommages faits côté `ref` depuis l'ancêtre commun : nouveau chemin → ancien."""
        base = self._texte("merge-base", "HEAD", ref)
        x = self.git("diff", "--name-status", "-z", "-M", "--diff-filter=R", base, ref).decode(
            "utf-8", "replace").split("\x00")
        return {x[i + 2]: x[i + 1] for i in range(0, len(x) - 2, 3)}

    def _ancetre(self, ref: str) -> bool:
        r = subprocess.run(["git", "-C", str(self.dossier), "merge-base", "--is-ancestor", ref, "HEAD"],
                           capture_output=True, env=environnement())
        return r.returncode == 0

    def _existe(self, ref: str, rel: str) -> bool:
        r = subprocess.run(["git", "-C", str(self.dossier), "cat-file", "-e", f"{ref}:{rel}"], capture_output=True,
                           env=environnement())
        return r.returncode == 0

    def _envoyer(self) -> None:
        if not self._ref("HEAD"):
            return
        ref = self.distante()
        if ref and self._texte("rev-parse", "HEAD") == self._texte("rev-parse", ref):
            return
        if ref and not self._ancetre(ref):
            return  # distant non intégré (conflit) : rien n'est poussé, jamais de force
        self.git("push", "--quiet", "origin", f"HEAD:refs/heads/{self.branche()}")
        self.git("fetch", "--quiet", "origin")

    def tenter(self, recuperer: bool = False, raison: str = "") -> dict | None:
        """Passe qui ne lève jamais (fond, après écriture) : l'échec est dans l'état."""
        try:
            return self.passe(recuperer, raison)
        except Exception as err:  # noqa: BLE001 — une synchro manquée ne fait pas tomber le serveur
            log.warning("synchronisation de la configuration : %s", err)
            return None

    # --- conflits, historique, retour --------------------------------------------------------------
    def voir(self, rel: str) -> dict:
        """Les deux versions d'un fichier en conflit (None : absent de ce côté)."""
        e = self.etat()
        c = e["conflits"][rel]
        lire = lambda b: b.decode("utf-8", "replace") if b is not None else None  # noqa: E731
        if c["genre"] == "fusion":
            ref = self.distante()
            poste = br._lire(self.dossier / rel)
            autre = self.git("show", f"{ref}:{rel}") if ref and self._existe(ref, rel) else None
        elif c["genre"] == "integration":
            poste, autre = br._lire(Path(c["sauvegarde"])), br._lire(self.dossier / rel)
        else:
            poste, autre = br._lire(Path(c["poste"])), br.agregat(c["harnais"], self.dossier)
        return {"chemin": rel, "genre": c["genre"], "poste": lire(poste), "autre": lire(autre)}

    def resoudre(self, rel: str, choix: str) -> dict:
        """« poste » : la version de ce poste l'emporte ; « autre » : celle du dépôt revient ici. Puis une passe."""
        if choix not in ("poste", "autre"):
            raise ValueError(choix)
        with self.verrou:
            e = self.etat()
            c = e["conflits"][rel]
            if c["genre"] == "fusion" and choix == "poste":
                c["choix"] = "poste"  # appliqué à la fusion, quand chaque conflit a son choix
            elif c["genre"] == "fusion":
                ref = self.distante()
                if ref and self._existe(ref, rel):
                    br._ecrire(self.dossier / rel, self.git("show", f"{ref}:{rel}"))
                else:
                    (self.dossier / rel).unlink(missing_ok=True)
                e["conflits"].pop(rel)
            elif c["genre"] == "integration":
                if choix == "poste":
                    br._ecrire(self.dossier / rel, Path(c["sauvegarde"]).read_bytes())
                e["conflits"].pop(rel)
            else:
                e["conflits"].pop(rel)
                h = c["harnais"]
                f = next(f for x, f, _ in reg.consignes(self.maison()) if x == h)
                br.garder_agregat(h, f, Path(c["poste"]), self.dossier, e, choix == "poste")
            self._noter(e)
            return self.passe(True, f"Conflit sur {rel} : version {'de ' + self.poste if choix == 'poste' else 'du dépôt'} gardée")

    def versions(self, rel: str) -> list[dict]:
        if not (self.dossier / ".git").exists() or not self._ref("HEAD"):
            return []
        brut = self.git("log", f"--format=%H{SEP}%aI{SEP}%s{SEP}%(trailers:key=Poste,valueonly,separator= ){FIN}",
                        "HEAD", "--", rel).decode("utf-8", "replace")
        sortie = []
        for x in brut.split(FIN):
            if x.strip():
                h, date, sujet, poste = (x.strip("\n").split(SEP) + [""] * 4)[:4]
                sortie.append({"sha": h, "date": date, "message": sujet, "poste": poste.strip()})
        return sortie

    def revenir(self, rel: str, sha: str) -> dict:
        """Remet la version `sha` dans le clone, puis une passe l'envoie : nouvel enregistrement, rien de réécrit."""
        if not SHA.fullmatch(sha or "") or ".." in rel.split("/") or reg.exclu(rel.split("/")):
            raise ValueError(sha)
        with self.verrou:
            if rel in self.etat()["conflits"]:
                raise KeyError(rel)
            if self._existe(sha, rel):
                br._ecrire(self.dossier / rel, self.git("show", f"{sha}:{rel}"))
            else:
                (self.dossier / rel).unlink(missing_ok=True)
            return self.passe(False, f"Retour de {rel} à la version {sha[:7]}")

    # --- état affiché -------------------------------------------------------------------------------
    def public(self, e: dict | None = None) -> dict:
        e = e or self.etat()
        if not self.actif():
            etat = "desactive"
        elif not e.get("branche"):
            etat = "a_brancher"
        elif any(c.get("choix") != "poste" for c in e["conflits"].values()):
            etat = "conflit"
        elif e.get("resultat") == "a_jour":
            etat = "a_jour"
        else:
            etat = "en_retard"
        return {"etat": etat, "actif": self.actif(), "branche": bool(e.get("branche")), "depot": self.reglage.depot,
                "dossier": str(self.dossier), "poste": self.poste, "derniere": e.get("derniere", ""),
                "essai": e.get("essai", ""), "erreur": e.get("erreur", ""), "sauvegarde": e.get("sauvegarde", ""),
                "conflits": [{"chemin": r, "genre": c["genre"], "choix": c.get("choix", ""), "depuis": c.get("depuis", "")}
                             for r, c in sorted(e["conflits"].items())],
                "bloques": e["bloques"], "liens": e["liens"],
                "branchements": [{"poste": b["poste"], "genre": b["genre"]} for b in e["branchements"]]}


# --- instance du serveur : point de branchement unique -------------------------------------------------
_courante: Synchro | None = None


def installer(s: Synchro | None) -> None:
    global _courante
    _courante = s


def courante() -> Synchro | None:
    return _courante


def apres_ecriture(raison: str) -> threading.Thread | None:
    """INV-SYNCCFG-1 : appelé après toute écriture de configuration par GoldenBrain (écran Consignes, REX)."""
    s = _courante
    if not s or not s.actif():
        return None
    t = threading.Thread(target=s.tenter, args=(False, raison), daemon=True, name="synchro-config")
    t.start()
    return t


async def boucle() -> None:
    """Passe courte chaque minute ; récupération du distant au démarrage puis toutes les 5 minutes."""
    while True:
        if (s := _courante) and s.actif():
            recuperer = not s.recupere_a or time.monotonic() - s.recupere_a >= RECUPERATION_S
            await asyncio.to_thread(s.tenter, recuperer, "Synchronisation")
        await asyncio.sleep(VEILLE_S)
