"""Registre de la synchronisation de configuration : ce qui, sur le poste, renvoie au clone du dépôt.

Rôle : correspondance déclarée dossier-du-dépôt ↔ dossier-du-poste (une entrée par élément), skills du clone à
exposer à plat sur le poste, fichier de
consignes de chaque harnais et sa façon de renvoyer au dépôt (import ou agrégat), traduction des mémoires de
projet (slug propre à l'OS ↔ clé normalisée), exclusions dures, contrôle anti-secret, `liens.toml`.
Frontières : lit le poste, n'écrit rien ; aucun appel à git ; aucun import du moteur ni du vault (l'exécuteur
distant s'en sert aussi).
Invariants portés : INV-SYNCCFG-1.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

LIENS = "liens.toml"
COMMUNES = "consignes/AGENTS.md"  # commun à tous les assistants (nom d'avant : `LEGACY_SHARED`)
LEGACY_SHARED = "consignes/communes.md"  # migré vers COMMUNES à la première passe ; ses imports se retirent
GENERE = "consignes/.genere"  # agrégats commun + spécifique, régénérés, jamais versionnés
MEMOIRES = "claude/memoires"  # clé de projet normalisée sous ce dossier du dépôt
PROJETS = ".claude/projects"  # côté poste : <slug>/memory/
MAISON_CLE = "_maison"  # mémoire du dossier personnel lui-même
SKILLS = "skills"  # seule entrée exposée skill par skill, et non par un lien du dossier entier
SKILLS_DU_POSTE = ("synced",)  # skills de claude.ai : dossier réel du poste, jamais relié ni versionné
CATEGORIE_PAR_DEFAUT = "general"

# INV-SYNCCFG-1 : dossiers déclarés (dépôt, poste, dossier de l'assistant : l'entrée n'agit que s'il existe).
# `skills/` est partagé : Claude Code et Codex lisent tous deux `<nom>/SKILL.md` dans leur dossier `skills/`
# (vérifié : binaire de Codex, « codex-home-skills ») ; OpenCode lit déjà `~/.claude/skills` lui-même.
# Ils ne découvrent que `skills/<nom>/` à plat : le dossier du poste est un vrai dossier, un lien par skill, alors
# que le dépôt peut ranger ses skills en `skills/<dossier>/<nom>`.
# `settings.json`, `jobs/`, `plugins/`, `scripts/`, `file-history/`, `telemetry/`, `projects/` (hors
# `memory/`) ne sont pas déclarés : propres au poste ou sans valeur ailleurs.
DOSSIERS = (
    (SKILLS, ".claude/skills", ".claude"),
    (SKILLS, ".codex/skills", ".codex"),
    *((f"claude/{d}", f".claude/{d}", ".claude") for d in ("agents", "rules", "hooks", "commands")),
)
# Fichier de consignes global de chaque harnais (`reflexes.CIBLES`) : « import » quand le harnais sait importer
# un autre fichier (Claude Code : ligne `@chemin`, vérifié dans son binaire) ; sinon « agrege » (commun +
# spécifique régénéré dans le clone : lien symbolique vers lui, copie gérée sous Windows).
CONSIGNES = {
    "claude": (".claude/CLAUDE.md", ".claude", "import"),
    "codex": (".codex/AGENTS.md", ".codex", "agrege"),
    "opencode": (".config/opencode/AGENTS.md", ".config/opencode", "agrege"),
    "agy": (".gemini/GEMINI.md", ".gemini", "agrege"),
    "copilot": (".copilot/copilot-instructions.md", ".copilot", "agrege"),
}

# INV-SYNCCFG-1 : exclusions dures, à toute profondeur — secrets et jetons, réglages locaux, historiques et
# transcripts, caches.
NOMS_EXCLUS = (".env*", "*token*", "*secret*", "credentials*", ".credentials*", "settings.json",
               "settings.local.json", "*.jsonl", "*.pyc", "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*",
               "id_ed25519*", "id_ecdsa*", ".DS_Store")
DOSSIERS_EXCLUS = (".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", "cache", "caches", "jobs",
                   "plugins", "file-history", "telemetry", "todos", "shell-snapshots", "statsig",
                   ".system")  # `.system` : skills livrés par Codex, qu'il réinstalle lui-même
NOM_EXCLU = re.compile("|".join(re.escape(n).replace(r"\*", ".*") for n in NOMS_EXCLUS), re.I)
# Mémoires des dossiers temporaires (travaux d'agent, worktrees) : jamais versionnées.
MEMOIRE_TEMPORAIRE = re.compile(r"-claude-(jobs|worktrees)(-|$)|(^|-)worktrees?(-|$)")
JETON = re.compile(r"\bsk-[\w-]{20,}|\bgh[pousr]_\w{20,}|\bgithub_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b"
                   r"|\bxox[abposr]-[\w-]{10,}|\bAIza[\w-]{35}|\bglpat-[\w-]{20,}"
                   r"|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def motifs_exclusion() -> list[str]:
    """Lignes de `.git/info/exclude` du clone (local : rien de cela n'est versionné)."""
    return [*NOMS_EXCLUS, *(f"{d}/" for d in DOSSIERS_EXCLUS), f"/{GENERE}/"]


def exclu(parties: list[str] | tuple[str, ...]) -> bool:
    return any(p in DOSSIERS_EXCLUS for p in parties[:-1]) or bool(NOM_EXCLU.fullmatch(parties[-1]))


def suspect(donnees: bytes) -> str:
    """Début du jeton trouvé dans le contenu (vide : rien). Jamais le jeton entier : il ne s'affiche pas."""
    m = JETON.search(donnees.decode("utf-8", "replace"))
    return (m.group(0)[:6] + "…") if m else ""


# --- mémoires ----------------------------------------------------------------------------------------
def slug(chemin: str) -> str:
    """Nom du dossier de projet de Claude Code : tout caractère non alphanumérique devient « - »."""
    return re.sub(r"[^A-Za-z0-9]", "-", chemin)


def cle_memoire(nom: str, maison: Path) -> str | None:
    """Slug de ce poste → clé normalisée (chemin relatif au dossier personnel, sous forme de slug) ; None :
    projet hors du dossier personnel ou dossier temporaire."""
    base = slug(str(maison))
    if nom == base:
        return MAISON_CLE
    if not nom.startswith(base + "-"):
        return None
    cle = nom[len(base) + 1:]
    return None if not cle or MEMOIRE_TEMPORAIRE.search(cle) else cle


def slug_poste(cle: str, maison: Path) -> str:
    return slug(str(maison)) + ("" if cle == MAISON_CLE else "-" + cle)


def memoire_poste(cle: str, maison: Path) -> Path:
    return maison / PROJETS / slug_poste(cle, maison) / "memory"


def memoires_poste(maison: Path) -> dict[str, Path]:
    projets = maison / PROJETS
    if not projets.is_dir():
        return {}
    return {cle: d / "memory" for d in sorted(projets.iterdir())
            if (d / "memory").is_dir() and (cle := cle_memoire(d.name, maison))}


def cles_depot(clone: Path) -> list[str]:
    d = clone / MEMOIRES
    return sorted(x.name for x in d.iterdir() if x.is_dir() and (x.name == MAISON_CLE or not MEMOIRE_TEMPORAIRE.search(x.name))) if d.is_dir() else []


# --- skills ----------------------------------------------------------------------------------------------
def nom_relie(nom: str) -> bool:
    """Ce nom peut-il porter un lien ? Ni caché, ni exclu du dépôt, ni propre au poste, et sans caractère que
    `cmd /c mklink` interpréterait (le nom vient du dépôt)."""
    hors = (*DOSSIERS_EXCLUS, *SKILLS_DU_POSTE)
    return not nom.startswith(".") and nom not in hors and not set(nom) & set('&|<>^%!"')


def _sous_dossiers(base: Path) -> list[Path]:
    if not base.is_dir():
        return []
    return sorted(d for d in base.iterdir() if d.is_dir() and nom_relie(d.name))


def skills_clone(clone: Path) -> dict[str, str]:
    """Nom → chemin dans le dépôt (`skills/<nom>` ou `skills/<dossier>/<nom>`) de chaque dossier portant
    `SKILL.md`. Deux homonymes : un seul nom possible à plat, le premier chemin trié l'emporte."""
    sortie: dict[str, str] = {}
    for d in _sous_dossiers(clone / SKILLS):
        if (d / "SKILL.md").is_file():
            sortie.setdefault(d.name, f"{SKILLS}/{d.name}")
            continue
        for s in _sous_dossiers(d):
            if (s / "SKILL.md").is_file():
                sortie.setdefault(s.name, f"{SKILLS}/{d.name}/{s.name}")
    return sortie


def nouveau_skill(clone: Path, nom: str) -> str:
    """Place d'un skill que le dépôt n'a pas : `general/` si le dépôt range ses skills ainsi, sinon à plat."""
    d = clone / SKILLS / CATEGORIE_PAR_DEFAUT
    range_ = d.is_dir() and not (d / "SKILL.md").is_file()
    # `skills/<nom>` est déjà un dossier de rangement : y écrire un SKILL.md ferait disparaître ses skills
    range_ = range_ or any((s / "SKILL.md").is_file() for s in _sous_dossiers(clone / SKILLS / nom))
    return "/".join([SKILLS, CATEGORIE_PAR_DEFAUT, nom] if range_ else [SKILLS, nom])


# --- registre actif sur ce poste -------------------------------------------------------------------------
def dossiers(maison: Path, clone: Path) -> list[tuple[str, Path]]:
    """(chemin dans le dépôt, dossier du poste) des entrées actives, mémoires comprises."""
    sortie = [(d, maison / p) for d, p, r in DOSSIERS if (maison / r).is_dir()]
    if (maison / ".claude").is_dir():
        cles = sorted(set(memoires_poste(maison)) | set(cles_depot(clone)))
        sortie += [(f"{MEMOIRES}/{c}", memoire_poste(c, maison)) for c in cles]
    return sortie


def consignes(maison: Path) -> list[tuple[str, Path, str]]:
    return [(h, maison / f, mode) for h, (f, r, mode) in CONSIGNES.items() if (maison / r).is_dir()]


def specifique(h: str) -> str:
    return f"consignes/{h}.md"


def vers_depot(chemin: Path, maison: Path, clone: Path) -> str | None:
    """Fichier du poste (ou du clone) → chemin dans le dépôt, pour l'historique ; None s'il n'est pas suivi."""
    p = Path(os.path.abspath(chemin))
    for _, pp, _ in (x for x in DOSSIERS if x[0] == SKILLS):  # à plat sur le poste, rangé dans le dépôt
        try:
            parties = p.relative_to(Path(os.path.abspath(maison / pp))).parts
        except ValueError:
            continue
        depot = skills_clone(clone).get(parties[0]) if parties else None
        rel = "/".join([depot, *parties[1:]]) if depot else ""
        return None if not rel or exclu(rel.split("/")) else rel
    for base, prefixe in [(clone, "")] + [(maison / pp, d + "/") for d, pp, _ in DOSSIERS if d != SKILLS]:
        try:
            rel = prefixe + p.relative_to(Path(os.path.abspath(base))).as_posix()
        except ValueError:
            continue
        return None if exclu(rel.split("/")) else rel
    for h, (f, _, _) in CONSIGNES.items():
        if p == Path(os.path.abspath(maison / f)):
            return specifique(h)
    try:
        parties = p.relative_to(Path(os.path.abspath(maison / PROJETS))).parts
    except ValueError:
        return None
    if len(parties) > 2 and parties[1] == "memory" and (cle := cle_memoire(parties[0], maison)):
        return "/".join([MEMOIRES, cle, *parties[2:]])
    return None


# --- parcours (intégration d'un dossier existant, liens de skills) ---------------------------------------
def est_lien(p: Path) -> bool:
    """Lien symbolique ou jonction Windows."""
    return p.is_symlink() or bool(getattr(os.path, "isjunction", lambda _: False)(p))


def cible_directe(p: Path) -> str:
    """Cible écrite dans un lien ou une jonction, sur un seul niveau : un skill du clone peut être lui-même un
    lien vers un autre dépôt, que `realpath` suivrait jusqu'à sortir du clone."""
    try:
        c = os.readlink(p).removeprefix("\\\\?\\")  # préfixe des jonctions Windows
    except OSError:
        return ""
    return os.path.normcase(os.path.abspath(os.path.join(p.parent, c)))


def vise_dans(p: Path, racine: Path) -> bool:
    return est_lien(p) and cible_directe(p).startswith(os.path.normcase(os.path.abspath(racine)) + os.sep)


def parcourir(racine: Path) -> tuple[dict[str, Path], dict[str, Path]]:
    """Fichiers (relatifs à `racine`) hors exclusions, et sous-dossiers installés par lien, jamais suivis."""
    fichiers: dict[str, Path] = {}
    liens: dict[str, Path] = {}
    for d, sous, noms in os.walk(racine, followlinks=False):
        rel_d = Path(d).relative_to(racine).parts
        garde = []
        for s in sorted(sous):
            if s in DOSSIERS_EXCLUS:
                continue
            if est_lien(Path(d) / s):  # INV-SYNCCFG-1 : installé par lien, consigné dans liens.toml, jamais copié
                liens["/".join([*rel_d, s])] = Path(d) / s
            else:
                garde.append(s)
        sous[:] = garde
        for n in sorted(noms):
            p = Path(d) / n
            if NOM_EXCLU.fullmatch(n):
                continue
            if p.is_symlink() and p.is_dir():
                liens["/".join([*rel_d, n])] = p
            elif p.is_file():
                fichiers["/".join([*rel_d, n])] = p
    return fichiers, liens


# --- liens.toml ----------------------------------------------------------------------------------------
def _chaine(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def ecrire_liens(liens: list[dict]) -> bytes:
    """`[[lien]]` triés par chemin : texte stable, donc comparable d'un poste à l'autre."""
    lignes = ["# Dossiers installés par lien symbolique : contenu tenu dans un autre dépôt, jamais copié ici.", ""]
    for x in sorted(liens, key=lambda x: x["chemin"]):
        lignes += ["[[lien]]", *(f"{k} = {_chaine(str(x.get(k) or ''))}" for k in ("chemin", "cible", "depot")), ""]
    return "\n".join(lignes).encode("utf-8")


def lire_liens(donnees: bytes | None) -> list[dict]:
    import tomllib
    try:
        brut = tomllib.loads((donnees or b"").decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        return []
    return [{k: str(x.get(k) or "") for k in ("chemin", "cible", "depot")}
            for x in brut.get("lien", []) if isinstance(x, dict) and x.get("chemin")]


def cible_lisible(p: Path, maison: Path) -> str:
    """Cible d'un lien, `~/…` quand elle est sous le dossier personnel (même forme sur chaque poste)."""
    cib = Path(os.path.realpath(p))
    try:
        return "~/" + cib.relative_to(Path(os.path.realpath(maison))).as_posix()
    except ValueError:
        return str(cib)
