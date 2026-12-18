"""Chargement de `config.toml` en dataclasses.

Rôle : seule source des paramètres propres au vault et au poste.
Frontières : aucune E/S vault ; lit uniquement le fichier de configuration.
Invariants portés : aucun (le code ne contient rien de propre à un vault ou à un poste).
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config_cles
from .config_compactage import ConfigCompactage  # noqa: F401  (réexport)
from .config_distant import ConfigDistant, ConfigExecuteurs  # noqa: F401  (réexport)
from .apprendre import ConfigApprendre
from .config_commandes import ConfigCommandes; from .config_kanban import ConfigKanban;from .config_dictee import ConfigDictee; from .config_lecteur import ConfigLecteur; from .config_rangement import ConfigRangement; from .config_messagerie import ConfigMessagerie; from .config_synchro import ConfigSynchro; from .config_reprise import ConfigReprise; from .config_workflow import ConfigWorkflow; from .config_hygiene import ConfigHygiene; from .config_fenetres import ConfigFenetres; from .config_supervision import ConfigSupervision  # noqa: E702
from .consigne_tri import TRI
from .config_recents import ConfigRecents
from .config_economie import FAMILLES_MODELE, POSITIONS, ConfigEconomie  # noqa: F401  (réexport)
from .etoile import ConfigEtoile; from .usage import ConfigUsage
from .prudence import ConfigPrudence

RACINE_DEPOT = Path(__file__).resolve().parents[2]
STATUTS_FIXES = ("a-faire", "en-cours", "confier-agent", "pause", "bloque", "fait", "cloture", "abandonne")  # INV-STATUT-1


@dataclass
class ConfigVault:
    racine: Path
    taches: list[str]
    exclure: list[str] = field(default_factory=list)
    arrivee: str = "_meta"
    projets: str = "Projets"
    contexte: str = "contexte.md"
    statuts_ouverts: list[str] = field(default_factory=lambda: ["a-faire", "en-cours", "confier-agent", "pause", "bloque"])
    statut_retour: str = "retour-humain"  # INV-STATUT-1 : la main revient à l'humain ; toujours ouvert
    gabarit_tache: dict = field(default_factory=dict)
    libelles: dict = field(default_factory=dict)  # libellés d'affichage des casquettes (code -> nom)
    index_ttl_s: float = 2  # validité de l'index en mémoire en secondes (0 = relu à chaque appel) ; une écriture de l'orchestrateur le périme aussitôt
    verrou_paperclip: bool = True  # INV-VAULT-4 : faux = verrou des tâches portant `paperclip:` levé (Paperclip arrêté)
    casquettes: str = "Casquettes"  # dossier des casquettes (lot 5 : alignement des dossiers sur l'arbre)

    def __post_init__(self):  # INV-STATUT-1 : nom propre, distinct des statuts fixes, jamais deviné
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", self.statut_retour) or self.statut_retour in STATUTS_FIXES:
            raise ValueError(f"vault.statut_retour invalide : {self.statut_retour!r}")
        self.statuts_ouverts = list(dict.fromkeys([*self.statuts_ouverts, "pause", self.statut_retour]))  # « pause » : nouveau, ouvert d'office même dans un config.toml ancien


@dataclass
class ConfigMoteur:
    simultanes_max: int = 6
    sauts_max: int = 8
    duree_max_s: int = 0
    poste_delai_min: int = 120  # INV-POSTE-1 : expiration d'une réservation du poste
    controle_duree_s: int = 1800  # INV-CONTROLE-1 : au-delà, le contrôle est tué et échoue
    harnais_defaut: str = "claude"

MODES_SIMULTANES = ("fixe", "optimiser", "plafond")

@dataclass
class ConfigSimultanes:
    """Régulation des agents simultanés (INV-SIMULT-1). `fixe` : `moteur.simultanes_max` ;
    `optimiser` : tant que la RAM libre dépasse `marge_pct` % et le processeur `cpu_max_pct` % ;
    `plafond` : tant que la RAM occupée reste sous `plafond` (`unite` : pct du total ou go).
    `garde_max` borne les modes `optimiser` et `plafond`."""
    mode: str = "fixe"
    garde_max: int = 10
    marge_pct: float = 20
    plafond: float = 80
    unite: str = "pct"
    cpu_max_pct: float = 90
    intervalle_s: float = 5

    def __post_init__(self):
        from . import langues  # import tardif : langues importe config
        if self.mode not in MODES_SIMULTANES:
            raise ValueError(langues.t("serveur.config.simultanes_mode", valeur=self.mode))
        if self.unite not in ("pct", "go"):
            raise ValueError(langues.t("serveur.config.simultanes_unite", valeur=self.unite))
        nombres = (self.marge_pct, self.plafond, self.cpu_max_pct, self.intervalle_s)
        if not all(math.isfinite(x) for x in nombres) or not 1 <= self.garde_max <= 64                 or not 0 < self.marge_pct < 100 or not 0 < self.plafond <= 1024                 or (self.unite == "pct" and self.plafond >= 100) or self.intervalle_s <= 0:
            raise ValueError(langues.t("serveur.config.simultanes_bornes"))


@dataclass
class ConfigVigie:
    """Signe de vie des tours (INV-VIGIE-1) : silence au-delà de `silence_s` secondes sans
    événement ; exploration prolongée au-delà de `lectures_max` lectures consécutives."""
    silence_s: float = 300
    lectures_max: int = 30
    intervalle_s: float = 15

    def __post_init__(self):
        if not (self.silence_s > 0 and self.lectures_max >= 1 and self.intervalle_s > 0):
            raise ValueError("vigie : valeur hors bornes")


@dataclass
class ConfigReseau:
    """Coupures réseau (INV-RESEAU-1, 2) : sonde toutes les `intervalle_court_s` pendant `duree_courte_s`, puis
    toutes les `intervalle_long_s` ; `hotes` : points d'accès sondés par harnais (« hôte » ou « hôte:port »)."""
    actif: bool = True
    intervalle_court_s: float = 120
    duree_courte_s: float = 600
    intervalle_long_s: float = 300
    delai_sonde_s: float = 5
    hotes: dict = field(default_factory=lambda: {
        "claude": ["api.anthropic.com"], "codex": ["chatgpt.com", "api.openai.com"],
        "agy": ["generativelanguage.googleapis.com"], "opencode": []})

    def __post_init__(self):
        if not all(isinstance(x, (int, float)) and math.isfinite(x) and x > 0 for x in (
                self.intervalle_court_s, self.duree_courte_s, self.intervalle_long_s, self.delai_sonde_s)):
            raise ValueError("reseau : valeur hors bornes")


@dataclass
class ConfigLiens:
    propagation: bool = True


REVUE = """
Revue de cohérence. Parcours l'arbre (`orch arbre`, `orch chercher`, `orch lire`) sans rien modifier.
Regarde d'abord les tâches récentes listées plus bas, puis le reste. Cherche : les tâches mal rangées ou en doublon ; les tâches qui devraient être liées (alimente, voir_aussi) ; les projets sans opération qui en mériteraient une ; les périmètres qui se chevauchent ; une activité utile qui manque dans une opération ; les tâches dont le titre ne dit pas le fond du sujet (pour celles-là : `orch proposer renommer <id> "<titre explicite>" --motif "<en une phrase, ce que le titre actuel ne dit pas>"`, au plus quelques-unes par passage).
Dépose au plus {plafond} propositions (le serveur refuse les suivantes), les plus utiles d'abord, chacune avec son motif. Pour une tâche qui n'a plus lieu d'être ouverte, propose sa fermeture (`orch proposer fermer <id> cloture` ou `abandonne`, avec le motif) : seul l'utilisateur l'applique, depuis la page « Décisions ». Résume-les ensuite en une liste courte.
"""
RYTHMES = ("a-la-demande", "quotidien", "hebdomadaire")
JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


@dataclass
class ConfigJardinage:
    rythme: str = "a-la-demande"
    heure: str = "07:30"
    jour: str = "lundi"
    titre: str = "Revue de cohérence du second cerveau"
    message: str = REVUE
    plafond: int = 7        # propositions au plus par passage (INV-JARD-2)
    recentes_jours: int = 14  # une tâche modifiée depuis ce nombre de jours est « récente »

    def __post_init__(self):
        if not 1 <= self.plafond <= 20:
            raise ValueError(f"jardinage.plafond hors de 1 à 20 : {self.plafond}")
        if not 1 <= self.recentes_jours <= 365:
            raise ValueError(f"jardinage.recentes_jours hors de 1 à 365 : {self.recentes_jours}")
        # Une faute de saisie se voit au démarrage, pas des jours plus tard, à l'échéance.
        if self.rythme not in RYTHMES:
            raise ValueError(f"jardinage.rythme inconnu : {self.rythme}")
        if self.jour not in JOURS:
            raise ValueError(f"jardinage.jour inconnu : {self.jour}")
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", self.heure):
            raise ValueError(f"jardinage.heure invalide (HH:MM) : {self.heure}")


RYTHMES_AGENTS = ("a-la-demande", "horaire", "quotidien")


@dataclass
class ConfigAgentsCC:
    """Relevé des agents de Claude Code (lecture seule de leur dossier de travaux, INV-AGENTSCC-1)."""
    dossier: str = ""  # vide : relevé débrayé ; `config.exemple.toml` désigne le dossier de Claude Code
    rythme: str = "quotidien"

    def __post_init__(self):
        if self.rythme not in RYTHMES_AGENTS:
            raise ValueError(f"agents_cc.rythme inconnu : {self.rythme}")


@dataclass
class ConfigValidation:
    mode: str = "humain"         # "humain" | "persona"
    persona: str = "relecteur"   # validateur en mode "persona"
    boucles_max: int = 2         # renvois automatiques avant de rendre la main à l'humain
    revue_harnais: str = ""  # INV-VALID-2 : revue IA de la validation automatique ; vide = autre harnais
    revue_modele: str = ""   # vide = autre modèle
    rex: bool = True         # INV-REX-1 : passe de REX à chaque tâche validée (dérogation : `rex: non` en tâche)
    lecons: bool = True      # INV-LECON-1 : leçon à chaud sur une correction humaine (dérogation : `lecons: non`)

    def __post_init__(self):
        if self.mode not in ("humain", "persona"):
            raise ValueError(f"validation.mode inconnu : {self.mode}")


@dataclass
class ConfigEquipe:
    dossier: str = ""  # Dossier des personas ; vide = `<donnees>/equipe`, relatif = sous `<donnees>`.
    default_agent: str = ""  # INV-CONDUCT-1 : agent de conduite par défaut ; vide = aucun.


@dataclass
class ConfigNotes:
    # Motifs (fnmatch, chemins relatifs `/`) exclus en plus de .git, .obsidian, .claude, .trash.
    exclure: list[str] = field(default_factory=list)
    ttl_s: float = 5  # âge maximal de l'index des notes avant un balayage incrémental (secondes)


@dataclass
class ConfigArchiviste:
    regles: list[str] = field(default_factory=list)  # INV-ARCHIVISTE-1 : documents de règles, relatifs au vault


@dataclass
class ConfigDocuments:  # INV-DOCS-1 : ce qu'est un « document lié » (le bruit de code n'en est pas)
    extensions: list[str] = field(default_factory=lambda: "pdf docx doc odt xlsx xls ods csv pptx ppt odp md txt rtf png jpg jpeg gif svg webp html htm epub".split())
    exclure: list[str] = field(default_factory=list)  # motifs fnmatch sur le chemin absolu (`/`), en plus des exclusions fixes
    temporaires: list[str] | None = None  # None : dossiers temporaires du système (/tmp, /var/tmp, tempfile)


@dataclass
class ConfigAlignement:  # lieux hors vault signalés, jamais modifiés (lot 5)
    externes: list[str] = field(default_factory=lambda: [
        "~/.claude/skills", "~/.claude/projects/*/memory", "~/.claude/CLAUDE.md"])
    apres: str = ""  # commande lancée en tâche de fond après un alignement (vide = rien)


# Valeurs par défaut = celles de `config.exemple.toml` (lot 7).
CONSEIL = """\
Tu donnes un avis rapide sur une réorganisation du second cerveau de l'utilisateur. Tu ne modifies rien, tu ne lances aucun outil d'écriture, tu peux lire au plus trois fichiers.
Élever une tâche en projet se justifie quand le travail se découpe en au moins deux tickets autonomes, parallélisables ou trop gros pour un seul. Réduire un projet en tâche se justifie quand ce qui reste tient dans un seul ticket.
Réponds en trois lignes au plus, puis termine par :
<conseil>
avis: favorable | defavorable
motif: une phrase
</conseil>
"""
DECOUPAGE = """\
[Cette tâche vient d'être élevée en projet « {projet} » par l'utilisateur.]
Découpe le travail de ce projet en tickets : au moins deux, autant que nécessaire. Chaque ticket est autonome, vérifiable, et dit en une phrase ce qui prouve qu'il est fini. Ne reprends pas les tickets déjà présents : {tickets_existants}.
Tu ne crées aucun fichier : l'orchestrateur créera les tickets à partir de ce bloc, que tu places avant ta fiche :
<decoupage>
resume: une phrase sur le projet
- titre: …
  description: …
- titre: …
  description: …
</decoupage>
"""
CONTRACTION = """\
[Le projet « {projet} » vient d'être réduit en cette seule tâche par l'utilisateur. Son dossier est archivé : {archive}.]
Fais tenir dans ce ticket tout ce qui compte encore. À partir des tâches absorbées ci-dessous : une fiche unique (fait, situation, reste, prochain pas), les sous-tâches qui restent, et une ligne par élément abandonné avec sa raison.

{taches_absorbees}
"""


@dataclass
class ConfigConseil:
    actif: bool = True
    harnais: str = "claude"
    modele: str = "haiku"
    delai_s: float = 60
    consigne: str = CONSEIL


@dataclass
class ConfigTelegram:
    """Connecteur Telegram (`[telegram]`), désactivé par défaut : un seul programme peut lire un bot."""
    actif: bool = False
    api: str = "https://api.telegram.org"
    jeton_variable: str = "GOLDENBRAIN_TELEGRAM_JETON"
    jeton_fichier: str = ""  # vide = <donnees>/etat/telegram.jeton (DPAPI)
    discussions: list[str] = field(default_factory=list)  # liste blanche des identifiants de discussion
    reception: str = "Inbox/telegram"  # dossier du vault où l'on range pièces et notes de capture
    conteneur: str = ""  # conteneur de la tâche de tri ; vide = `vault.arrivee`
    ops_task: str = ""  # tâche de l'agent ops ; vide : /ops explique la mise en service et ne crée rien
    titre_tri: str = "Assistant Telegram"
    consigne: str = TRI
    attente_s: int = 25  # lecture longue de getUpdates
    transcription_url: str = ""  # fournisseur compatible OpenAI (/v1/audio/transcriptions) ; vide = aucun
    transcription_modele: str = "whisper-1"
    transcription_variable: str = "GOLDENBRAIN_TRANSCRIPTION_CLE"
    transcription_fichier: str = ""  # vide = <donnees>/etat/transcription.cle (DPAPI)


ROLES = ("tache", "conseil", "persona", "jardinage", "mandat", "fiche", "tri", "notes", "rex", "skill", "archiviste", "consultation", "consultant")
CREDITS_DEFAUT = {f: ["agy", "claude"] for f in FAMILLES_MODELE}  # par famille : Antigravity puis Claude Code


@dataclass
class ConfigRole:
    """Moteur d'un rôle assistant ou temporaire (`[moteurs_par_role.<rôle>]`). Vide = moteur par défaut.

    Deux façons de le régler : `famille` (rapide, sonnet, opus : l'ordre des moteurs vient de `[credits]`,
    le modèle de `[harnais.<nom>.familles]`) ou `harnais` + `modele` explicites (l'emporte sur `famille`).
    `repli_harnais` vide = `moteur.harnais_defaut` ; `repli_modele` vide = modèle par défaut.
    """
    harnais: str = ""
    modele: str = ""
    repli: bool = True
    repli_harnais: str = ""
    repli_modele: str = ""
    famille: str = ""


@dataclass
class ConfigTransformations:
    mandat_decoupage: str = DECOUPAGE
    mandat_contraction: str = CONTRACTION


@dataclass
class ConfigMiseAJour:
    branche: str = "main"  # branche de diffusion que `mettre-a-jour.cmd` et l'interface suivent
    distant: str = "goldenbrain"  # INV-MAJ-5 : le dépôt officiel, même depuis un fork


FAMILLES = ("equipe", "liens", "alignement", "jardinage", "moteurs", "notes",
            "transformations", "conseil")
MODES, PALIERS, LANGUES = ("simple", "avance"), ("chat", "kanban", "tree", "complet"), ("fr", "en", "de", "es")  # INV-PALIER-1
POLITIQUES = ("montrer", "accepter", "ignorer")
# INV-PROP-1 : familles de gestes proposés. Routine (réversible) : appliquée d'office, tracée, annulable ;
# le reste engage (statut, projet, opération, périmètre) et suit la politique `propositions`.
GESTES = ("lier", "rattacher", "deplacer", "renommer", "echeance", "ticket", "tache", "fermer", "projet", "operation",
          "perimetre")
GESTES_OFFICE = ("lier", "rattacher", "deplacer", "renommer", "echeance", "ticket")


@dataclass
class ConfigInterface:
    """Mode simple / avancé, familles (None = suit le mode ; débrayée : routes en 409, INV-INTERFACE-1) ; `palier` : dernier choisi, INV-PALIER-1."""
    mode: str = "avance"  # sans section `[interface]`, une installation existante reste complète
    palier: str = "complet"  # chat, kanban ou complet
    equipe: bool | None = None
    liens: bool | None = None
    alignement: bool | None = None
    jardinage: bool | None = None
    moteurs: bool | None = None
    notes: bool | None = None
    transformations: bool | None = None
    conseil: bool | None = None
    propositions: str = ""  # propositions d'agent : montrer (à valider), accepter ou ignorer en silence
    langue: str = ""  # INV-LANGUE-1 : fr, en, de, es ; vide = pas encore choisie (détectée par le navigateur)
    office: list[str] | None = None  # INV-PROP-1 : gestes appliqués d'office ; None = GESTES_OFFICE
    vus: list[str] | None = None  # INV-DISCUSSION-2 : bandeaux déjà montrés sur ce poste

    def __post_init__(self):
        from . import langues  # import tardif : langues importe config
        if self.mode in PALIERS: self.palier, self.mode = self.mode, "avance"  # INV-PALIER-1 : ancienne config, le palier vivait dans `mode`
        if self.mode not in MODES:
            raise ValueError(langues.t("serveur.config.interface_mode", valeur=self.mode))
        for cle, permis in (("propositions", POLITIQUES), ("langue", LANGUES), ("palier", PALIERS)):
            if getattr(self, cle) and getattr(self, cle) not in permis:
                raise ValueError(langues.t("serveur.config.interface_cle", cle=cle, valeur=getattr(self, cle)))
        for cle, ok in (("office", lambda v: v in GESTES), ("vus", lambda v: isinstance(v, str) and re.fullmatch(r"[a-z-]{1,40}", v))):
            if (val := getattr(self, cle)) is not None and (not isinstance(val, list) or not all(ok(v) for v in val)):
                raise ValueError(langues.t("serveur.config.interface_cle", cle=cle, valeur=val))

    def actif(self, famille: str) -> bool:
        valeur = getattr(self, famille)
        return self.mode == "avance" if valeur is None else bool(valeur)

    def politique(self) -> str:
        return self.propositions or ("ignorer" if self.mode == "simple" else "montrer")

    def gestes_office(self) -> tuple[str, ...]:
        return GESTES_OFFICE if self.office is None else tuple(g for g in GESTES if g in self.office)

    def public(self) -> dict:
        return {"mode": self.mode, "palier": self.palier, "familles": {f: self.actif(f) for f in FAMILLES},
                "propositions": self.politique(), "langue": self.langue,
                "office": list(self.gestes_office()), "gestes": list(GESTES), "vus": list(self.vus or [])}


@dataclass
class Config:
    port: int
    vault: ConfigVault
    moteur: ConfigMoteur
    harnais: dict[str, dict]
    consigne: str
    # Dossier des données locales (journal/, etat/) : celui du fichier de configuration.
    donnees: Path
    liens: ConfigLiens = field(default_factory=ConfigLiens)
    jardinage: ConfigJardinage = field(default_factory=ConfigJardinage)
    recents: ConfigRecents = field(default_factory=ConfigRecents)
    agents_cc: ConfigAgentsCC = field(default_factory=ConfigAgentsCC)
    validation: ConfigValidation = field(default_factory=ConfigValidation)
    equipe: ConfigEquipe = field(default_factory=ConfigEquipe)
    notes: ConfigNotes = field(default_factory=ConfigNotes)
    archiviste: ConfigArchiviste = field(default_factory=ConfigArchiviste)
    documents: ConfigDocuments = field(default_factory=ConfigDocuments)
    alignement: ConfigAlignement = field(default_factory=ConfigAlignement)
    conseil: ConfigConseil = field(default_factory=ConfigConseil)
    transformations: ConfigTransformations = field(default_factory=ConfigTransformations)
    mise_a_jour: ConfigMiseAJour = field(default_factory=ConfigMiseAJour)
    interface: ConfigInterface = field(default_factory=ConfigInterface)
    etoile: ConfigEtoile = field(default_factory=ConfigEtoile); usage: ConfigUsage = field(default_factory=ConfigUsage)  # INV-USAGE-1
    simultanes: ConfigSimultanes = field(default_factory=ConfigSimultanes)
    vigie: ConfigVigie = field(default_factory=ConfigVigie)
    reprise: ConfigReprise = field(default_factory=ConfigReprise)  # INV-REPRISE-3
    workflow: ConfigWorkflow = field(default_factory=ConfigWorkflow)  # INV-WORKFLOW-3
    reseau: ConfigReseau = field(default_factory=ConfigReseau)
    executeurs: ConfigExecuteurs = field(default_factory=ConfigExecuteurs)
    distant: ConfigDistant = field(default_factory=ConfigDistant)
    economie: ConfigEconomie = field(default_factory=ConfigEconomie)
    compactage: ConfigCompactage = field(default_factory=ConfigCompactage)
    apprendre: ConfigApprendre = field(default_factory=ConfigApprendre)
    rangement: ConfigRangement = field(default_factory=ConfigRangement)
    lecteur: ConfigLecteur = field(default_factory=ConfigLecteur)
    commandes: ConfigCommandes = field(default_factory=ConfigCommandes)  # INV-COMMANDES-1
    dictee: ConfigDictee = field(default_factory=ConfigDictee); hygiene: ConfigHygiene = field(default_factory=ConfigHygiene); fenetres: ConfigFenetres = field(default_factory=ConfigFenetres)  # noqa: E702  INV-DICTEE-1, INV-FENETRES-1
    prudence: ConfigPrudence = field(default_factory=ConfigPrudence); supervision: ConfigSupervision = field(default_factory=ConfigSupervision)  # noqa: E702  INV-PRUDENCE-1, INV-SUPERVISION-3
    synchro_config: ConfigSynchro = field(default_factory=ConfigSynchro); kanban: ConfigKanban = field(default_factory=ConfigKanban)  # noqa: E702  INV-SYNCCFG-1, INV-SUJETS-1
    moteurs_par_role: dict[str, ConfigRole] = field(default_factory=dict)
    telegram: ConfigTelegram = field(default_factory=ConfigTelegram); messagerie: ConfigMessagerie = field(default_factory=ConfigMessagerie)  # noqa: E702
    credits: dict[str, list[str]] = field(default_factory=lambda: {k: list(v) for k, v in CREDITS_DEFAUT.items()})
    # Fichier d'où vient la configuration (réécriture de `[interface]`) ; None en test.
    chemin: Path | None = None
    gh: str = "gh"  # `[codespace] gh` : chemin de GitHub CLI s'il n'est pas sur le PATH
    consignes_conteneur: str = ""  # `[consignes] conteneur` des tâches « Optimiser » (INV-CONSIGNES-1) ; vide = `vault.arrivee`


def _roles(brut: dict) -> dict[str, ConfigRole]:
    if inconnus := sorted(set(brut) - set(ROLES)):
        raise ValueError(f"moteurs_par_role : rôle inconnu : {', '.join(inconnus)}")
    sortie = {nom: ConfigRole(**conf) for nom, conf in brut.items()}
    for nom, r in sortie.items():
        if r.famille and r.famille not in FAMILLES_MODELE:
            raise ValueError(f"moteurs_par_role.{nom} : famille inconnue : {r.famille}")
    return sortie


def _credits(brut: dict) -> dict[str, list[str]]:
    inconnues = sorted(set(brut) - set(FAMILLES_MODELE))
    if inconnues:
        raise ValueError(f"credits : famille inconnue : {', '.join(inconnues)}")
    for famille, ordre in brut.items():
        if not isinstance(ordre, list) or not all(isinstance(h, str) for h in ordre):
            raise ValueError(f"credits.{famille} : liste de noms de harnais attendue")
    return {**CREDITS_DEFAUT, **brut}


def chemin_par_defaut() -> Path:
    return Path(os.environ.get("ORCH_CONFIG") or RACINE_DEPOT / "config.toml")


def _fusionner(base: dict, ecarts: dict) -> dict:
    """Fusion en profondeur : une table se complète, toute autre valeur des écarts remplace."""
    fusion = dict(base)
    for cle, valeur in ecarts.items():
        if isinstance(valeur, dict) and isinstance(fusion.get(cle), dict):
            fusion[cle] = _fusionner(fusion[cle], valeur)
        else:
            fusion[cle] = valeur
    return fusion


def charger(chemin: Path | str | None = None) -> Config:
    chemin = Path(chemin) if chemin else chemin_par_defaut()
    brut = config_cles.lire(chemin)  # INV-CONFIG-1 : clés anglaises ou françaises, la forme interne ressort
    exemple = RACINE_DEPOT / "config.exemple.toml"
    if chemin.resolve().parent == RACINE_DEPOT and exemple.is_file():
        # `config.toml` ne porte que les écarts : le reste vient de l'exemple, qui suit le code.
        brut = _fusionner(config_cles.lire(exemple), brut)
    v = dict(brut["vault"])
    v["racine"] = Path(v["racine"]).expanduser()  # INV-PUB-1 : « ~ » plutôt qu'un chemin personnel
    return Config(
        port=int(brut.get("serveur", {}).get("port", 8300)),
        vault=ConfigVault(**v),
        moteur=ConfigMoteur(**brut.get("moteur", {})),
        harnais=dict(brut.get("harnais", {})),
        gh=str(brut.get("codespace", {}).get("gh") or "gh"),
        consignes_conteneur=str(brut.get("consignes", {}).get("conteneur") or ""),
        consigne=brut.get("consigne", {}).get("gabarit", ""),
        donnees=chemin.resolve().parent,
        liens=ConfigLiens(**brut.get("liens", {})),
        jardinage=ConfigJardinage(**brut.get("jardinage", {})),
        recents=ConfigRecents(**brut.get("recents", {})),
        agents_cc=ConfigAgentsCC(**brut.get("agents_cc", {})),
        validation=ConfigValidation(**brut.get("validation", {})),
        equipe=ConfigEquipe(**brut.get("equipe", {})),
        notes=ConfigNotes(**brut.get("notes", {})), archiviste=ConfigArchiviste(**brut.get("archiviste", {})),
        documents=ConfigDocuments(**brut.get("documents", {})),
        alignement=ConfigAlignement(**brut.get("alignement", {})),
        conseil=ConfigConseil(**brut.get("conseil", {})),
        transformations=ConfigTransformations(**brut.get("transformations", {})),
        mise_a_jour=ConfigMiseAJour(**brut.get("mise_a_jour", {})),
        interface=ConfigInterface(**brut.get("interface", {})),
        etoile=ConfigEtoile(**brut.get("etoile", {})), usage=ConfigUsage(**brut.get("usage", {})),
        simultanes=ConfigSimultanes(**brut.get("simultanes", {})),
        vigie=ConfigVigie(**brut.get("vigie", {})), reprise=ConfigReprise(**brut.get("reprise", {})), workflow=ConfigWorkflow(**brut.get("workflow", {})),
        reseau=ConfigReseau(**brut.get("reseau", {})),
        executeurs=ConfigExecuteurs(**brut.get("executeurs", {})),
        distant=ConfigDistant(**brut.get("distant", {})),
        economie=ConfigEconomie(**brut.get("economie", {})),
        compactage=ConfigCompactage(**brut.get("compactage", {})),
        apprendre=ConfigApprendre(**brut.get("apprendre", {})),
        rangement=ConfigRangement(**brut.get("rangement", {})),
        lecteur=ConfigLecteur(**brut.get("lecteur", {})), commandes=ConfigCommandes(**brut.get("commandes", {})),
        dictee=ConfigDictee(**brut.get("dictee", {})), kanban=ConfigKanban(**brut.get("kanban", {})),hygiene=ConfigHygiene(**brut.get("hygiene", {})), fenetres=ConfigFenetres(**brut.get("fenetres", {})),
        prudence=ConfigPrudence(**brut.get("prudence", {})), supervision=ConfigSupervision(**brut.get("supervision", {})), synchro_config=ConfigSynchro(**brut.get("synchro_config", {})),
        moteurs_par_role=_roles(brut.get("moteurs_par_role", {})),
        credits=_credits(brut.get("credits", {})),
        telegram=ConfigTelegram(**brut.get("telegram", {})), messagerie=ConfigMessagerie(**brut.get("messagerie", {})),
        chemin=chemin,
    )
