"""Documents liés : par tâche, les documents qu'elle a créés, modifiés, consultés, ou qu'on y a liés.

Rôle : tenir un registre par tâche (hors du vault), l'alimenter au point unique où le moteur reçoit les événements
d'outils d'un tour (`observer`), par les traces déclarées (`tracer`, et les lignes `## Traces` relues) et par le geste
« Lier un document » ; relever les documents d'une tâche, de sa descendance ou de tout un nœud de l'arbre (projet,
opération, casquette), archives comprises ; ouvrir un document du relevé avec l'application du poste.
Frontières : registre dans `<donnees>/etat/documents/<empreinte>.json` (un fichier par tâche, jamais dans la fiche :
une détection à chaque lecture d'un agent réécrirait la fiche pendant que l'utilisateur l'édite, et le registre
survit à la suppression de la tâche) ; ne crée, ne modifie, ne déplace ni n'efface jamais un document du disque ;
n'ouvre un fichier que par `resultat.ouvrir_systeme`, et seulement s'il figure au relevé.
Invariants portés : INV-DOCS-1, INV-DISQUE-1.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import fnmatch
import hashlib
import json
import logging
import os
import re
import tempfile
import time
import webbrowser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from . import arbre, depot, documents_notes, documents_web, fiches, langues, lecteur, livrables, logbook_files, resultat, sessions
from .vault import Conflit, ErreurOrch, Invalide, NonTrouve

log = logging.getLogger(__name__)

RANG = {"consulte": 0, "cite": 1, "modifie": 2, "cree": 3, "manuel": 4}  # une nature ne descend jamais (le geste humain prime)
MENTION_MAX = 15  # documents cités au début d'un tour ; le reste par `orch documents`
BUDGET_RATTRAPAGE_S, OCTETS_RATTRAPAGE = 2.0, 20_000_000  # INV-DOCS-1 : relecture unique, bornée en temps et en taille
LECTURE = {"Read": "file_path", "NotebookRead": "notebook_path"}
ECRITURE = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
WEB = {"WebFetch": "url", "mcp__navigateur__browser_navigate": "url"}  # pages ouvertes par l'agent (liens web)
FIXES = {"node_modules", "__pycache__", "venv"}  # en plus de tout dossier caché (.git, .claude, .venv…)
off_loop = asyncio.to_thread  # accès disque d'un tour hors de la boucle : un disque réseau muet ne fige pas le serveur (INV-DISQUE-1)
_etat: dict[str, dict] = {}  # par tâche : {"tour", "depot", "dernier"} — remis à zéro à chaque tour


def maintenant() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def cle(chemin: str) -> str:
    return os.path.normcase(os.path.normpath(chemin))


def _depot(vault, ident: str) -> str | None:
    """Dossier de travail de la tâche ; None pour une tâche archivée ou disparue (rien à exclure)."""
    try:
        return depot.dossier_de_travail(vault, ident)[0]
    except ErreurOrch:
        return None


# --- règle « document » ------------------------------------------------------------------------------------

def _sous(p: str, base: str) -> bool:
    b = cle(base)
    return cle(p) == b or cle(p).startswith(b.rstrip(os.sep) + os.sep)


def _temporaires(conf) -> list[str]:
    return conf.temporaires if conf.temporaires is not None else ["/tmp", "/var/tmp", tempfile.gettempdir()]


def est_document(config, chemin: str, racine_vault, dossier_depot: str | None = None, ecrit: bool = False) -> bool:
    """INV-DOCS-1 : extension de contenu, hors dépôt de code, dossier caché, node_modules, temporaire, fichier de pilotage
    (`documents_notes.ecarte` ; `ecrit` : la tâche a écrit le fichier, `contexte.md` compte alors).
    Ne touche pas au disque (aucune lecture : appelée à chaque événement d'outil)."""
    conf = config.documents
    p = os.path.normpath(chemin)
    if not os.path.isabs(p) or os.path.splitext(p)[1].lower().lstrip(".") not in {e.lower().lstrip(".") for e in conf.extensions}:
        return False
    parts = Path(p).parts[1:-1]
    if any(x.startswith(".") or x in FIXES for x in parts) or Path(p).name.startswith("."):
        return False
    if documents_notes.ecarte(config, p, racine_vault, ecrit):
        return False  # INV-DOCS-1 : pilotage et configuration ne sont pas des artefacts
    if _sous(p, str(racine_vault)):
        return True
    if dossier_depot and _sous(p, dossier_depot):
        return False
    if any(_sous(p, t) for t in _temporaires(conf)):
        return False
    return not any(fnmatch.fnmatch(Path(p).as_posix(), m) for m in conf.exclure)


# --- registre ----------------------------------------------------------------------------------------------

def _fichier(config, ident: str) -> Path:
    return config.donnees / "etat" / "documents" / f"{hashlib.sha1(ident.encode('utf-8')).hexdigest()[:16]}.json"


def lire(config, ident: str) -> dict:
    try:
        rec = json.loads(_fichier(config, ident).read_text("utf-8"))
        if rec.get("tache") == ident:
            return rec
    except (OSError, ValueError, AttributeError):
        pass
    return {"tache": ident, "titre": ident, "noeuds": [], "entrees": [], "retires": []}


def _tous(config) -> list[dict]:
    sortie = []
    for f in sorted((config.donnees / "etat" / "documents").glob("*.json")):
        try:
            rec = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("tache"):
            sortie.append(rec)
    return sortie


def _tache(vault, ident: str):
    taches = vault.index()[0]
    return taches.get(ident) or getattr(taches, "archivees", {}).get(ident)


def _noeuds(vault, t) -> list[str]:
    """Tâches ancêtres et nœuds de l'arbre au-dessus de la tâche : l'entrée reste visible dans leurs relevés
    après la suppression de la tâche (INV-DOCS-1)."""
    taches = vault.index()[0]
    parents = vault._parents(taches) if t.id in taches else {}
    chaine, k = [], parents.get(t.id)
    while k and k not in chaine:
        chaine.append(k)
        k = parents.get(k)
    s = arbre.structure(vault)
    n = t.conteneur if t.conteneur in s.noeuds else None
    while n and n not in chaine:
        chaine.append(n)
        n = s.noeuds[n].parent
    return chaine


def _ecrire(moteur, rec: dict) -> None:
    if (t := _tache(moteur.vault, rec["tache"])) is not None:
        rec.update(titre=t.titre, noeuds=_noeuds(moteur.vault, t))
    f = _fichier(moteur.config, rec["tache"])
    f.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(f, json.dumps(rec, ensure_ascii=False, indent=1))


def _noter(rec: dict, chemin: str, nature: str, date: str, auto: bool) -> bool:
    k = cle(chemin)
    if auto and k in {cle(x) for x in rec["retires"]}:
        return False  # retiré à la main : une détection ne le ramène pas
    rec["retires"] = [x for x in rec["retires"] if cle(x) != k]
    for e in rec["entrees"]:
        if cle(e["chemin"]) == k:
            if RANG[nature] <= RANG.get(e["nature"], 0):
                return False
            e.update(nature=nature, date=date)
            return True
    rec["entrees"].append({"chemin": documents_web.stocke(chemin), "nature": nature, "date": date})
    return True


def noter(moteur, ident: str, chemins: list[tuple[str, str]], auto: bool = True, detecte: bool = False) -> bool:
    """Ajoute ou élève (jamais n'abaisse) des entrées `(chemin, nature)` ; écrit et publie seulement si quelque chose change.
    `detecte` : la détection a rempli le registre, la tâche n'a donc plus rien à rattraper (INV-DOCS-1)."""
    rec = lire(moteur.config, ident)
    quand = maintenant()
    change = detecte and not rec.get("detecte")
    if detecte:
        rec["detecte"] = True
    for chemin, nature in chemins:
        change = _noter(rec, chemin, nature, quand, auto) or change
    if change:
        _ecrire(moteur, rec)
        moteur.publier("documents", tache=ident)
    return change


# --- détection : événements d'outils d'un tour ---------------------------------------------------------------

def _absolu(chemin, base: str | None) -> str | None:
    if not isinstance(chemin, str) or not chemin.strip() or "\x00" in chemin:
        return None
    p = os.path.expanduser(chemin.strip())
    if not os.path.isabs(p):
        if not base:
            return None
        p = os.path.join(base, p)
    return os.path.normpath(p)


def _target(brut, base: str | None) -> str | None:
    """Chemin absolu d'un fichier, ou lien web retenu (`documents_web.normaliser`) ; None sinon."""
    if documents_web.est_lien(brut):
        return documents_web.normaliser(brut)
    return _absolu(brut, base)


def _admitted(config, p: str, racine, base: str | None, ecrit: bool) -> bool:
    return documents_web.est_lien(p) or est_document(config, p, racine, base, ecrit)


def _gestes(brut: dict) -> list[tuple[str, str]]:
    """(chemin brut, nature) d'un événement Claude (`tool_use`) ou Codex (`file_change`)."""
    sortie = []
    if brut.get("type") == "assistant":
        for b in (brut.get("message") or {}).get("content") or []:
            if not isinstance(b, dict) or b.get("type") != "tool_use":
                continue
            nom, entree = b.get("name"), b.get("input") if isinstance(b.get("input"), dict) else {}
            if nom in WEB:
                sortie.append((entree.get(WEB[nom]), "consulte"))  # INV-DOCS-1 : page ouverte par l'agent, filtrée par la règle web
            elif nom in LECTURE:
                sortie.append((entree.get(LECTURE[nom]), "consulte"))
            elif nom in ECRITURE:
                sortie.append((entree.get(ECRITURE[nom]), "ecrit" if nom == "Write" else "modifie"))
    item = brut.get("item")
    if isinstance(item, dict) and item.get("type") == "file_change":
        for c in item.get("changes") or []:
            if isinstance(c, dict) and c.get("kind") in ("add", "update"):
                sortie.append((c.get("path"), "cree" if c["kind"] == "add" else "modifie"))
    return sortie


def observer(moteur, ident: str, brut, tour) -> None:
    """Point unique de détection (appelé par le moteur pour chaque événement `outil`). Jamais d'exception vers le tour."""
    try:
        if not isinstance(brut, dict):
            return
        etat = _etat.get(ident)
        if etat is None or etat["tour"] is not tour:
            etat = _etat[ident] = {"tour": tour, "depot": _depot(moteur.vault, ident), "dernier": None}
        if etat["dernier"] is brut:
            return  # un message Claude porte plusieurs blocs : un événement par bloc, un seul examen
        etat["dernier"] = brut
        retenus = []
        for brut_chemin, nature in _gestes(brut):
            p = _target(brut_chemin, etat["depot"])
            if p and _admitted(moteur.config, p, moteur.vault.racine, etat["depot"], nature != "consulte"):
                # Write : l'événement précède l'écriture, donc un fichier encore absent est une création.
                retenus.append((p, nature if nature != "ecrit" else ("modifie" if os.path.exists(p) else "cree")))
        if retenus:
            noter(moteur, ident, retenus, detecte=True)
    except Exception:  # noqa: BLE001 — la détection ne fait jamais échouer un tour
        log.exception("documents liés : événement ignoré (%s)", ident)


_LIEN_MD = re.compile(r"\]\((?:<([^>\n]+)>|([^)\s]+))\)")


def observer_texte(moteur, ident: str, texte: str) -> None:
    """Fichiers cités dans un message de l'agent (lien Markdown, chemin) : existants, sous une racine du lecteur et
    « document » → nature `cite`. Test d'existence des seuls chemins cités, aucun balayage (INV-DOCS-1)."""
    try:
        if not texte or ("/" not in texte and "\\" not in texte):
            return
        racine = Path(moteur.vault.racine)
        bruts = [a or b for a, b in _LIEN_MD.findall(texte)] + [b for b, _ in documents_notes._candidats(texte)]
        depot_t, retenus = _depot(moteur.vault, ident), [(u, "cite") for u in documents_web.extract(texte)]
        for brut in dict.fromkeys(bruts):
            if not (p := documents_notes._resoudre(racine, brut, False)) or not est_document(moteur.config, p, racine, depot_t):
                continue
            try:
                lecteur.resoudre(moteur, p)  # INV-LECTEUR-1 : le serveur seul juge des racines
            except ErreurOrch:
                continue
            retenus.append((p, "cite"))
        if retenus:
            noter(moteur, ident, retenus)
    except Exception:  # noqa: BLE001 — la détection ne fait jamais échouer un tour
        log.exception("documents liés : texte ignoré (%s)", ident)


def _relire(moteur, ident: str, fin: float) -> list[tuple[str, str]] | None:
    """Gestes d'outils de la conversation archivée (journaux du fil) ; None si rien à relire. Bornée en octets et en temps."""
    fichiers = sessions._journaux(moteur.config.donnees, ident)
    if not fichiers:
        return None
    base, retenus, lus = _depot(moteur.vault, ident), [], 0
    for f in fichiers:
        precedente = None
        for ligne in f.read_text("utf-8", errors="replace").splitlines():
            lus += len(ligne)
            if lus > OCTETS_RATTRAPAGE or time.monotonic() > fin:
                return retenus
            if ligne == precedente or '"tool_use"' not in ligne and '"file_change"' not in ligne:
                continue
            precedente = ligne
            try:
                brut = json.loads(ligne)
            except ValueError:
                continue
            for chemin, nature in _gestes(brut) if isinstance(brut, dict) else []:
                p = _target(chemin, base)
                if p and _admitted(moteur.config, p, moteur.vault.racine, base, nature != "consulte"):
                    retenus.append((p, "cree" if nature == "ecrit" else nature))  # un Write rejoué ne dit pas s'il créait
    return retenus


def rattraper(moteur, ident: str, rec: dict, fin: float) -> None:
    """INV-DOCS-1 : une tâche dont la détection n'a jamais rien noté relit UNE fois sa conversation archivée ; `rattrape`
    évite de recommencer. Échec ou absence de journal : silence, registre inchangé."""
    if rec.get("rattrape") or rec.get("detecte") or time.monotonic() > fin:
        return
    try:
        gestes = _relire(moteur, ident, fin)
        if gestes is None:
            return
        quand = maintenant()
        for chemin, nature in gestes:
            _noter(rec, chemin, nature, quand, True)
        rec["rattrape"] = True
        _ecrire(moteur, rec)
    except Exception:  # noqa: BLE001 — le rattrapage ne fait jamais échouer un relevé
        log.exception("documents liés : rattrapage ignoré (%s)", ident)


def consigne(moteur, ident: str) -> str:
    """INV-DOCS-1 : mention de début de tour (consigne du tour, jamais un message du fil) des documents
    liés à la tâche, chemins seuls, 15 au plus ; vide quand il n'y en a pas. Une erreur ne touche jamais le tour."""
    try:
        chemins = [x["chemin"] for x in releve(moteur, ident)["documents"] if x["existe"] is not False]
    except Exception:  # noqa: BLE001
        return ""
    return "\n" + langues.t("serveur.documents.consigne", n=len(chemins), id=ident, chemins=", ".join(chemins[:MENTION_MAX])) if chemins else ""


def tracer(moteur, ident: str, chemins: list[str]) -> None:
    """Documents d'une trace (`orch tracer`) : notés aussi au registre, qui survit à la tâche (INV-TRACE-1, INV-DOCS-1)."""
    d = _depot(moteur.vault, ident)
    retenus = [(p, "modifie") for c in chemins if (p := _absolu(c, str(moteur.vault.racine)))
               and est_document(moteur.config, p, moteur.vault.racine, d)]
    if retenus:
        noter(moteur, ident, retenus)


# --- gestes humains --------------------------------------------------------------------------------------------

def _depuis_saisie(vault, brut: str) -> str:
    v = str(brut or "").strip().splitlines()[0].strip() if str(brut or "").strip() else ""
    if documents_web.est_lien(v):  # lien web : retenu seulement s'il désigne un espace de travail (règle web)
        u = documents_web.normaliser(v) if len(v) <= livrables.LONGUEUR else None
        if not u:
            raise Invalide(langues.t("serveur.documents.lien_refuse"))
        return u
    if v.lower().startswith("file://"):
        v = unquote(urlsplit(v).path)
        if os.name == "nt" and v.startswith("/") and v[2:3] == ":":
            v = v[1:]
    p = _absolu(v, str(vault.racine))
    if not p or len(p) > livrables.LONGUEUR or ".." in Path(v).parts:
        raise Invalide(langues.t("serveur.documents.chemin_invalide"))
    if not os.path.isfile(p):
        raise Invalide(langues.t("serveur.documents.introuvable", chemin=p))
    return p


def lier(moteur, ident: str, brut: str) -> dict:
    """« Lier un document » : chemin saisi ou glissé (`file://…`) ; toute extension, notes du vault comprises."""
    if _tache(moteur.vault, ident) is None:
        raise NonTrouve(langues.t("serveur.vault.tache_inconnue", ident=ident))
    noter(moteur, ident, [(_depuis_saisie(moteur.vault, brut), "manuel")], auto=False)
    return releve(moteur, ident)


def retirer(moteur, ident: str, chemin: str) -> dict:
    """Retire le LIEN (jamais le fichier) ; la détection ne le ramène plus."""
    rec = lire(moteur.config, ident)
    k = cle(chemin)
    if not any(cle(x["chemin"]) == k and x["tache"] == ident for x in releve(moteur, ident, de_tache=True)["documents"]):
        raise NonTrouve(langues.t("serveur.documents.inconnu"))
    rec["entrees"] = [e for e in rec["entrees"] if cle(e["chemin"]) != k]
    rec["retires"] = [*[x for x in rec["retires"] if cle(x) != k], documents_web.stocke(chemin)]
    _ecrire(moteur, rec)
    moteur.publier("documents", tache=ident)
    return releve(moteur, ident)


# --- relevé ----------------------------------------------------------------------------------------------------

def _portee(vault, de: str) -> list:
    taches = vault.index()[0]
    archives = getattr(taches, "archivees", {})
    if de in taches:
        return [taches[k] for k in vault.descendance(de)]
    if de in archives:
        return [archives[de]]
    s = arbre.structure(vault)
    if de not in s.noeuds:
        raise NonTrouve(langues.t("serveur.livrables.noeud_inconnu", ident=de))
    conts = {c for c in s.sous_arbre(de) if s.noeuds[c].type == "conteneur"}
    return [t for t in (*taches.values(), *archives.values()) if t.conteneur in conts]


def _traces(moteur, t, retires: set[str]) -> list[dict]:
    """Documents cités par les lignes `## Traces` de la fiche (traces antérieures au registre comprises)."""
    try:
        texte = fiches.lire(t.chemin)
    except OSError:
        return []
    sortie, d = [], None
    for date, trace, cible in livrables._traces(texte) + livrables._traces(logbook_files.read_log(t.chemin)):
        sortie += [{"chemin": u, "nature": "cite", "date": date} for u in documents_web.extract(f"{cible} {trace}")
                   if cle(u) not in retires]  # liens web cités par la trace
        brut = cible[2:-2] if cible.startswith("[[") else cible
        p = None if documents_web.est_lien(brut) else _absolu(brut, str(moteur.vault.racine))
        if not p or cle(p) in retires:
            continue
        if d is None:
            d = _depot(moteur.vault, t.id) or ""
        if est_document(moteur.config, p, moteur.vault.racine, d or None):
            sortie.append({"chemin": p, "nature": "modifie", "date": date})
    return sortie


def _servir(moteur, e: dict, ident: str, titre: str, supprimee: bool, distant: bool) -> dict:
    p = e["chemin"]
    if documents_web.est_lien(p):  # lien web : jamais lu, ouvert par le navigateur du poste
        return {"chemin": p, "nom": documents_web.title(p), "nature": e["nature"], "date": e["date"], "tache": ident,
                "titre": titre, "supprimee": supprimee, "existe": None, "note": None, "web": True, "domaine": documents_web.domaine(p)}
    racine = str(moteur.vault.racine)
    dans_vault = _sous(p, racine)
    note = Path(os.path.relpath(p, racine)).as_posix() if dans_vault and p.lower().endswith(".md") else None
    existe = os.path.isfile(p) if dans_vault or not distant else None  # INV-LIVRABLES-1 : rien lu hors vault à distance
    return {"chemin": p, "nom": Path(p).name, "nature": e["nature"], "date": e["date"], "tache": ident, "titre": titre,
            "supprimee": supprimee, "existe": existe, "note": note, "web": False}


def _fusion(entrees: list[dict]) -> list[dict]:
    par: dict[str, dict] = {}
    for e in entrees:
        k = cle(e["chemin"])
        if (a := par.get(k)) is None or RANG.get(e["nature"], 0) > RANG.get(a["nature"], 0):
            par[k] = e
    return list(par.values())


def releve(moteur, de: str, distant: bool = False, de_tache: bool = False) -> dict:
    """Documents d'une tâche (et de sa descendance) ou d'un nœud de l'arbre, archives et tâches supprimées comprises,
    du plus récent au plus ancien. `de_tache` : la seule tâche `de`, sans descendance."""
    vault = moteur.vault
    portee = [_tache(vault, de)] if de_tache and _tache(vault, de) else _portee(vault, de)
    connus = {t.id for t in portee}
    groupes, fin = [], time.monotonic() + BUDGET_RATTRAPAGE_S
    for t in portee:
        rec = lire(moteur.config, t.id)
        rattraper(moteur, t.id, rec, fin)
        retires = {cle(x) for x in rec["retires"]}
        d = _depot(vault, t.id)
        citees = documents_notes.cites(moteur, t, retires, lambda p: est_document(moteur.config, p, vault.racine, d, True))
        liens = documents_notes.liens(t, retires)
        groupes.append((t.id, t.titre, False, _fusion(rec["entrees"] + _traces(moteur, t, retires) + citees + liens)))
    if not de_tache:
        taches = vault.index()[0]
        vivantes = set(taches) | set(getattr(taches, "archivees", {}))
        for rec in _tous(moteur.config):  # INV-DOCS-1 : la suppression d'une tâche n'efface pas ses entrées
            if rec["tache"] not in vivantes and rec["tache"] not in connus and de in rec.get("noeuds", []):
                groupes.append((rec["tache"], rec.get("titre") or rec["tache"], True, rec.get("entrees", [])))
    docs, resume = [], []
    for ident, titre, supprimee, entrees in groupes:
        if entrees:
            docs += [_servir(moteur, e, ident, titre, supprimee, distant) for e in entrees]
            resume.append({"id": ident, "titre": titre, "supprimee": supprimee, "n": len(entrees)})
    docs.sort(key=lambda x: (x["date"], x["nom"].casefold()), reverse=True)
    return {"de": de, "documents": docs, "taches": resume, "total": len(docs)}


def ouvrir(moteur, de: str, chemin: str) -> dict:
    """Ouvre un document DU RELEVÉ de `de` (jamais un chemin libre) avec l'application du poste."""
    trouve = next((x for x in releve(moteur, de)["documents"] if cle(x["chemin"]) == cle(chemin)), None)
    if trouve is None:
        raise NonTrouve(langues.t("serveur.documents.inconnu"))
    if documents_web.est_lien(trouve["chemin"]):
        try:
            resultat.ouvrir_systeme(trouve["chemin"], url=True)  # navigateur du poste ; le lien est celui du relevé
        except (OSError, webbrowser.Error) as e:
            raise Conflit(langues.t("serveur.resultat.echec", libelle=trouve["nom"])) from e
        return {"message": langues.t("serveur.documents.ouvert", nom=trouve["nom"])}
    if not trouve["existe"]:
        raise Conflit(langues.t("serveur.documents.introuvable", chemin=trouve["chemin"]))
    if trouve["note"]:
        return {"note": trouve["note"]}  # une note du vault s'ouvre dans GoldenBrain
    p, message = Path(trouve["chemin"]), langues.t("serveur.documents.ouvert", nom=trouve["nom"])
    if p.suffix.lower() in resultat.EXECUTABLES:  # INV-RESULTAT-1 : jamais exécuté d'un clic
        p, message = p.parent, langues.t("serveur.resultat.dossier_a_la_place")
    try:
        resultat.ouvrir_systeme(str(p))
    except (OSError, webbrowser.Error) as e:
        raise Conflit(langues.t("serveur.resultat.echec", libelle=trouve["nom"])) from e
    return {"message": message}
