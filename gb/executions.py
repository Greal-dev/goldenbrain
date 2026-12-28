"""Exécutions : lancer un harnais sur une cible, suivre, arrêter, basculer, tenir le bilan.

Cible : `t:<id de tâche>` ou `d:<chemin de niveau>`. Tout ce qui est éphémère
(conversation, brouillon) vit dans le dossier d'état, jamais dans le cerveau.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from . import config, harnais, plateforme, rangement
from .cerveau import Cerveau, Confirmation, Conflit, Erreur, Interdit, Introuvable
from .favoris import Favoris

BIN = Path(__file__).resolve().parent.parent / "bin"
VERSION_REGLES = 6      # à incrémenter quand le préambule change : il est alors renvoyé aux sessions en cours


def _court(texte: str) -> str:
    ligne = " ".join(texte.split())
    return ligne if len(ligne) <= 60 else ligne[:59] + "…"


def _maintenant() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _corbeille_en_ligne(p: Path) -> bool:
    """Vrai sur un montage rclone : la corbeille du bureau y créerait un dossier caché, en ligne."""
    try:
        montages = [l.split(" ")[1:3] for l in Path("/proc/self/mounts").read_text("utf-8").splitlines()]
    except OSError:
        return False
    lieux = [(m.replace("\\040", " "), genre) for m, genre in montages]
    genre = max(((m, g) for m, g in lieux if p.is_relative_to(m)), key=lambda x: len(x[0]), default=("", ""))[1]
    return genre == "fuse.rclone"


class Executions:
    def __init__(self, cfg: dict, cerveau: Cerveau, etat: config.Etat, dossier: Path | None = None):
        self.cfg, self.cerveau, self.etat = cfg, cerveau, etat
        self.dossier = dossier or config.dossier_etat()
        self.favoris = Favoris(self.dossier, cerveau)
        (self.dossier / "cibles").mkdir(parents=True, exist_ok=True)
        self.verrou = threading.RLock()
        self._actives: dict[str, dict] = {}
        self._abonnes: dict[str, set] = {}
        self._metas: dict[str, dict] = {}
        self._passages: list[dict] = []     # exécutions récentes : {cible, debut, fin}
        self._file: dict[str, list[dict]] = {}     # messages reçus pendant une exécution, par cible
        self._relais: set[str] = set()             # entre deux traitements enchaînés : toujours au travail
        self._attente: list[tuple] = []     # exécutions de fond retenues : (rang de priorité, heure, cible)
        for f in (self.dossier / "cibles").glob("*/meta.json"):
            try:
                m = json.loads(f.read_text("utf-8"))
                self._metas[m["cible"]] = m
            except (OSError, ValueError, KeyError):
                pass
        # exécutions en cours, tenues sur disque : ce qui s'y trouve au démarrage a été coupé par un arrêt
        self._fichier_en_cours = self.dossier / "en-cours.json"
        self._fichier_interrompues = self.dossier / "interrompues.json"
        self._en_cours: dict[str, list[dict]] = {}
        self.interrompues: list[dict] = []
        self._tient_le_journal = False      # seul le service tient le journal des exécutions en cours

    def relever_interruptions(self):
        """À appeler par le service à son démarrage, et par lui seul.

        Une commande `gb` lancée pendant qu'une exécution tourne ne doit jamais prendre cette exécution
        pour une interruption : elle ne lit ni n'écrit ce journal.
        """
        self._tient_le_journal = True
        self.interrompues = self._lire_json(self._fichier_interrompues, [])
        for cible, messages in self._lire_json(self._fichier_en_cours, {}).items():
            for m in messages:
                self.interrompues.append({"cible": cible, **m})
                try:
                    self.publier(cible, {"t": "erreur", "interrompue": True,
                                         "texte": "Exécution interrompue par un arrêt du service : ce message n'a pas "
                                                  "été traité jusqu'au bout. Il attend d'être relancé ou écarté."})
                except OSError:
                    pass
        self._ecrire_json(self._fichier_interrompues, self.interrompues)
        self._ecrire_json(self._fichier_en_cours, {})

    @staticmethod
    def _lire_json(fichier: Path, defaut):
        try:
            return json.loads(plateforme.lire(fichier))
        except (OSError, ValueError):
            return defaut

    @staticmethod
    def _ecrire_json(fichier: Path, donnees):
        tmp = fichier.with_suffix(".tmp")
        tmp.write_text(json.dumps(donnees, ensure_ascii=False), "utf-8")
        plateforme.remplacer(tmp, fichier)

    def _noter_depart(self, cible: str, texte: str, origine: str):
        if not self._tient_le_journal:
            return
        with self.verrou:
            self._en_cours.setdefault(cible, []).append({"texte": texte, "origine": origine, "quand": _maintenant()})
            self._ecrire_json(self._fichier_en_cours, self._en_cours)

    def _noter_fin(self, cible: str):
        if not self._tient_le_journal:
            return
        with self.verrou:
            if self._en_cours.pop(cible, None) is not None:
                self._ecrire_json(self._fichier_en_cours, self._en_cours)

    def reprendre(self, indice: int, action: str) -> dict:
        """Relance ou écarte une exécution interrompue par un arrêt du service."""
        with self.verrou:
            if not 0 <= indice < len(self.interrompues):
                raise Introuvable("exécution interrompue introuvable : rechargez la liste")
            entree = self.interrompues[indice]
        if action == "relancer":
            self.message(entree["cible"], entree["texte"],
                         origine=entree["origine"] if entree["origine"] in ("routine", "agent") else "utilisateur")
        elif action != "ecarter":
            raise Erreur("action attendue : relancer ou ecarter")
        with self.verrou:
            self.interrompues = [e for e in self.interrompues if e is not entree]
            self._ecrire_json(self._fichier_interrompues, self.interrompues)
        self.signaler()
        return {"ok": True}

    # --- Cibles ----------------------------------------------------------

    def contexte(self, cible: str) -> dict:
        """Valide la cible et rend {cible, tache, niveau, cwd}."""
        if not isinstance(cible, str) or cible[:2] not in ("t:", "d:"):
            raise Erreur("cible attendue : t:<tâche> ou d:<niveau>")
        if cible[0] == "t":
            ident = self.cerveau.id_tache(cible[2:])
            niveau = self.cerveau.scanner()["taches"][ident]["niveau"]
            return {"cible": "t:" + ident, "tache": ident, "niveau": niveau,
                    "cwd": self.cerveau.resoudre(niveau)}
        p = self.cerveau.resoudre(cible[2:])
        niveau = self.cerveau.rel(p)
        if not p.is_dir() and not self.cerveau.dossier_en_ligne(niveau):
            raise Introuvable(f"niveau introuvable : {cible[2:]}")
        return {"cible": "d:" + niveau, "tache": None, "niveau": niveau, "cwd": p}

    def _dossier(self, cible: str) -> Path:
        d = self.dossier / "cibles" / hashlib.sha1(cible.encode()).hexdigest()[:16]
        d.mkdir(parents=True, exist_ok=True)
        return d

    def meta(self, cible: str) -> dict:
        with self.verrou:
            return self._metas.setdefault(cible, {"cible": cible, "sessions": {}, "profil": None,
                                                  "fichiers": [], "dernier": None})

    def _sauver(self, cible: str):
        with self.verrou:
            m = self.meta(cible)
            f = self._dossier(cible) / "meta.json"
            tmp = f.with_suffix(".tmp")
            tmp.write_text(json.dumps(m, ensure_ascii=False), "utf-8")
            plateforme.remplacer(tmp, f)

    def journal(self, message: str):
        f = self.dossier / "journal.log"
        try:
            if f.exists() and f.stat().st_size > 1_000_000:
                f.write_text("", "utf-8")
            with open(f, "a", encoding="utf-8") as h:
                h.write(f"{_maintenant()} {message}\n")
        except OSError:
            pass

    # --- Diffusion -------------------------------------------------------

    def abonner(self, cible: str) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=2000)
        with self.verrou:
            self._abonnes.setdefault(cible, set()).add(q)
        return q

    def desabonner(self, cible: str, q):
        with self.verrou:
            self._abonnes.get(cible, set()).discard(q)

    def _diffuser(self, cible: str, ev: dict):
        with self.verrou:
            abonnes = list(self._abonnes.get(cible, ()))
        for q in abonnes:
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def signaler(self):
        """Prévient l'interface qu'une liste a changé."""
        self.cerveau.invalider()
        self._diffuser("*", {"t": "etat", "h": _maintenant()})

    def publier(self, cible: str, ev: dict):
        ev = {"h": _maintenant(), **ev}
        ev.setdefault("texte", "")
        with self.verrou:
            with open(self._dossier(cible) / "conversation.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        self._diffuser(cible, ev)

    def conversation(self, cible: str) -> dict:
        cible = self.contexte(cible)["cible"]
        evs = []
        f = self._dossier(cible) / "conversation.jsonl"
        if f.exists():
            for ligne in f.read_text("utf-8").splitlines():
                try:
                    evs.append(json.loads(ligne))
                except ValueError:
                    pass
        return {"evenements": evs, "active": self.est_active(cible),
                "profil": self.meta(cible).get("profil"), "modeles": self.meta(cible).get("modeles", {}),
                "profil_effectif": self.profil_courant(cible), "en_attente": self.en_attente(cible),
                "pilote": self.est_pilote(self.contexte(cible))}

    def est_active(self, cible: str) -> bool:
        return cible in self._relais or cible in self._actives

    def actives(self) -> list[str]:
        with self.verrou:
            return [*self._actives, *(self._relais - self._actives.keys())]

    # --- Lancement -------------------------------------------------------

    def message(self, cible: str, texte: str, profil: str | None = None,
                origine: str = "utilisateur", attendre: bool = False, modele: str | None = None,
                _deja_publie: bool = False) -> dict:
        ctx = self.contexte(cible)
        cible = ctx["cible"]
        texte = (texte or "").strip()
        if not texte:
            raise Erreur("message vide")
        aparte = bool(self._APARTE.match(texte))
        question = self._APARTE.sub("", texte).strip() if aparte else texte
        if aparte and (not question or question.startswith("/")):
            raise Erreur("écrivez la question après /aparte")
        if texte.startswith("/") and not aparte:
            reponse = self._commande(ctx, texte, origine)
            if reponse is not None:
                return reponse
        etat = self.etat.lire()
        demande = profil or self.meta(cible).get("profil")
        choisi = harnais.choisir(self.cfg, etat, demande)
        if modele is not None:      # "" : revenir au modèle par défaut du profil
            if modele and not re.fullmatch(harnais.MOTIF_MODELE, modele):
                raise Erreur(f"nom de modèle invalide : {modele}")
            self.meta(cible).setdefault("modeles", {})[choisi] = modele
        modele_choisi = self.meta(cible).get("modeles", {}).get(choisi) or ""
        if aparte and not self._sait(choisi, "aparte"):
            raise Erreur("ce harnais ne sait pas poser une question à part")
        if not ctx["tache"]:
            self.cerveau.adopter(ctx["niveau"])     # l'agent y travaille : le dossier doit exister
        with self.verrou:
            if cible in self._actives:
                # un traitement est en cours : le message attend son tour, il partira à la fin
                self._file.setdefault(cible, []).append({"texte": texte, "profil": profil, "origine": origine})
                rang = len(self._file[cible])
                self._noter_depart(cible, texte, origine)
            else:
                rang = 0
                run = {"proc": None, "arret": False, "debut": time.time(), "aparte": aparte}
                self._actives[cible] = run
                run["passage"] = {"cible": cible, "debut": run["debut"], "fin": None}
                self._passages = [p for p in self._passages if (p["fin"] or run["debut"]) > run["debut"] - 86400]
                self._passages.append(run["passage"])
                if not _deja_publie:
                    self._noter_depart(cible, texte, origine)
        if rang:
            self.publier(cible, {"t": "utilisateur", "texte": texte, "profil": choisi, "en_attente": True,
                                 **({"origine": origine} if origine != "utilisateur" else {})})
            self.signaler()
            return {"ok": True, "profil": choisi, "modele": modele_choisi, "en_attente": rang}
        if not _deja_publie:
            self.publier(cible, {"t": "utilisateur", "texte": texte, "profil": choisi,
                                 **({"modele": modele_choisi} if modele_choisi else {}),
                                 **({"origine": origine} if origine != "utilisateur" else {})})
        fil = threading.Thread(target=self._executer, args=(ctx, question, choisi, run, origine),
                               daemon=True, name=f"exec:{cible}")
        fil.start()
        self.signaler()
        if attendre:
            fil.join()
        return {"ok": True, "profil": choisi, "modele": modele_choisi}

    COMMANDES = [
        {"nom": "harnais", "arguments": "<profil>", "description": "change de harnais pour cette conversation"},
        {"nom": "model", "arguments": "<modèle>", "description": "change de modèle (« defaut » pour revenir)"},
        {"nom": "nouveau", "arguments": "", "description": "repart d'une session neuve"},
        {"nom": "aparte", "arguments": "<question>", "description": "question à part : elle n'alourdit pas la conversation"},
        {"nom": "rewind", "arguments": "[n]", "description": "oublie les n derniers échanges (1 par défaut)"},
        {"nom": "stop", "arguments": "", "description": "arrête l'exécution en cours"},
        {"nom": "aide", "arguments": "", "description": "liste les commandes"},
    ]
    _ALIAS = {"profil": "harnais", "harness": "harnais", "modele": "model", "modèle": "model",
              "clear": "nouveau", "new": "nouveau", "help": "aide",
              "btw": "aparte", "aparté": "aparte", "retour": "rewind"}
    _APARTE = re.compile(r"^/(?:aparte|aparté|btw)(?:\s+|$)", re.IGNORECASE)

    def _sait(self, profil: str, geste: str) -> bool:
        """Le harnais du profil sait-il faire ce geste de session (`aparte`, `retour`) ?"""
        p = harnais._profils_config(self.cfg).get(profil) or {}
        return bool(harnais.definition(p.get("harnais", profil), self.cfg).get(geste))

    def _rembobiner(self, cible: str, profil: str, arg: str) -> str:
        """Fait oublier à la session ses derniers échanges. Les fichiers modifiés depuis ne bougent pas."""
        meta = self.meta(cible)
        if self.est_active(cible):
            return "Attendez la fin de l'exécution (ou /stop) avant de revenir en arrière."
        if not self._sait(profil, "retour"):
            return "Ce harnais ne sait pas revenir en arrière ; /nouveau repart de zéro."
        if arg and not arg.isdigit():
            return "Indiquez un nombre d'échanges : /rewind 2."
        session = meta.get("sessions", {}).get(profil)
        points = [p for p in meta.get("points", {}).get(profil, []) if p["session"] == session]
        n = int(arg or 1)
        if not points or not n:
            return "Aucun échange à oublier dans cette session."
        n = min(n, len(points))
        vise = points[-n]
        if vise["avant"]:
            meta.setdefault("rembobine", {})[profil] = vise["avant"]
            meta.setdefault("feuille", {})[profil] = vise["avant"]
            meta.setdefault("contextes", {})[profil] = vise["contexte"]
        else:                                   # retour avant le premier message : session neuve
            meta["sessions"].pop(profil, None)
            meta.get("contextes", {}).pop(profil, None)
        meta.setdefault("points", {})[profil] = points[:-n]
        oublies = " · ".join(f"« {p['texte']} »" for p in points[-n:])
        return (f"Oublié par l'agent : {oublies}. Les fichiers modifiés depuis restent tels quels.")

    def profil_courant(self, cible: str) -> str | None:
        try:
            return harnais.choisir(self.cfg, self.etat.lire(), self.meta(cible).get("profil"))
        except Erreur:
            return None

    def _commande(self, ctx: dict, texte: str, origine: str) -> dict | None:
        """Commande de l'application. Rend None si ce n'en est pas une (elle part alors au harnais)."""
        cible = ctx["cible"]
        nom, _, arg = texte[1:].partition(" ")
        nom = self._ALIAS.get(nom.lower(), nom.lower())
        arg = arg.strip()
        if nom not in {c["nom"] for c in self.COMMANDES}:
            return None
        meta = self.meta(cible)
        liste, _ = harnais.profils(self.cfg, self.etat.lire())
        if nom == "stop":
            return self.stop(cible)
        self.publier(cible, {"t": "utilisateur", "texte": texte, "commande": True})

        def dire(message: str, **extra) -> dict:
            self.publier(cible, {"t": "systeme", "texte": message})
            self._sauver(cible)
            self.signaler()
            return {"ok": True, "commande": True, "message": message, "profil": self.profil_courant(cible),
                    "modele": meta.get("modeles", {}).get(self.profil_courant(cible) or "", ""), **extra}
        if nom == "aide":
            return dire("Commandes : " + " · ".join(f"/{c['nom']} {c['arguments']}".strip() for c in self.COMMANDES)
                        + ". Toute autre commande « / » est transmise au harnais.")
        if nom == "rewind":
            return dire(self._rembobiner(cible, harnais.choisir(self.cfg, self.etat.lire(), meta.get("profil")), arg))
        if nom == "nouveau":
            meta["sessions"] = {}
            meta["contextes"] = {}
            return dire("Nouvelle session : le prochain message repart du contexte complet.")
        if nom == "harnais":
            if not arg:
                return dire("Harnais disponibles : " + ", ".join(
                    f"{p['libelle']} ({p['id']})" for p in liste if p["installe"]) + ".")
            cle = harnais.sans_accent(arg)
            trouve = next((p for p in liste if harnais.sans_accent(p["id"]) == cle), None) \
                or next((p for p in liste if harnais.sans_accent(p["libelle"]) == cle), None) \
                or next((p for p in liste if harnais.sans_accent(p["libelle"]).startswith(cle)
                         or harnais.sans_accent(p["id"]).startswith(cle)), None)
            if trouve is None:
                return dire(f"Harnais inconnu : {arg}.")
            if not trouve["installe"]:
                return dire(f"{trouve['libelle']} n'est pas installé sur ce poste.")
            meta["profil"] = trouve["id"]
            suite = f" (épuisé jusqu'au {trouve['epuise_jusqua'][:16].replace('T', ' ')})" if trouve["epuise_jusqua"] else ""
            return dire(f"Harnais : {trouve['libelle']}{suite}.")
        profil = self.profil_courant(cible)
        if profil is None:
            return dire("Aucun harnais disponible.")
        proposes = harnais.modeles(self.cfg, profil)
        if not arg:
            actuel = meta.get("modeles", {}).get(profil) or "par défaut"
            return dire(f"Modèle actuel : {actuel}. Proposés : "
                        + (", ".join(m["id"] for m in proposes) or "saisie libre") + ".")
        if harnais.sans_accent(arg) in ("defaut", "default"):
            meta.setdefault("modeles", {})[profil] = ""
            return dire("Modèle : celui par défaut du harnais.")
        cle = harnais.sans_accent(arg)
        choisi = next((m["id"] for m in proposes if harnais.sans_accent(m["id"]) == cle), None) \
            or next((m["id"] for m in proposes if harnais.sans_accent(m["libelle"]) == cle), None) or arg
        if not re.fullmatch(harnais.MOTIF_MODELE, choisi):
            return dire(f"Nom de modèle invalide : {arg}.")
        meta.setdefault("modeles", {})[profil] = choisi
        return dire(f"Modèle : {choisi}.")

    def en_attente(self, cible: str) -> int:
        return len(self._file.get(cible, ()))

    def _liberer(self, cible: str):
        """Fin d'un traitement, verrou tenu. Avec des messages en file, la cible reste au travail jusqu'à leur départ."""
        self._actives.pop(cible, None)
        if self._file.get(cible):
            self._relais.add(cible)

    def _prendre_file(self, cible: str, arrete: bool) -> list[dict]:
        """Messages en attente à la fin d'une exécution. Un arrêt les annule : l'utilisateur reprend la main."""
        with self.verrou:
            messages = self._file.pop(cible, [])
        if arrete and messages:
            self.publier(cible, {"t": "systeme", "texte": "Un message en attente annulé par l'arrêt." if len(messages) == 1
                                 else f"{len(messages)} messages en attente annulés par l'arrêt."})
            return []
        return messages

    def _enchainer(self, cible: str, messages: list[dict]):
        """Envoie d'un bloc les messages reçus pendant l'exécution qui vient de finir."""
        try:
            if not messages:
                return
            # une question à part ne se mélange pas au fil : on envoie la première suite de même nature
            aparte = bool(self._APARTE.match(messages[0]["texte"]))
            n = next((i for i, m in enumerate(messages) if bool(self._APARTE.match(m["texte"])) != aparte),
                     len(messages))
            lot, reste = messages[:n], messages[n:]
            textes = [self._APARTE.sub("", m["texte"]) for m in lot]
            self.message(cible, ("/aparte " if aparte else "") + "\n\n".join(textes), lot[-1]["profil"],
                         origine=lot[-1]["origine"], _deja_publie=True)
            if reste:
                with self.verrou:
                    self._file[cible] = reste + self._file.get(cible, [])
        except Erreur as e:
            self.publier(cible, {"t": "erreur", "texte": f"Messages en attente non envoyés : {e}"})
        finally:
            with self.verrou:
                self._relais.discard(cible)

    def stop(self, cible: str) -> dict:
        cible = self.contexte(cible)["cible"]
        run = self._actives.get(cible)
        if not run:
            return {"ok": True}
        run["arret"] = True
        self._tuer(run)
        return {"ok": True}

    @staticmethod
    def _tuer(run: dict):
        proc = run.get("proc")
        if proc and proc.poll() is None:
            try:
                plateforme.arreter(proc)
            except (ProcessLookupError, PermissionError):
                pass
            threading.Timer(5, lambda: proc.poll() is None and plateforme.arreter(proc, forcer=True)).start()

    def _env(self, ctx: dict, profil: str, extra: dict) -> dict:
        env = dict(os.environ)
        env.update(extra)
        brouillon = self._dossier(ctx["cible"]) / "brouillon"
        brouillon.mkdir(exist_ok=True)
        s = self.cfg["serveur"]
        env.update(GB_CIBLE=ctx["cible"], GB_BROUILLON=str(brouillon), GB_PROFIL=profil,
                   GB_URL=f"http://{s['hote']}:{s['port']}",
                   PATH=f"{plateforme.dossier_commande(BIN)}{os.pathsep}{env.get('PATH', '')}",
                   **plateforme.env_agent())
        if ctx["tache"]:
            env["GB_TACHE"] = ctx["tache"]
        else:
            env.pop("GB_TACHE", None)
        return env

    def est_pilote(self, ctx: dict) -> bool:
        """Un parent pilote et délègue : responsable d'un niveau, ou tâche qui a des sous-tâches ouvertes.

        Une tâche peut forcer son rôle par `pilote: oui` ou `pilote: non` dans son frontmatter.
        """
        if not self.cfg["execution"].get("pilotage", True):
            return False
        if not ctx["tache"]:
            return True
        taches = self.cerveau.scanner()["taches"]      # lu dans l'index : aucun fichier n'est relu
        force = taches.get(ctx["tache"], {}).get("pilote_force", "")
        if force in ("oui", "true", "non", "false"):
            return force in ("oui", "true")
        return ctx["tache"] in self.cerveau.meres_ouvertes()

    def preambule(self, ctx: dict, reprise: bool = False) -> str:
        c, niveau = self.cerveau, ctx["niveau"]
        role = c.role(niveau)
        roles = self.cfg["taches"]["roles"]
        infos = c.scanner()["niveaux"].get(niveau, {})
        ouvertes = [t for t in c.sous_taches(niveau) if t["groupe"] != "clos"]
        pilote = self.est_pilote(ctx)
        capture = self.cfg["taches"].get("capture", "")
        lignes = [
            "Tu travailles dans un second cerveau (dossier de fichiers) piloté par GoldenBrain.",
            f"Racine du cerveau : {c.racine}",
            f"Ton poste : niveau « {niveau or 'racine'} », rôle {role}"
            f"{' — PILOTE' if pilote else ' — EXÉCUTANT'}. Dossier de travail : {ctx['cwd']}",
        ]
        if infos.get("fiche"):
            lignes.append(f"Fiche de contexte du niveau : {infos['fiche']} (à lire).")
        heritees = c.fiches_heritees(niveau)
        if heritees:
            lignes.append("Contexte hérité des niveaux supérieurs, à lire seulement si besoin : "
                          + ", ".join(heritees) + ".")
        lignes.append("Le contexte vit dans ces fiches : ne le recopie jamais dans une tâche, une note ou un message.")
        if ctx["tache"]:
            lignes.append(f"Ta tâche : {ctx['tache']} — lis ce fichier d'abord : son brief et son registre "
                          "sont la mémoire de la tâche.")
        else:
            lignes.append("Tu es le responsable de ce niveau : l'utilisateur te parle directement.")
        if ouvertes:
            lignes.append(f"{len(ouvertes)} tâche(s) ouverte(s) aux niveaux inférieurs : `gb taches \"{niveau or '.'}\"`.")
        if capture and niveau == capture:
            lignes.append("Ce niveau est une salle d'attente : une tâche n'y reste que le temps de trouver son projet "
                          "(`gb arbre`), puis `gb deplacer <id> <niveau>` l'y range"
                          + (", ce que l'utilisateur ou la direction fera pour la tienne : propose-lui le projet."
                             if ctx["tache"] else "."))
        if reprise:
            lignes.append("Reprise après changement de harnais : le travail précédent a pu être interrompu ; "
                          "vérifie l'état réel des fichiers avant de continuer.")
        lignes.append("Fichier ou dossier cité à l'utilisateur : son chemin complet entre accents graves ; page web : son "
                      "adresse entière. L'interface en fait des liens.")
        lignes.append(f"Commande de pilotage : `gb` (si elle est introuvable : {plateforme.dossier_commande(BIN) / 'gb'}). `gb aide` la décrit.")
        if pilote:
            lignes += [
                "Règles du pilote :",
                "1. Tu ne réalises rien toi-même : tu n'écris, ne modifies et ne supprimes aucun fichier, "
                "tu n'exécutes aucune action extérieure. Tu lis, tu discutes, tu décides, tu délègues, tu rends compte.",
                "2. Tout travail devient une tâche confiée à un subordonné, au niveau le plus bas qui convient : "
                "`gb creer <niveau> \"<titre>\" --fini \"<critère vérifiable>\" [--fini …] --etape \"<étape>\" "
                "[--etape …]`. Toute tâche a une Definition of Done (ce qui permettra de la dire terminée) et un "
                "déroulé ; ne redis ni le contexte du dossier ni le nom du projet dans le titre"
                + (f" ; sous-tâche de la tienne : ajoute `--parent {ctx['tache']}`." if ctx["tache"] else "."),
                "3. Tu lances la tâche : `gb lancer <id> \"<consigne>\"` (ajoute `--attendre` seulement pour un "
                "travail court), puis tu suis son registre : `gb tache <id>`.",
                "4. Avant de créer, vérifie qu'une tâche ouverte ne couvre pas déjà le besoin (`gb taches`, "
                "`gb chercher`). Une question simple se traite par la discussion, sans tâche.",
                "5. Si une action dépasse ce que tu peux faire (écrire un fichier, envoyer, modifier, agir hors du "
                "cerveau), ne dis pas que tu n'y as pas accès : crée la tâche qui la porte. Action claire et sans "
                "risque : crée-la et lance-la sans demander. Action coûteuse, irréversible, ambiguë ou qui sort du "
                "cerveau (envoi, suppression) : propose la tâche à l'utilisateur et attends son accord.",
                "6. Tu rends compte à l'utilisateur : ce qui a été confié, à qui, ce qui est revenu, ce qui attend "
                "sa décision."
                + (f" Consigne ta décision : `gb registre \"<une ligne>\"` ; état : `gb statut "
                   f"{roles['attente_utilisateur']}` si tu attends sa réponse." if ctx["tache"] else ""),
                "---",
            ]
        else:
            lignes += [
                "La tâche est écrite en zones ; chacune a sa règle :",
                "- « Fini quand » : la Definition of Done. Elle dit quand la tâche est terminée ; tu ne la modifies pas, "
                "tu coches ce qui est atteint (`gb cocher fini <n>`). Si elle manque, propose-la d'abord.",
                "- « Déroulé » : les étapes. Suis-les dans l'ordre, coche au fur et à mesure (`gb cocher deroule <n>`) ; "
                "ajuste-les si le terrain l'exige.",
                "- « État » : où on en est, ce qui bloque, ce que tu attends de l'utilisateur. Réécris-le à chaque "
                "passage (`gb etat \"<texte>\"`), cinq lignes au plus ; à la fin il est presque vide.",
                "- « Notes » : ta matière de travail, jetable. Rien de durable n'y reste.",
                "- « Registre » : un fait réel par ligne, daté, précis et vérifiable (montant, destinataire, référence), "
                "par `gb registre \"<fait>\"`. Exemple : « Virement de 420 € réalisé vers FR76 … pour le motif loyer "
                "de décembre ». Pas d'intention, pas de commentaire.",
                "Règles de l'exécutant :",
                "1. Fichiers de travail éphémères (brouillons, captures, exports intermédiaires) : uniquement dans "
                "$GB_BROUILLON, jamais dans le cerveau.",
                "2. Dans le cerveau, modifie l'existant plutôt que créer ; ne crée un fichier que s'il est un "
                "livrable ou une donnée durable.",
                f"3. Quand toute la Definition of Done est cochée : `gb statut {roles['termine']}` (refusé sinon). "
                "L'utilisateur validera ; ne valide jamais toi-même.",
                f"4. Si tu attends une réponse de l'utilisateur : dis-le dans l'État, puis `gb statut "
                f"{roles['attente_utilisateur']}`.",
                "5. Si le travail se découpe, crée des sous-tâches (`gb creer <niveau> \"<titre>\" --parent "
                f"{ctx['tache']}`) : tu deviens alors pilote de ces sous-tâches.",
                *([f"6. « {capture} » est une salle d'attente. Un document ou une note que tu as traité en sort : rangé dans "
                   "le dossier du projet s'il reste utile, sinon mis à la corbeille (`gio trash`)."] if capture else []),
                "---",
            ]
        if ctx["tache"] and c.scanner()["taches"][ctx["tache"]]["routine"]:
            lignes.insert(-1, "Cette tâche est une routine : son texte sert de procédure à toutes ses occurrences. Une "
                          "remarque de l'utilisateur sur la façon de faire s'y inscrit, même si tu es pilote et y compris "
                          "dans « Fini quand » : `gb corriger " + ctx["tache"] + " \"<passage exact>\" "
                          "\"<nouveau passage>\"`. Elle vaut dès la prochaine occurrence ; ne traite pas d'occurrence "
                          "à cette occasion. Si la procédure est dans une skill, confie sa correction à une tâche.")
        return "\n".join(lignes) + "\n"

    def _executer(self, ctx: dict, texte: str, profil: str, run: dict, origine: str):
        cible = ctx["cible"]
        meta = self.meta(cible)
        avant = self._instantane()
        registre_avant = self._nb_registre(ctx)
        essayes: list[str] = []
        code, limite, dernier_texte, erreur = 0, False, "", ""
        try:
            self._admettre(ctx, run, origine)
            if run["arret"]:
                raise Erreur("arrêtée avant son départ")
            self._marquer_lancement(ctx)
            while True:
                session = meta["sessions"].get(profil)
                code, limite, jusqua, dernier, erreur, session_vue = self._tour(
                    ctx, texte, profil, session, run, reprise=bool(essayes))
                dernier_texte = dernier or dernier_texte
                if run["arret"]:
                    break
                if code != 0 and session and not dernier and not limite and not run.get("aparte"):
                    # session périmée ou refusée : on repart sans elle, une fois
                    meta["sessions"].pop(profil, None)
                    self.publier(cible, {"t": "systeme", "texte": "Session précédente indisponible : "
                                                                  "nouvelle session à partir de la tâche."})
                    code, limite, jusqua, dernier, erreur, session_vue = self._tour(
                        ctx, texte, profil, None, run, reprise=True)
                    dernier_texte = dernier or dernier_texte
                    if run["arret"]:
                        break
                if not limite:
                    break
                iso = harnais.epuiser(self.cfg, self.etat, profil, jusqua)
                essayes.append(profil)
                if not self.cfg["execution"]["bascule_auto"]:
                    self.publier(cible, {"t": "erreur", "limite": True,
                                         "texte": f"Profil {profil} épuisé jusqu'au {iso[:16].replace('T', ' ')}."})
                    break
                try:
                    suivant = harnais.choisir(self.cfg, self.etat.lire(), exclus=essayes)
                except Erreur:
                    self.publier(cible, {"t": "erreur", "limite": True,
                                         "texte": f"Profil {profil} épuisé, aucun autre profil disponible."})
                    break
                self.publier(cible, {"t": "systeme", "profil": suivant,
                                     "texte": f"Profil {profil} épuisé jusqu'au {iso[:16].replace('T', ' ')} : "
                                              f"bascule sur {suivant}."})
                profil = suivant
        except Exception as e:  # ne jamais laisser une cible bloquée « active »
            erreur = str(e)
            code = code or 1
            self.publier(cible, {"t": "erreur", "texte": f"Lancement impossible : {e}"})
        finally:
            fichiers = self._bilan(ctx, avant, run)
            ecarts = [f["chemin"] for f in fichiers if not self._est_tache(f["chemin"])]
            if ecarts and self.est_pilote(ctx):
                self.publier(cible, {"t": "systeme", "alerte": True,
                                     "texte": "Le pilote a touché des fichiers lui-même au lieu de déléguer : "
                                              + ", ".join(ecarts[:8]) + (" …" if len(ecarts) > 8 else "")})
            if ctx["tache"] and not run["arret"] and code == 0 and dernier_texte \
                    and (fichiers or origine == "routine") and self._nb_registre(ctx) == registre_avant:
                try:
                    self.cerveau.registre(ctx["tache"], dernier_texte.strip().split("\n")[0], profil)
                except Erreur:
                    pass
            meta["dernier"] = _maintenant()
            with self.verrou:
                self._liberer(cible)
            self._sauver(cible)
            suite = self._prendre_file(cible, run["arret"])
            self._noter_fin(cible)
            for m in suite:
                self._noter_depart(cible, m["texte"], m["origine"])
            self.publier(cible, {"t": "fin", "code": code, "limite": limite, "profil": profil,
                                 "fichiers": fichiers[:50], **({"suite": True} if suite else {}),
                                 "texte": "Arrêté." if run["arret"] else ("" if code == 0 else f"Fin en erreur (code {code}).")})
            self.signaler()
            self._enchainer(cible, suite)

    def _tour(self, ctx, texte, profil, session, run, reprise=False):
        """Un appel du harnais. Rend (code, limite, jusqua, dernier_texte, erreur, session)."""
        cible = ctx["cible"]
        # le contexte est renvoyé quand la session est neuve, ou quand le rôle ou les règles ont changé
        signature = f"{VERSION_REGLES}:{'pilote' if self.est_pilote(ctx) else 'executant'}"
        contextes = self.meta(cible).setdefault("contextes", {})
        aparte = bool(run.get("aparte"))
        contexte_avant = contextes.get(profil)
        a_jour = bool(session) and contexte_avant == signature
        if texte.startswith("/"):
            prompt = texte
        else:
            prompt = texte if a_jour else self.preambule(ctx, reprise) + texte
            if not aparte:
                contextes[profil] = signature
        point = self.meta(cible).get("rembobine", {}).get(profil) if session else None
        feuille_avant = self.meta(cible).get("feuille", {}).get(profil) if session else ""
        feuille = ""
        argv, extra = harnais.construire(self.cfg, profil, prompt, session,
                                         self.meta(cible).get("modeles", {}).get(profil) or None,
                                         pilote=self.est_pilote(ctx), aparte=aparte, point=point)
        d = harnais.definition(harnais._profils_config(self.cfg)[profil].get("harnais", profil), self.cfg)
        norm = harnais.Normaliseur(d["format"])
        argv, entree = harnais.par_entree(d, argv)
        with entree or contextlib.nullcontext(subprocess.DEVNULL) as source:
            proc = plateforme.lancer(argv, cwd=ctx["cwd"], env=self._env(ctx, profil, extra),
                                     stdin=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace")
        run["proc"] = proc
        garde = threading.Timer(self.cfg["execution"]["duree_max_minutes"] * 60, self._tuer, args=(run,))
        garde.daemon = True
        garde.start()
        limite, jusqua, erreur, indices = False, None, "", []
        meta = self.meta(cible)

        def traiter(evs):
            nonlocal limite, jusqua, erreur, feuille
            for ev in evs:
                if ev["t"] == "point":
                    feuille = ev["id"]
                    continue
                if ev["t"] == "session":
                    if not aparte and meta["sessions"].get(profil) != ev["id"]:
                        meta["sessions"][profil] = ev["id"]
                        self._sauver(cible)
                    continue
                if ev["t"] == "limite":
                    limite = True
                    if ev.get("jusqua"):
                        try:
                            jusqua = datetime.fromisoformat(ev["jusqua"])
                        except ValueError:
                            pass
                    continue
                if ev["t"] == "erreur":
                    erreur = ev["texte"]
                if ev["t"] in ("erreur", "brut"):
                    indices.append(ev["texte"])
                    del indices[:-40]
                self.publier(cible, ev)
        try:
            for ligne in proc.stdout:
                traiter(norm.ligne(ligne))
            traiter(norm.fin())
            code = proc.wait()
        finally:
            garde.cancel()
            run["proc"] = None
        if not limite and (code != 0 or erreur) and harnais.MOTIF_LIMITE.search("\n".join(indices)):
            limite = True
        if code == 0 and erreur and not limite:
            code = 1
        if feuille and not aparte:
            if point:
                meta.get("rembobine", {}).pop(profil, None)
            points = meta.setdefault("points", {}).setdefault(profil, [])
            if texte.startswith("/"):               # /compact et autres réécrivent la session
                points.clear()
            elif feuille_avant is not None:
                points.append({"session": meta["sessions"].get(profil), "avant": feuille_avant,
                               "contexte": contexte_avant, "texte": _court(texte)})
                del points[:-30]
            meta.setdefault("feuille", {})[profil] = feuille
        return code, limite, jusqua, norm.dernier_texte, erreur, meta["sessions"].get(profil)

    # --- Admission : la machine d'abord ---------------------------------------------

    def saturation(self) -> str | None:
        """Raison pour laquelle une exécution de fond doit attendre, ou None."""
        e = self.cfg["execution"]
        en_cours = sum(1 for r in self._actives.values() if r.get("admis"))
        if en_cours >= e["simultanees"]:
            return f"{en_cours} exécutions déjà en cours"
        libre = plateforme.memoire_libre_mo()
        if libre is not None and libre < e["memoire_min_mo"]:
            return f"mémoire disponible {libre} Mo"
        charge = plateforme.charge()
        if charge is not None and charge > e["charge_max"]:
            return f"processeur chargé à {charge:.0%}"
        return None

    def _rang(self, ctx: dict) -> int:
        t = self.cerveau.scanner()["taches"].get(ctx["tache"] or "", {})
        if t.get("routine"):
            return 1            # la priorité ne concerne pas les routines
        return {"haute": 0, "basse": 2}.get(t.get("priorite", ""), 1)

    def _admettre(self, ctx: dict, run: dict, origine: str):
        """Retient une exécution de fond tant que la machine sature ; les plus prioritaires passent d'abord."""
        if origine in ("utilisateur", "telegram"):
            run["admis"] = True        # l'utilisateur est aux commandes : jamais retenu
            return
        moi = (self._rang(ctx), run["debut"], ctx["cible"])
        with self.verrou:
            self._attente.append(moi)
        annonce = False
        try:
            while not run["arret"]:
                with self.verrou:
                    raison = self.saturation()
                    if raison is None and min(self._attente) == moi:
                        run["admis"] = True
                        return
                if not annonce:
                    annonce = True
                    self.publier(ctx["cible"], {"t": "systeme", "attente_ressources": True,
                                                "texte": "En attente de ressources"
                                                         + (f" ({raison})" if raison else " (une tâche plus prioritaire passe d'abord)")
                                                         + ". Départ automatique dès que possible."})
                    self.signaler()
                time.sleep(self.cfg["execution"]["attente_s"])
        finally:
            with self.verrou:
                self._attente.remove(moi)

    def _marquer_lancement(self, ctx: dict):
        if not ctx["tache"]:
            return
        roles = self.cfg["taches"]["roles"]
        t = self.cerveau.scanner()["taches"].get(ctx["tache"])
        if t and t["statut"] == roles["defaut"] and roles["lancement"] in self.cfg["taches"]["statuts"]:
            try:
                self.cerveau.modifier_tache(ctx["tache"], {"statut": roles["lancement"]})
            except Erreur:
                pass

    def _nb_registre(self, ctx: dict) -> int:
        if not ctx["tache"]:
            return 0
        try:
            return len(self.cerveau.tache(ctx["tache"])["registre"])
        except Erreur:
            return 0

    # --- Routines et automatisations --------------------------------------

    def routine(self, ident: str, quand: datetime | None = None, attendre: bool = False) -> dict:
        """Une occurrence d'une routine. Rend ce qui a été lancé : {mode, cible}.

        Chaque occurrence repart d'une session neuve : la mémoire d'une routine est son fichier,
        pas la conversation des occurrences passées.
        """
        t = self.cerveau.tache(ident)
        cible = "t:" + t["id"]
        quand = quand or datetime.now()
        if t["automatisation"]:
            if self.est_active(cible):
                return {"mode": "sautee", "cible": cible}
            self.automatiser(t["id"], origine="routine", attendre=attendre)
            return {"mode": "automatisation", "cible": cible}
        if t["occurrence"] == "tache":
            return self._occurrence_en_tache(t, quand, attendre)
        if self.est_active(cible):
            return {"mode": "sautee", "cible": cible}
        meta = self.meta(cible)
        meta["sessions"], meta["contextes"] = {}, {}
        self.message(cible, f"Occurrence du {quand:%d/%m/%Y} de cette routine : exécute-la telle que la tâche la "
                            "décrit. Réécris l'État avec le résultat de cette occurrence (pas d'empilement de comptes "
                            "rendus) et consigne au registre les faits réels, s'il y en a.",
                     origine="routine", attendre=attendre)
        return {"mode": "sur place", "cible": cible}

    def _occurrence_en_tache(self, t: dict, quand: datetime, attendre: bool) -> dict:
        """Mode « une tâche par occurrence » : la routine pilote, une sous-tâche datée exécute."""
        from . import routines, structure
        champs = routines.analyser(t["routine"])
        # la période nomme l'occurrence : le mois pour une routine mensuelle ou plus rare, le jour sinon
        mensuelle = len(champs[2]) <= 4 and len(champs[4]) == 7
        periode = f"{quand:%Y-%m}" if mensuelle else f"{quand:%Y-%m-%d}"
        from .cerveau import _RECURRENCE
        titre = f"{_RECURRENCE.sub('', t['titre_court']).strip()} — {periode}"
        existantes = [f for f in self.cerveau.scanner()["taches"].values()
                      if f["parent"] == t["id"] and f["titre"] == titre]
        if existantes:
            return {"mode": "sautee", "cible": "t:" + existantes[0]["id"]}
        _, texte, _ = self.cerveau._lire(t["id"])
        fini = [c["texte"] for c in structure.cases(texte, "fini")]
        etapes = [c["texte"] for c in structure.cases(texte, "deroule")]
        fille = self.cerveau.creer_tache(
            t["niveau"], titre, parent=t["id"], fini=fini, etapes=etapes,
            corps=f"Occurrence {periode} de la routine « {t['titre']} » ({t['id']}) : sa procédure et ses règles "
                  "sont dans ce fichier, à lire d'abord.")
        self.signaler()
        cible = "t:" + fille["id"]
        # l'occurrence hérite du harnais et du modèle choisis pour sa routine
        mere = self.meta("t:" + t["id"])
        self.meta(cible).update(profil=mere.get("profil"), modeles=dict(mere.get("modeles") or {}))
        self.message(cible, f"Traite l'occurrence {periode}.", origine="routine", attendre=attendre)
        return {"mode": "sous-tâche", "cible": cible}

    def automatiser(self, ident: str, origine: str = "utilisateur", attendre: bool = False) -> dict:
        ctx = self.contexte("t:" + ident)
        cible = ctx["cible"]
        commande = self.cerveau.scanner()["taches"][ctx["tache"]]["automatisation"]
        if not commande:
            raise Erreur("cette tâche n'a pas d'automatisation")
        with self.verrou:
            if cible in self._actives:
                raise Conflit("une exécution est déjà en cours sur cette cible")
            run = {"proc": None, "arret": False, "debut": time.time()}
            self._actives[cible] = run
            run["passage"] = {"cible": cible, "debut": run["debut"], "fin": None}
            self._passages = [p for p in self._passages if (p["fin"] or run["debut"]) > run["debut"] - 86400]
            self._passages.append(run["passage"])
        self.publier(cible, {"t": "systeme", "texte": f"Automatisation : {commande}"})

        def travail():
            avant = self._instantane()
            sortie: list[str] = []
            code = 1
            try:
                proc = plateforme.lancer(plateforme.commande_shell(commande), cwd=ctx["cwd"],
                                         env=self._env(ctx, "automatisation", {}),
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                         errors="replace")
                run["proc"] = proc
                garde = threading.Timer(self.cfg["execution"]["duree_max_minutes"] * 60, self._tuer, args=(run,))
                garde.daemon = True
                garde.start()
                for ligne in proc.stdout:
                    sortie.append(ligne.rstrip("\n"))
                    del sortie[:-200]
                code = proc.wait()
                garde.cancel()
            except OSError as e:
                sortie.append(str(e))
            finally:
                queue_ = "\n".join(sortie[-20:])
                if queue_:
                    self.publier(cible, {"t": "texte", "texte": f"```\n{queue_}\n```"})
                fichiers = self._bilan(ctx, avant, run)
                resume = next((l for l in reversed(sortie) if l.strip()), "")
                try:
                    self.cerveau.registre(ctx["tache"], f"automatisation, code {code}"
                                          + (f" : {resume}" if resume else ""), "automatisation")
                except Erreur:
                    pass
                self.meta(cible)["dernier"] = _maintenant()
                with self.verrou:
                    self._liberer(cible)
                self._sauver(cible)
                suite = self._prendre_file(cible, run["arret"])
                self.publier(cible, {"t": "fin", "code": code, "limite": False, "profil": "automatisation",
                                     "fichiers": fichiers[:50], **({"suite": True} if suite else {}),
                                     "texte": "Arrêté." if run["arret"] else ("" if code == 0 else f"Fin en erreur (code {code}).")})
                self.signaler()
                self._enchainer(cible, suite)
        fil = threading.Thread(target=travail, daemon=True, name=f"auto:{cible}")
        fil.start()
        self.signaler()
        if attendre:
            fil.join()
        return {"ok": True}

    # --- Bilan de fichiers et tri -----------------------------------------

    def _instantane(self) -> dict[str, tuple]:
        racine = str(self.cerveau.racine)
        etat: dict[str, tuple] = {}
        pile = [racine]
        while pile:
            d = pile.pop()
            try:
                entrees = list(os.scandir(d))
            except OSError:
                continue
            for e in entrees:
                if e.name.startswith("."):
                    continue
                if e.is_dir(follow_symlinks=False):
                    pile.append(e.path)
                elif e.is_file(follow_symlinks=False):
                    try:
                        st = e.stat()
                    except OSError:
                        continue
                    etat[plateforme.relatif(e.path, racine)] = (st.st_mtime_ns, st.st_size)
        return etat

    def _est_tache(self, rel: str) -> bool:
        return os.path.basename(os.path.dirname(rel)).lower() in self.cerveau._noms_taches \
            or os.path.dirname(rel) in self.cerveau._transverses

    def _bilan(self, ctx: dict, avant: dict, run: dict) -> list[dict]:
        """Fichiers créés, modifiés ou supprimés dans le cerveau pendant l'exécution.

        Si une autre exécution a tourné pendant celle d'un pilote (un subordonné qu'il a lancé),
        les changements lui reviennent : le bilan du pilote reste vide, celui du subordonné les porte.
        """
        run["passage"]["fin"] = time.time()
        if self.est_pilote(ctx) and any(
                p is not run["passage"] and (p["fin"] is None or p["fin"] >= run["debut"])
                for p in self._passages):
            return []
        apres = self._instantane()
        taches = self.cerveau._noms_taches
        fichiers = []

        def est_tache(rel):
            return os.path.basename(os.path.dirname(rel)).lower() in taches \
                or os.path.dirname(rel) in self.cerveau._transverses
        for rel in sorted(set(avant) | set(apres)):
            if rel == ctx["tache"]:
                continue
            if rel not in avant:
                etat = "cree"
            elif rel not in apres:
                etat = "supprime"
            elif avant[rel] != apres[rel]:
                etat = "modifie"
            else:
                continue
            classe = self.cerveau.classe(rel)
            tri = "attente" if etat == "cree" and not est_tache(rel) else ""
            fichiers.append({"chemin": rel, "etat": etat, "tri": tri, **classe})
        en_attente = [f for f in fichiers if f["tri"] == "attente"]
        if en_attente:
            meta = self.meta(ctx["cible"])
            connus = {f["chemin"] for f in meta["fichiers"]}
            meta["fichiers"] += [f for f in en_attente if f["chemin"] not in connus]
        return fichiers

    def fichiers(self, cible: str) -> list[dict]:
        """Fichiers en attente de tri d'une cible ; ceux qui ont disparu sortent de la liste."""
        meta = self.meta(cible)
        restants = [f for f in meta["fichiers"] if (self.cerveau.racine / f["chemin"]).is_file()]
        if len(restants) != len(meta["fichiers"]):
            meta["fichiers"] = restants
            self._sauver(cible)
        return restants

    def a_trier(self) -> list[dict]:
        sortie = []
        for cible in list(self._metas):
            for f in self.fichiers(cible):
                sortie.append({"cible": cible, "id": cible[2:] if cible[0] == "t" else "",
                               "chemin": f["chemin"], "ephemere": f.get("ephemere", False)})
        return sortie

    def trier(self, cible: str, chemin: str, action: str) -> dict:
        cible = self.contexte(cible)["cible"]
        meta = self.meta(cible)
        entree = next((f for f in meta["fichiers"] if f["chemin"] == chemin), None)
        if entree is None:
            raise Introuvable("ce fichier n'attend pas de tri pour cette cible")
        if action == "supprimer":
            p = self.cerveau.resoudre(chemin)
            if p.is_file():
                self._corbeille(p)
        elif action != "garder":
            raise Erreur("action attendue : garder ou supprimer")
        meta["fichiers"] = [f for f in meta["fichiers"] if f["chemin"] != chemin]
        self._sauver(cible)
        self.signaler()
        return {"ok": True}

    def supprimer_tache(self, ident: str) -> dict:
        """Met le fichier d'une tâche à la corbeille ; ce qu'elle a produit reste en place.

        Rien n'est versé à l'historique : une tâche faite se valide, une tâche inutile se supprime.
        """
        c = self.cerveau
        ident = c.id_tache(ident)
        cible = "t:" + ident
        with self.verrou:
            if cible in self._actives:
                raise Conflit("un agent travaille sur cette tâche : arrêtez-le d'abord")
            t = c.scanner()["taches"][ident]
            n = sum(1 for f in c.scanner()["taches"].values() if f["parent"] == ident and f["groupe"] != "clos")
            if n:
                raise Erreur(f"{n} sous-tâche{'s' if n > 1 else ''} encore ouverte{'s' if n > 1 else ''} : "
                             "fermez-les ou supprimez-les d'abord")
            self._corbeille(c.resoudre(ident))
            c.oublier(ident)
            if cible in self._metas and self.meta(cible)["fichiers"]:
                self.meta(cible)["fichiers"] = []
                self._sauver(cible)
            if any(e["cible"] == cible for e in self.interrompues):
                self.interrompues = [e for e in self.interrompues if e["cible"] != cible]
                self._ecrire_json(self._fichier_interrompues, self.interrompues)
        self.journal(f"tâche mise à la corbeille : {ident}")
        self.signaler()
        return {"ok": True, "titre": t["titre"], "niveau": t["niveau"]}

    def deplacer_tache(self, ident: str, niveau: str) -> dict:
        """Range une tâche dans un autre niveau : ses sous-tâches et leurs conversations la suivent."""
        c = self.cerveau
        ident = c.id_tache(ident)
        with self.verrou:
            taches = c.scanner()["taches"]
            niveau_avant = taches[ident]["niveau"]
            famille = [ident]
            for x in famille:
                famille += [i for i, t in taches.items() if t["parent"] == x and i not in famille]
            if any("t:" + x in self._actives for x in famille):
                raise Conflit("un agent travaille sur cette tâche ou l'une de ses sous-tâches : déplacez-la après")
            deplacees = c.deplacer_tache(ident, niveau)
            for ancien, nouveau in deplacees.items():
                self._changer_cible("t:" + ancien, "t:" + nouveau)
        liens = rangement.suivre_liens(c, deplacees)
        self.journal(f"tâche déplacée : {ident} → {deplacees[ident]}")
        self.signaler()
        t = c.tache(deplacees[ident])
        return {"id": t["id"], "titre": t["titre"], "niveau": t["niveau"], "nombre": len(deplacees),
                "origine": niveau_avant, "liens": liens}

    def deplacer_fichier(self, chemin: str, source: str = "cerveau", niveau: str | None = None,
                         dossier: str | None = None, vers: str | None = None, confirmer: bool = False) -> dict:
        """Range une note ou un document ailleurs."""
        c = self.cerveau
        if source == "cerveau" and chemin.endswith(".md"):
            r = rangement.deplacer_note(c, chemin, niveau if dossier is None else dossier, confirmer)
        else:
            r = rangement.deplacer_document(c, chemin, source, niveau, dossier, vers, confirmer, self._corbeille)
        self.favoris.suivre(chemin.strip("/"), source, r["source"], r["chemin"])
        self.journal(f"fichier déplacé : {source} {chemin} → {r['source']} {r['chemin']}")
        self.signaler()
        return r

    def supprimer_fichier(self, chemin: str, source: str = "cerveau", confirmer: bool = False) -> dict:
        """Met une note ou un document à la corbeille, avec sa copie au même chemin de l'autre côté.

        Le cerveau et sa racine en ligne sont tenus identiques : en laisser une la ferait revenir.
        """
        c = self.cerveau
        if source == "poste":
            raise Interdit("un fichier cité du poste ne se supprime pas d'ici")
        c.fichier(chemin, source)
        racine = c._racine_de(source)
        rel = plateforme.normaliser(plateforme.barres(chemin).strip("/"))
        lieu = racine
        for partie in rel.split("/"):       # la cible d'un lien peut servir ailleurs
            lieu = lieu / partie
            if lieu.is_symlink():
                raise Erreur("ce chemin passe par un lien : supprimez le fichier à son emplacement d'origine")
        rel = c.rel_document(chemin, source)        # le nom vrai : Windows accepte aussi « AGENTS.md. » ou « agents.md »
        if any(p.startswith(".") for p in rel.split("/")):
            raise Introuvable(f"fichier introuvable : {rel}")
        if c.dans_dossier_de_taches(rel):
            raise Erreur("une tâche se supprime depuis sa fiche")
        nom = os.path.basename(rel)
        if nom in c._fiches or nom == c.cfg["taches"]["historique"]:
            raise Erreur(f"{nom} appartient à son dossier : il ne se supprime pas d'ici")
        if c.classe(rel)["protege"] and not confirmer:
            raise Confirmation("Fichier de données protégé : le supprimer peut casser ce qui le cite.")
        with self.verrou:
            self._corbeille(lieu)
            for i, r in enumerate(c.miroirs):
                d, _, _ = rel.rpartition("/")
                if r != racine and any(x[0] == nom for x in c.index.fichiers(i, d)) and (r / rel).is_file():
                    self._corbeille(r / rel)
                c.index.retirer(i, rel)
            if racine != c.racine and not rel.endswith(".md") and (c.racine / rel).is_file():
                self._corbeille(c.racine / rel)
            c.invalider()
            for cible, meta in self._metas.items():       # il n'attend plus d'être trié
                if any(f["chemin"] == rel for f in meta["fichiers"]):
                    meta["fichiers"] = [f for f in meta["fichiers"] if f["chemin"] != rel]
                    self._sauver(cible)
        self.favoris.oublier(rel)
        self.journal(f"fichier mis à la corbeille : {source} {rel}")
        self.signaler()
        return {"ok": True, "chemin": rel, "source": source, "dossier": os.path.dirname(rel)}

    def _changer_cible(self, ancienne: str, nouvelle: str):
        def dossier(cible):
            return self.dossier / "cibles" / hashlib.sha1(cible.encode()).hexdigest()[:16]
        if dossier(ancienne).is_dir() and not dossier(nouvelle).exists():
            plateforme.renommer(dossier(ancienne), dossier(nouvelle))
        if ancienne in self._metas:
            self._metas[nouvelle] = {**self._metas.pop(ancienne), "cible": nouvelle}
            self._sauver(nouvelle)
        if any(e["cible"] == ancienne for e in self.interrompues):
            self.interrompues = [{**e, "cible": nouvelle} if e["cible"] == ancienne else e for e in self.interrompues]
            self._ecrire_json(self._fichier_interrompues, self.interrompues)

    def _corbeille(self, p: Path):
        if _corbeille_en_ligne(p):      # le service en ligne garde lui-même ce qu'on y efface
            p.unlink()
            return
        if shutil.which("gio"):
            r = plateforme.run(["gio", "trash", "--", str(p)], capture_output=True, timeout=30)
            if r.returncode == 0:
                return
        d = self.dossier / "corbeille"
        d.mkdir(exist_ok=True)
        shutil.move(str(p), d / f"{datetime.now():%Y%m%d-%H%M%S%f}-{p.name}")     # deux homonymes ne s'écrasent pas

    # --- Ménage ----------------------------------------------------------

    def menage(self) -> dict:
        """Supprime conversations et brouillons des cibles closes ou inactives au-delà de la rétention."""
        limite = (datetime.now() - timedelta(days=self.cfg["hygiene"]["retention_jours"])).isoformat()
        taches = self.cerveau.scanner()["taches"]
        retires = 0
        for cible, meta in list(self._metas.items()):
            if self.est_active(cible) or (meta.get("dernier") or "9") > limite or self.fichiers(cible):
                continue
            if cible[0] == "t":
                t = taches.get(cible[2:])
                if t is not None and t["groupe"] != "clos":
                    continue
            shutil.rmtree(self._dossier(cible), ignore_errors=True)
            self._metas.pop(cible, None)
            retires += 1
        from . import apercu
        apercu.purger(self.dossier, self.cfg["hygiene"]["retention_jours"])
        versions = self.dossier / "versions"      # copies d'avant modification des documents bureautiques
        if versions.is_dir():
            seuil_v = time.time() - self.cfg["hygiene"]["retention_jours"] * 86400
            for f in versions.iterdir():
                if f.is_file() and f.stat().st_mtime < seuil_v:
                    f.unlink(missing_ok=True)
        corbeille = self.dossier / "corbeille"
        if corbeille.is_dir():
            seuil = time.time() - self.cfg["hygiene"]["retention_jours"] * 86400
            for f in corbeille.iterdir():
                if f.stat().st_mtime < seuil:
                    f.unlink(missing_ok=True) if f.is_file() else shutil.rmtree(f, ignore_errors=True)
        return {"cibles_retirees": retires}
