"""Harnais : définitions déclaratives, profils, commande, normalisation des sorties.

Un harnais est un agent en ligne de commande lancé sans écran, un tour à la fois.
Ajouter un harnais = ajouter une entrée (ici ou dans `[harnais.<nom>]` de la configuration).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta

from . import plateforme
from .cerveau import Erreur

# commande : argv du premier tour ; reprise : arguments ajoutés pour reprendre une session
# (ou commande_reprise : argv complet) ; autonomie : arguments d'exécution sans demande de permission ;
# entree : arguments mis à la place du prompt quand il est donné sur l'entrée standard.
INTEGRES: dict[str, dict] = {
    "claude": {
        "libelle": "Claude Code", "format": "claude", "verifie": True, "commandes_init": True, "entree": [],
        "modeles": ["fable", "opus", "sonnet", "haiku"],
        "commande": ["claude", "-p", "{prompt}", "--output-format", "stream-json", "--verbose"],
        "autonomie": ["--permission-mode", "bypassPermissions"],
        # pilote : lecture, recherche et commande gb seulement ; aucune écriture de fichier
        # + lecture de la messagerie (chercher, lire, joindre) : jamais d'envoi, de brouillon ni de suppression
        "pilote": ["--permission-mode", "dontAsk", "--allowedTools", "Bash(gb *)", "Bash(gb)", "Read", "Grep",
                   "Glob", "WebSearch", "WebFetch", *(f"mcp__claude_ai_Gmail__{n}" for n in (
                       "search_threads", "get_thread", "get_message", "list_labels", "get_draft",
                       "download_gmail_attachment")),
                   "--disallowedTools", "Edit", "Write", "NotebookEdit"],
        "reprise": ["--resume", "{session}"], "modele": ["--model", "{modele}"],
        # question à part : copie jetable de la session ; retour : reprise à un message passé
        "aparte": ["--fork-session"], "retour": ["--resume-session-at", "{point}"],
    },
    "agy": {
        "libelle": "Antigravity", "format": "agy", "verifie": True,
        "liste_modeles": ["agy", "models"],
        "commande": ["agy", "-p", "{prompt}", "--output-format", "stream-json"],
        "autonomie": ["--dangerously-skip-permissions"],
        "reprise": ["--conversation", "{session}"], "modele": ["--model", "{modele}"],
    },
    "codex": {
        "libelle": "Codex", "format": "codex", "verifie": True, "slash": False, "entree": ["-"],
        "commande": ["codex", "exec", "--json", "--skip-git-repo-check", "{prompt}"],
        "commande_reprise": ["codex", "exec", "resume", "--json", "--skip-git-repo-check",
                             "{session}", "{prompt}"],
        "autonomie": ["--dangerously-bypass-approvals-and-sandbox"], "modele": ["-m", "{modele}"],
    },
    "opencode": {
        "libelle": "OpenCode", "format": "opencode", "verifie": True,
        "liste_modeles": ["opencode", "models"],
        "commande": ["opencode", "run", "--format", "json", "{prompt}"],
        "commande_slash": ["opencode", "run", "--format", "json", "--command", "{commande}", "{arguments}"],
        "autonomie": ["--auto"],
        "reprise": ["--session", "{session}"], "modele": ["-m", "{modele}"],
    },
    "grok": {
        "libelle": "Grok", "format": "generique", "verifie": False,
        "liste_modeles": ["grok", "models"],
        "commande": ["grok", "-p", "{prompt}", "--output-format", "streaming-json"],
        "autonomie": ["--permission-mode", "bypassPermissions"],
        "reprise": ["-r", "{session}"], "modele": ["-m", "{modele}"],
    },
    "pi": {
        "libelle": "Pi", "format": "generique", "verifie": False,
        "commande": ["pi", "-p", "{prompt}", "--mode", "json"],
        "autonomie": [], "reprise": ["--session", "{session}"], "modele": ["--model", "{modele}"],
    },
    "hermes": {
        "libelle": "Hermès", "format": "texte", "verifie": False,
        "commande": ["hermes", "chat", "-Q", "-q", "{prompt}"],
        "autonomie": ["--yolo"], "reprise": ["--resume", "{session}"], "modele": ["-m", "{modele}"],
    },
    "openclaw": {
        "libelle": "OpenClaw", "format": "generique", "verifie": False,
        "commande": ["openclaw", "agent", "--json", "--message", "{prompt}"],
        "autonomie": [], "reprise": ["--session-id", "{session}"], "modele": [],
    },
}

MOTIF_MODELE = r"[\w][\w./:@\[\]-]{0,79}"
MOTIF_LIMITE = re.compile(
    r"usage limit|limit reached|hit your limit|rate.?limit|quota|out of credits|insufficient credit"
    r"|credit balance|too many requests|\b429\b|limite d'usage", re.I)


def sans_accent(texte: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower().strip()


def definition(nom: str, cfg: dict) -> dict:
    d = dict(INTEGRES.get(nom, {}))
    d.update(cfg.get("harnais", {}).get(nom, {}))
    if "commande" not in d:
        raise Erreur(f"harnais inconnu : {nom}")
    d.setdefault("libelle", nom)
    d.setdefault("format", "generique")
    return d


def installe(nom: str, cfg: dict) -> bool:
    try:
        return shutil.which(definition(nom, cfg)["commande"][0]) is not None
    except Erreur:
        return False


def _profils_config(cfg: dict) -> dict:
    if cfg.get("profils"):
        return cfg["profils"]
    return {h: {"harnais": h} for h in INTEGRES if installe(h, cfg)}


def profils(cfg: dict, etat: dict) -> tuple[list[dict], list[str]]:
    """Rend (profils décrits, ordre de repli). Le premier disponible de l'ordre est le défaut."""
    definis = _profils_config(cfg)
    ordre = [p for p in (etat.get("ordre") or cfg.get("ordre") or []) if p in definis]
    ordre += [p for p in definis if p not in ordre]
    maintenant = datetime.now().isoformat(timespec="seconds")
    epuises = {k: v for k, v in (etat.get("epuises") or {}).items() if v > maintenant}
    liste = []
    for ident in ordre:
        p = definis[ident]
        h = p.get("harnais", ident)
        try:
            d = definition(h, cfg)
        except Erreur:
            continue
        liste.append({"id": ident, "libelle": p.get("libelle") or d["libelle"], "harnais": h,
                      "installe": installe(h, cfg), "verifie": bool(d.get("verifie")),
                      "epuise_jusqua": epuises.get(ident), "defaut": False,
                      "repli": p.get("repli", True) is not False})
    defaut = etat.get("defaut")
    dispo = [p for p in liste if p["installe"] and not p["epuise_jusqua"]]
    choisi = next((p for p in dispo if p["id"] == defaut), None) \
        or next((p for p in dispo if p["repli"]), None)
    if choisi is None:
        choisi = next((p for p in liste if p["id"] == defaut), None)
    if choisi:
        choisi["defaut"] = True
    return liste, [p["id"] for p in liste]


def choisir(cfg: dict, etat: dict, demande: str | None = None, exclus=()) -> str:
    liste, _ = profils(cfg, etat)
    dispo = [p for p in liste if p["installe"] and not p["epuise_jusqua"] and p["id"] not in exclus]
    if demande:
        for p in dispo:
            if p["id"] == demande:
                return demande
    for p in dispo:
        if p["defaut"]:
            return p["id"]
    for p in dispo:
        if p["repli"]:      # un profil hors repli ne sert que choisi explicitement
            return p["id"]
    raise Erreur("aucun profil de harnais disponible (non installés ou épuisés)")


def epuiser(cfg: dict, etat_obj, ident: str, jusqua: datetime | None = None) -> str:
    jusqua = jusqua or datetime.now() + timedelta(minutes=cfg["execution"]["repos_minutes"])
    iso = jusqua.isoformat(timespec="seconds")
    etat_obj.modifier(lambda d: d.setdefault("epuises", {}).__setitem__(ident, iso))
    return iso


_MODELES: dict[str, tuple] = {}


def modeles(cfg: dict, ident: str) -> list[dict]:
    """Modèles proposés pour un profil : liste déclarée, ou relevée par la commande du harnais."""
    p = _profils_config(cfg).get(ident)
    if p is None:
        raise Erreur(f"profil inconnu : {ident}")
    nom = p.get("harnais", ident)
    d = definition(nom, cfg)
    liste = [{"id": m, "libelle": m} for m in (p.get("modeles") or d.get("modeles") or [])]
    if not liste and d.get("liste_modeles"):
        cache = _MODELES.get(nom)
        if cache and datetime.now() - cache[0] < timedelta(hours=6):
            return cache[1]
        try:
            r = plateforme.run(d["liste_modeles"], capture_output=True, text=True, timeout=30,
                               stdin=subprocess.DEVNULL)
            for ligne in r.stdout.splitlines():
                ident_m, _, libelle = ligne.strip().partition("\t")
                if re.fullmatch(MOTIF_MODELE, ident_m):
                    liste.append({"id": ident_m, "libelle": libelle.strip() or ident_m})
        except (OSError, subprocess.TimeoutExpired):
            pass
        if liste:
            _MODELES[nom] = (datetime.now(), liste)
    return liste


def commandes(cfg: dict, ident: str, dossier, cwd: str, age_max_h: int = 24) -> dict:
    """Commandes « / » natives du harnais d'un profil : {natif, harnais: [noms]}.

    Pour un harnais qui les annonce à l'initialisation, il est lancé puis arrêté dès cet
    événement, avant tout appel au modèle. Le relevé est gardé un jour dans le dossier d'état.
    """
    p = _profils_config(cfg).get(ident)
    if p is None:
        raise Erreur(f"profil inconnu : {ident}")
    nom = p.get("harnais", ident)
    d = definition(nom, cfg)
    if d.get("slash") is False:
        return {"natif": False, "harnais": []}
    if not d.get("commandes_init"):
        return {"natif": True, "harnais": list(d.get("commandes", []))}
    cache = dossier / f"commandes-{nom}.json"
    try:
        lu = json.loads(plateforme.lire(cache))
        if datetime.now() - datetime.fromisoformat(lu["quand"]) < timedelta(hours=age_max_h):
            return {"natif": True, "harnais": lu["commandes"]}
    except (OSError, ValueError, KeyError):
        pass
    noms: list[str] = []
    try:
        argv, env = construire(cfg, ident, ".")
        proc = plateforme.lancer(argv, cwd=cwd, env={**os.environ, **env}, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                 encoding="utf-8", errors="replace")
        garde = threading.Timer(40, lambda: proc.poll() is None and plateforme.arreter(proc, forcer=True))
        garde.daemon = True
        garde.start()
        try:
            for ligne in proc.stdout:
                try:
                    ev = json.loads(ligne)
                except ValueError:
                    continue
                if isinstance(ev, dict) and ev.get("subtype") == "init":
                    terminal = set(ev.get("terminal_slash_commands") or [])
                    noms = sorted(c for c in ev.get("slash_commands") or [] if c not in terminal)
                    break
        finally:
            garde.cancel()
            if proc.poll() is None:
                plateforme.arreter(proc)
    except (OSError, Erreur):
        pass
    if noms:
        cache.write_text(json.dumps({"quand": datetime.now().isoformat(), "commandes": noms},
                                    ensure_ascii=False), "utf-8")
    return {"natif": True, "harnais": noms}


def construire(cfg: dict, ident: str, prompt: str, session: str | None = None,
               modele: str | None = None, pilote: bool = False,
               aparte: bool = False, point: str | None = None) -> tuple[list[str], dict]:
    """Rend (argv, variables d'environnement propres au profil)."""
    p = _profils_config(cfg).get(ident)
    if p is None:
        raise Erreur(f"profil inconnu : {ident}")
    d = definition(p.get("harnais", ident), cfg)
    if prompt.startswith("-"):
        prompt = "\n" + prompt   # jamais pris pour une option
    nom_commande, arguments = "", ""
    if prompt.startswith("/"):      # commande native du harnais, transmise telle quelle
        if d.get("slash") is False:
            raise Erreur(f"{d['libelle']} n'accepte pas de commande « / » en mode sans écran")
        nom_commande, _, arguments = prompt[1:].partition(" ")
    if nom_commande and d.get("commande_slash"):
        argv = [a for a in d["commande_slash"] if a != "{arguments}" or arguments.strip()]
        argv += list(d.get("reprise", [])) if session else []
    elif session and d.get("commande_reprise"):
        argv = list(d["commande_reprise"])
    else:
        argv = list(d["commande"]) + (list(d.get("reprise", [])) if session else [])
    argv += list(d["pilote"] if pilote and d.get("pilote") else d.get("autonomie", []))
    modele = modele or p.get("modele")
    if modele and not re.fullmatch(MOTIF_MODELE, modele):
        raise Erreur(f"nom de modèle invalide : {modele}")
    if modele:
        argv += list(d.get("modele", []))
    argv += list(p.get("args", []))
    if session and point:
        argv += [a.replace("{point}", point) for a in d.get("retour", [])]
    if session and aparte:
        argv += list(d.get("aparte", []))
    argv = [a.replace("{commande}", nom_commande).replace("{arguments}", arguments.strip()) for a in argv]
    argv = [a.replace("{prompt}", prompt).replace("{session}", session or "")
            .replace("{modele}", modele or "") for a in argv]
    env = {k: os.path.expanduser(str(v)) for k, v in (p.get("env") or {}).items()}
    for variable, cle in (p.get("secrets") or {}).items():
        commande = [a.replace("{cle}", cle) for a in cfg["execution"]["secret"]]
        try:
            r = plateforme.run(commande, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Erreur(f"secret « {cle} » illisible : {e}")
        if r.returncode != 0 or not r.stdout.strip():
            raise Erreur(f"secret « {cle} » introuvable")
        env[variable] = r.stdout.strip()
    return argv, env


LIGNE_MAX_WINDOWS = 30_000      # CreateProcess refuse une ligne de commande de 32 767 caractères


def par_entree(d: dict, argv: list[str]):
    """(argv, entrée standard) : sous Windows, un message trop long pour la ligne de commande passe par l'entrée."""
    if not plateforme.WINDOWS or len(subprocess.list2cmdline(argv)) <= LIGNE_MAX_WINDOWS:
        return argv, None
    if "entree" not in d:
        raise Erreur(f"message trop long pour {d['libelle']} sous Windows : raccourcissez-le, ou changez de profil")
    i = max(range(len(argv)), key=lambda n: len(argv[n]))
    entree = tempfile.TemporaryFile()
    entree.write(argv[i].encode("utf-8", "replace"))
    entree.seek(0)
    return argv[:i] + d["entree"] + argv[i + 1:], entree


# --- Normalisation des sorties ----------------------------------------------

def _court(valeur, n: int = 160) -> str:
    s = valeur if isinstance(valeur, str) else json.dumps(valeur, ensure_ascii=False)
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1] + "…"


def _outil(nom: str, entree) -> dict:
    detail = ""
    if isinstance(entree, dict):
        for cle in ("command", "file_path", "path", "pattern", "query", "url", "description", "prompt"):
            if entree.get(cle):
                detail = _court(entree[cle])
                break
        else:
            detail = _court(entree) if entree else ""
    elif entree:
        detail = _court(entree)
    return {"t": "outil", "texte": f"{nom} {detail}".strip()}


class Normaliseur:
    """Transforme les lignes de sortie d'un harnais en événements communs.

    Événements rendus : session{id}, texte, outil, erreur, brut, limite{jusqua?}.
    """

    def __init__(self, fmt: str):
        self.fmt = fmt
        self._tampon = ""          # texte en cours (formats à fragments)
        self.dernier_texte = ""

    def ligne(self, brute: str) -> list[dict]:
        brute = brute.rstrip("\n")
        if not brute.strip():
            return []
        d = None
        if self.fmt != "texte" and brute.lstrip().startswith("{"):
            try:
                d = json.loads(brute)
            except ValueError:
                d = None
        if not isinstance(d, dict):
            if self.fmt == "texte":
                return self._textes([{"t": "texte", "texte": brute}])
            return [{"t": "brut", "texte": _court(brute, 400)}]
        try:
            evs = getattr(self, "_" + self.fmt, self._generique)(d)
        except (KeyError, TypeError, AttributeError):
            evs = [{"t": "brut", "texte": _court(brute, 400)}]
        return self._textes(evs)

    def fin(self) -> list[dict]:
        if self._tampon.strip():
            t, self._tampon = self._tampon, ""
            return self._textes([{"t": "texte", "texte": t.strip()}])
        return []

    def _textes(self, evs):
        for e in evs:
            if e["t"] == "texte" and e["texte"].strip():
                self.dernier_texte = e["texte"]
        return [e for e in evs if e["t"] != "texte" or e["texte"].strip()]

    def _claude(self, d):
        t = d.get("type")
        evs = []
        if t == "system" and d.get("subtype") == "init":
            evs.append({"t": "session", "id": d["session_id"]})
        elif t == "assistant":
            if d.get("uuid") and not d.get("parent_tool_use_id"):     # point de retour possible
                evs.append({"t": "point", "id": d["uuid"]})
            for bloc in d["message"].get("content", []):
                if bloc.get("type") == "text":
                    evs.append({"t": "texte", "texte": bloc["text"]})
                elif bloc.get("type") == "tool_use":
                    evs.append(_outil(bloc.get("name", "outil"), bloc.get("input")))
        elif t == "result":
            if d.get("session_id"):
                evs.append({"t": "session", "id": d["session_id"]})
            if d.get("is_error"):
                evs.append({"t": "erreur", "texte": _court(d.get("result") or d.get("subtype") or "erreur", 600)})
        elif t == "rate_limit_event":
            info = d.get("rate_limit_info", {})
            if info.get("status") == "rejected":
                ev = {"t": "limite"}
                if info.get("resetsAt"):
                    ev["jusqua"] = datetime.fromtimestamp(info["resetsAt"]).isoformat(timespec="seconds")
                evs.append(ev)
        return evs

    def _agy(self, d):
        e = d.get("event")
        if e == "init":
            return [{"t": "session", "id": d["conversation_id"]}]
        if e == "step_update":
            s = d["step_update"]
            evs = []
            if s.get("step_type") == "agent_response":
                self._tampon += s.get("text_delta", "")
                if s.get("state") == "DONE":
                    evs.append({"t": "texte", "texte": self._tampon.strip()})
                    self._tampon = ""
            elif s.get("step_type") != "user_input" and s.get("state") in ("ACTIVE", "DONE"):
                detail = s.get("title") or s.get("command") or s.get("tool_name") or ""
                if s.get("state") == "ACTIVE" or not detail:
                    evs.append({"t": "outil", "texte": f"{s.get('step_type', 'étape')} {_court(detail)}".strip()})
            return evs
        if e == "result":
            r = d["result"]
            if r.get("status") != "SUCCESS":
                return [{"t": "erreur", "texte": _court(r.get("error") or r.get("response") or r.get("status"), 600)}]
            return []
        return self._generique(d)

    def _codex(self, d):
        t = d.get("type", "")
        if t == "thread.started":
            return [{"t": "session", "id": d["thread_id"]}]
        if t in ("item.started", "item.completed"):
            item = d.get("item", {})
            genre = item.get("type")
            if genre == "agent_message" and t == "item.completed":
                return [{"t": "texte", "texte": item.get("text", "")}]
            if genre == "command_execution" and t == "item.started":
                return [_outil("commande", {"command": item.get("command", "")})]
            if genre in ("file_change", "mcp_tool_call", "web_search") and t == "item.completed":
                return [_outil(genre, item.get("changes") or item.get("tool") or item.get("query"))]
            if genre == "error":
                return [{"t": "erreur", "texte": _court(item.get("message", ""), 600)}]
            return []
        if t in ("error", "turn.failed"):
            message = d.get("message") or (d.get("error") or {}).get("message") or "échec"
            return [{"t": "erreur", "texte": _court(message, 600)}]
        return []

    def _opencode(self, d):
        evs = []
        if d.get("sessionID"):
            evs.append({"t": "session", "id": d["sessionID"]})
        t, part = d.get("type"), d.get("part") or {}
        if t == "text":
            evs.append({"t": "texte", "texte": part.get("text", "")})
        elif t == "tool_use":
            evs.append(_outil(part.get("tool", "outil"), (part.get("state") or {}).get("input")))
        elif t == "error":
            err = d.get("error") or {}
            evs.append({"t": "erreur", "texte": _court((err.get("data") or {}).get("message") or err, 600)})
        return evs

    def _generique(self, d):
        evs = []
        for cle in ("session_id", "sessionID", "sessionId", "thread_id", "conversation_id"):
            if isinstance(d.get(cle), str):
                evs.append({"t": "session", "id": d[cle]})
                break
        if d.get("type") == "error" or d.get("event") == "error":
            evs.append({"t": "erreur", "texte": _court(d.get("message") or d.get("error") or d, 600)})
            return evs
        texte = None
        message = d.get("message")
        if isinstance(message, dict) and message.get("role", "assistant") == "assistant":
            contenu = message.get("content")
            if isinstance(contenu, str):
                texte = contenu
            elif isinstance(contenu, list):
                texte = "".join(b.get("text", "") for b in contenu if isinstance(b, dict))
        elif d.get("type") in ("text", "assistant", "message", "result", "final", None):
            for cle in ("text", "content", "response", "result", "output"):
                if isinstance(d.get(cle), str):
                    texte = d[cle]
                    break
        if texte and texte.strip() != self.dernier_texte.strip():
            evs.append({"t": "texte", "texte": texte})
        return evs
