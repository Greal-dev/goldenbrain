"""Configuration (TOML, lecture seule) et état persistant (JSON)."""
from __future__ import annotations

import copy
import json
import os
import threading
import tomllib
from pathlib import Path

from . import plateforme

NOM = "goldenbrain-zero"

DEFAUTS: dict = {
    "cerveau": {
        "racine": "",
        "nom": "",
        "ignorer": [".git", ".obsidian", ".claude", ".trash", "node_modules", "__pycache__"],
        "fiche": ["AGENTS.md", "CLAUDE.md", "README.md"],
        "documents": [],          # racines miroir (même arborescence que le cerveau)
        "miroirs": [],            # idem, décrites : {racine, lister = [commande], url = "…{id}"}
        "index_minutes": 360,     # âge au-delà duquel l'index des documents est relevé de nouveau
        "dossier_documents": "Documents",   # où va un document en ligne déposé sur un projet
        "gabarit_projet": {},     # frontmatter de la fiche d'un projet neuf ; {date}, {nom}
        "ouvrir": plateforme.commandes_du_poste()["ouvrir"],
        "editer_pdf": ["soffice", "--draw", "{chemin}"],
    },
    "taches": {
        "dossiers": ["taches"],   # sous-dossiers de tâches d'un niveau
        "transverses": [],        # dossiers de tâches rattachés à la racine
        "capture": "",            # niveau qui reçoit une tâche créée sans projet, ex. "Inbox" ; vide : la racine
        "champ_statut": "statut",
        "champ_echeance": "echeance",
        "champ_report": "reporte",          # tâche mise de côté jusqu'à cette date
        "champ_routine": "routine",
        "champ_automatisation": "automatisation",
        "champ_parent": "parent",   # tâche mère (nom de fichier ou [[lien]])
        "section_registre": "Registre",
        "gabarit": {},            # frontmatter posé à la création, en plus du statut ; {date} = date du jour
        # propriétés jamais affichées (mécanique d'un autre outil, par exemple) ; les propriétés vides
        # ou déductibles de l'emplacement de la tâche sont masquées d'office
        "proprietes_masquees": [],
        "statuts": {
            "a-faire": {"libelle": "À faire", "groupe": "ouvert"},
            "en-cours": {"libelle": "En cours", "groupe": "ouvert"},
            "attente": {"libelle": "Attend ma réponse", "groupe": "attente"},
            "fait": {"libelle": "Terminé", "groupe": "clos"},
            "valide": {"libelle": "Validé", "groupe": "clos"},
            "abandonne": {"libelle": "Annulé", "groupe": "clos"},
        },
        "roles": {"defaut": "a-faire", "lancement": "en-cours", "termine": "fait",
                  "attente_utilisateur": "attente", "valide": "valide"},
        "champ_priorite": "priorite",
        "champ_importante": "importante",   # étoile posée par l'utilisateur
        "historique": "historique.md",   # journal des faits du niveau, complété à la validation d'une tâche
        "archives": "",           # où ranger une tâche validée, ex. "Archives/taches/{annee}" ; vide : sur place
    },
    "hygiene": {
        "ephemeres": ["*.bak", "*.tmp", "*.log", "*.png", "*.jpg", "*.html", "*.txt", "*~",
                      "*brouillon*", "*draft*", "*copie*"],
        "proteges": [],
        "retention_jours": 30,
    },
    "serveur": {"hote": "127.0.0.1", "port": 8400, "hotes_autorises": []},
    # Accès depuis un téléphone associé, par le réseau privé : seconde porte, publiée par `tailscale serve`.
    # nom : nom complet du poste dans le réseau privé ; compte : compte qui a le droit d'y passer.
    "distant": {"actif": False, "hote": "127.0.0.1", "port": 8401, "nom": "", "compte": ""},
    # Notification à l'écran quand une tâche attend l'utilisateur ; elle reste jusqu'au clic.
    "bureau": {"actif": True, "simultanees": 1, "repos_minutes": 15},   # silence après un clic
    "execution": {
        "bascule_auto": True,
        "pilotage": True,
        # mise en attente des exécutions de fond quand la machine sature (les messages de l'utilisateur passent toujours)
        "simultanees": 3, "memoire_min_mo": 1500, "charge_max": 1.5, "attente_s": 5,         # un parent (niveau, tâche mère) pilote et délègue, il n'exécute pas
        "repos_minutes": 300,     # durée d'épuisement d'un profil si l'heure de reprise est inconnue
        "duree_max_minutes": 180,
        "secret": plateforme.commandes_du_poste()["secret"],
    },
    # Pont Telegram : {secret_jeton = "<clé>", secret_chat = "<clé>" ou chats = [identifiants]}
    # Vocaux : transcrire = ["commande", "{fichier}"] (texte sur la sortie standard), transcrire_max_minutes = 30
    "telegram": {},
    "harnais": {},   # surcharges des définitions intégrées (voir harnais.py)
    "profils": {},   # id -> {harnais, libelle, modele, env, secrets, args}
    "ordre": [],     # ordre de repli des profils
}


def chemin_config() -> Path:
    return Path(os.environ.get("GB_CONFIG") or Path.home() / ".config" / NOM / "config.toml")


def dossier_etat() -> Path:
    d = Path(os.environ.get("GB_ETAT") or Path.home() / ".local" / "state" / NOM)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _fusion(base: dict, sur: dict) -> dict:
    for k, v in sur.items():
        if isinstance(v, dict) and isinstance(base.get(k), dict) and k not in ("statuts", "gabarit"):
            _fusion(base[k], v)
        else:
            base[k] = v
    return base


def charger(chemin: Path | None = None) -> dict:
    chemin = chemin or chemin_config()
    cfg = copy.deepcopy(DEFAUTS)
    if chemin.exists():
        with open(chemin, "rb") as f:
            _fusion(cfg, tomllib.load(f))
    racine = cfg["cerveau"]["racine"]
    if not racine:
        raise SystemExit(f"Aucun cerveau configuré. Lancez : gb init <chemin du cerveau>  ({chemin})")
    cfg["cerveau"]["racine"] = str(Path(racine).expanduser())
    miroirs = [dict(m) for m in cfg["cerveau"]["miroirs"]] + [{"racine": p} for p in cfg["cerveau"]["documents"]]
    for m in miroirs:
        m["racine"] = str(Path(m["racine"]).expanduser())
    cfg["cerveau"]["miroirs"] = miroirs
    cfg["cerveau"]["documents"] = [m["racine"] for m in miroirs]
    if not cfg["cerveau"]["nom"]:
        cfg["cerveau"]["nom"] = Path(cfg["cerveau"]["racine"]).name
    return cfg


class Etat:
    """Petit état persistant : profil par défaut, ordre, profils épuisés, dernier tic."""

    def __init__(self, dossier: Path | None = None):
        self.fichier = (dossier or dossier_etat()) / "etat.json"
        self._verrou = threading.Lock()

    def lire(self) -> dict:
        try:
            return json.loads(plateforme.lire(self.fichier))
        except (OSError, ValueError):
            return {}

    def modifier(self, fonction) -> dict:
        with self._verrou:
            d = self.lire()
            fonction(d)
            tmp = self.fichier.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
            plateforme.remplacer(tmp, self.fichier)
            return d


# --- Détection (gb init) ---------------------------------------------------

_NOMS_TACHES = ("taches", "tâches", "tasks", "todo", "todos")
_STATUTS_CONNUS = {
    "a-faire": ("À faire", "ouvert"), "todo": ("À faire", "ouvert"), "open": ("À faire", "ouvert"),
    "confier-agent": ("À confier", "ouvert"),
    "en-cours": ("En cours", "ouvert"), "doing": ("En cours", "ouvert"),
    "in-progress": ("En cours", "ouvert"), "pause": ("En pause", "ouvert"),
    "bloque": ("En attente d'un tiers", "attente"), "waiting": ("En attente", "attente"),
    "retour-aleaume": ("Attend ma réponse", "attente"), "attente": ("Attend ma réponse", "attente"),
    "fait": ("Terminé", "clos"), "done": ("Terminé", "clos"), "terminee": ("Terminé", "clos"),
    "cloture": ("Validé", "clos"), "abandonne": ("Annulé", "clos"), "cancelled": ("Annulé", "clos"),
}


def detecter(racine: Path) -> dict:
    """Relève les conventions d'un cerveau : dossiers de tâches, champ et valeurs de statut."""
    from . import frontmatter
    noms: dict[str, int] = {}
    champs = {"statut": 0, "status": 0, "etat": 0, "state": 0}
    valeurs: dict[str, int] = {}
    transverses = []
    for dossier, sous, fichiers in os.walk(racine):
        sous[:] = [s for s in sous if not s.startswith(".") and s != "node_modules"]
        nom = os.path.basename(dossier).lower()
        if nom in _NOMS_TACHES:
            noms[os.path.basename(dossier)] = noms.get(os.path.basename(dossier), 0) + 1
            rel = plateforme.relatif(dossier, racine)
            parent = os.path.dirname(rel)
            if parent.startswith("_"):
                transverses.append(rel)
            for f in fichiers[:200]:
                if f.endswith(".md"):
                    try:
                        with open(os.path.join(dossier, f), encoding="utf-8", errors="replace") as h:
                            fm = frontmatter.lire(h.read(3000))
                    except OSError:
                        continue
                    for c in champs:
                        if c in fm and isinstance(fm[c], str) and fm[c]:
                            champs[c] += 1
                            valeurs[fm[c]] = valeurs.get(fm[c], 0) + 1
            sous[:] = []
    champ = max(champs, key=champs.get) if any(champs.values()) else "statut"
    statuts = {}
    for v in sorted(valeurs, key=valeurs.get, reverse=True):
        if valeurs[v] < 2 and v not in _STATUTS_CONNUS:
            continue
        lib, groupe = _STATUTS_CONNUS.get(v, (v.replace("-", " ").capitalize(), "ouvert"))
        statuts[v] = {"libelle": lib, "groupe": groupe}
    return {"dossiers": sorted(noms, key=noms.get, reverse=True) or ["taches"],
            "transverses": transverses, "champ_statut": champ, "statuts": statuts}


def _toml(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{k} = {_toml(x)}" for k, x in v.items()) + " }"
    return json.dumps(str(v), ensure_ascii=False)


def ecrire_config_initiale(racine: Path, chemin: Path | None = None, forcer: bool = False) -> Path:
    from . import harnais
    chemin = chemin or chemin_config()
    if chemin.exists() and not forcer:
        raise SystemExit(f"{chemin} existe déjà (ajoutez --forcer pour le réécrire).")
    d = detecter(racine)
    statuts = d["statuts"] or DEFAUTS["taches"]["statuts"]

    def premier(groupe, preferes):
        for p in preferes:
            if p in statuts:
                return p
        return next((k for k, s in statuts.items() if s["groupe"] == groupe), preferes[0])

    roles = {"defaut": premier("ouvert", ["a-faire", "todo", "open"]),
             "lancement": premier("ouvert", ["en-cours", "doing", "in-progress"]),
             "termine": premier("clos", ["fait", "done"]),
             "attente_utilisateur": premier("attente", ["retour-aleaume", "attente", "waiting"])}
    for r in roles.values():
        if r not in statuts:
            lib, groupe = _STATUTS_CONNUS.get(r, (r, "ouvert"))
            statuts[r] = {"libelle": lib, "groupe": groupe}
    installes = [h for h in harnais.INTEGRES if harnais.installe(h, {})]
    lignes = [
        "# GoldenBrain Zéro — configuration. Écrite par `gb init`, modifiable à la main.",
        "# Référence des clés : gb/config.py (DEFAUTS).", "",
        "[cerveau]", f"racine = {_toml(str(racine))}",
        f"ignorer = {_toml(DEFAUTS['cerveau']['ignorer'])}",
        f"fiche = {_toml(DEFAUTS['cerveau']['fiche'])}",
        "documents = []   # racines miroir pour les documents, ex. [\"~/GDrive\"]", "",
        "[taches]", f"dossiers = {_toml(d['dossiers'])}",
        f"transverses = {_toml(d['transverses'])}   # dossiers de tâches rattachés à la racine",
        f"champ_statut = {_toml(d['champ_statut'])}",
        f"gabarit = {_toml(DEFAUTS['taches']['gabarit'])}   # frontmatter posé à la création", "",
        "[taches.roles]"] + [f"{k} = {_toml(v)}" for k, v in roles.items()] + ["", "[taches.statuts]"]
    lignes += [f"{_toml(k)} = {_toml(v)}" for k, v in statuts.items()]
    lignes += ["", "[hygiene]", f"ephemeres = {_toml(DEFAUTS['hygiene']['ephemeres'])}",
               "proteges = []   # motifs de fichiers de données à ne jamais modifier sans alerte",
               "retention_jours = 30", "",
               "[serveur]", "port = 8400", "hotes_autorises = []", "",
               "# Profils : un harnais + un compte. `env` pour un second abonnement",
               "# (ex. CLAUDE_CONFIG_DIR), `secrets` pour une clé d'API lue par secret-lire.",
               "# [profils.claude-api]", "# harnais = \"claude\"", "# libelle = \"Claude (API)\"",
               "# secrets = { ANTHROPIC_API_KEY = \"nom-de-la-cle\" }", ""]
    for h in installes:
        lignes += [f"[profils.{h}]", f"harnais = {_toml(h)}",
                   f"libelle = {_toml(harnais.INTEGRES[h]['libelle'])}", ""]
    lignes += [f"ordre = {_toml(installes)}", ""]
    # `ordre` est une clé de premier niveau : elle doit précéder toute table.
    corps = "\n".join(lignes)
    ordre_ligne = f"ordre = {_toml(installes)}   # ordre de repli des profils\n\n"
    corps = corps.replace(f"ordre = {_toml(installes)}\n", "")
    entete, reste = corps.split("[cerveau]", 1)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(entete + ordre_ligne + "[cerveau]" + reste, "utf-8")
    return chemin
