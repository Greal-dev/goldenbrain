"""Adaptateur Claude Code : lancer un tour en `claude -p`, lire un transcript.

Rôle : traduire le flux `stream-json` en `Evenement`, arrêter l'arbre de processus,
lire `~/.claude/projects/*/<session>.jsonl`.
Frontières : n'écrit pas dans le vault ; une instance par tour.
Invariants portés : INV-COMMANDES-2 (commande native rendue telle que tapée dans le fil) ; INV-EXEC-3 repose sur
l'événement `session` émis tôt ; INV-CONN-1 (fichier des serveurs du tour effacé après lui).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import re
import shutil
import sys
import threading
from contextlib import aclosing
from pathlib import Path
from typing import AsyncIterator

from . import Evenement, Message, distant as _distant, garde_mcp, mcp_tour, suivi as _suivi
from .processus import SESSION_PROPRE, arreter_arbre, ready_stdin, environnement


_VERROU = threading.Lock()
_TRANSCRIPTS: dict[tuple, list[Message]] = {}  # analyses récentes de transcripts (voir `transcript`)


def _instant(texte: str):
    """Date ISO comparable (transcripts en UTC, journaux en heure locale sans fuseau)."""
    try:
        d = dt.datetime.fromisoformat(texte.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone() if d.tzinfo is None else d

LIMITE_LIGNE = 64 * 1024 * 1024  # un événement stream-json dépasse souvent les 64 Ko par défaut


def _resume_outil(bloc: dict) -> str:
    entree = bloc.get("input") or {}
    detail = next((str(v) for v in entree.values() if isinstance(v, str)), "") \
        if isinstance(entree, dict) else ""
    detail = " ".join(detail.split())
    return f"{bloc.get('name', '?')}: {detail[:160]}" if detail else str(bloc.get("name", "?"))


def _blocs(contenu) -> list[dict]:
    if isinstance(contenu, str):
        return [{"type": "text", "text": contenu}]
    return [b for b in contenu or [] if isinstance(b, dict)]


def _texte_du_tour(textes: list[str], resultat: str) -> str:
    """Texte de fin de tour : tous les messages de l'agent quand `result` n'est que le dernier
    d'entre eux (cas réel), sinon `result` seul."""
    if len(textes) > 1 and resultat.strip() == textes[-1].strip():
        return "\n\n".join(textes)
    return resultat


def _contexte(message) -> int | None:
    """Jetons du contexte au dernier appel : entrée + cache lu + cache écrit."""
    u = (message or {}).get("usage") if isinstance(message, dict) else None
    if not isinstance(u, dict):
        return None
    total = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                             "cache_creation_input_tokens"))
    return total or None


def _mesure(brut: dict, contexte, socle) -> dict:
    """Mesure de fin de tour (INV-COMPACT-1) : fenêtre réelle du modèle (`modelUsage.<m>.contextWindow`,
    la plus grande si plusieurs modèles ont servi), socle de la séance, compactage en boucle signalé."""
    fenetres = [v.get("contextWindow") for v in (brut.get("modelUsage") or {}).values() if isinstance(v, dict)]
    fenetres = [f for f in fenetres if isinstance(f, int) and not isinstance(f, bool) and f > 0]
    return {"contexte": contexte, "cout": brut.get("total_cost_usd"), "fenetre": max(fenetres, default=None),
            "socle": socle, "boucle": brut.get("api_error") == "autocompact_thrashing"}


_NOM =re.compile(r"<command-name>/?([\w:-]+)</command-name>")
_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
_SORTIE = re.compile(r"<local-command-stdout>(.*?)</local-command-stdout>", re.S)


def _commande(texte: str) -> str:
    """INV-COMMANDES-2 : le transcript range « /goal x » en balises `<command-…>` ; le fil le rend tel que tapé."""
    if not texte.lstrip().startswith(("<command-name>", "<command-message>")) or not (m := _NOM.search(texte)):
        return texte
    a = _ARGS.search(texte)
    return f"/{m[1]} {a[1].strip() if a else ''}".rstrip()


EFFORTS = ("low","medium", "high", "xhigh", "max")
BRUIT_HARNAIS = ("Stop hook", "<task-notification", "<system-reminder", "[SYSTEM NOTIFICATION",
                 "<local-command", "<command-name", "<command-message", "Caveat: The messages below")


class HarnaisClaude:
    nom = "claude"
    consigne_native = True  # --append-system-prompt
    sait_deriver = True     # --fork-session
    compactage_natif = True  # CLAUDE_AUTOCOMPACT_PCT_OVERRIDE + CLAUDE_CODE_AUTO_COMPACT_WINDOW (claude 2.1.337)
    ordre_compactage = "/compact"

    def __init__(self, conf: dict | None = None):
        conf = conf or {}
        self.commande = conf.get("commande", "claude")
        self.dossier = conf.get("dossier") or str(Path.home())
        self.arguments = list(conf.get("arguments", []))
        # INV-MCP-1 : sans « heritage », le tour ne charge aucun serveur MCP de l'utilisateur.
        self.mcp = "heritage" if conf.get("mcp") == "heritage" else "aucun"
        # INV-CONN-1 : serveurs que la tâche demande (posés par le moteur) et leur fichier du tour.
        self.mcp_serveurs: dict = conf.get("mcp_serveurs") or {}
        self.mcp_dossier = conf.get("mcp_dossier") or ""
        self.mcp_fichier: Path | None = None
        # INV-CONN-3 : liste blanche des outils d'un connecteur déclaré, et son réglage de hook, du tour seul.
        self.mcp_garde: dict = conf.get("mcp_garde") or {}
        self.garde_fichiers: list[Path] = []
        self.garde_reglages: Path | None = None
        self.transcripts = Path(conf.get("transcripts") or Path.home() / ".claude" / "projects")
        self._proc: asyncio.subprocess.Process | None = None
        self.compactage: tuple[float, int] | None = None  # posé par le moteur (INV-COMPACT-1)
        # Exécution dans un codespace (INV-CODESPACE-1) : posé par le moteur, jamais par config.toml.
        self.distant: dict | None = conf.get("distant")
        self.excluded_rules: list[str] = conf.get("excluded_rules") or []  # INV-REGLES-1, posé par le moteur
        # INV-RETOUR-1 : posé par le moteur après « Modifier » ; reprise de la session à ce point.
        self.reprendre_a = ""

    def _argv(self, session: str | None, deriver: bool, consigne: str,
              modele: str = "") -> list[str]:
        exe = self.commande if self.distant else shutil.which(self.commande)
        if not exe:
            raise FileNotFoundError(f"exécutable introuvable : {self.commande}")
        argv = [exe, *self.arguments, "-p", "--output-format", "stream-json", "--verbose"]
        if session:
            argv += ["--resume", session]
            if self.reprendre_a:  # option cachée de claude 2.1.325, vérifiée par essai réel (16/11)
                argv += ["--resume-session-at", self.reprendre_a]
            if deriver or self.reprendre_a:
                argv.append("--fork-session")
        if self.mcp == "aucun":
            argv.append("--strict-mcp-config")  # sans --mcp-config : aucun serveur MCP
            if self.mcp_fichier:
                argv += ["--mcp-config", str(self.mcp_fichier)]
        if self.garde_reglages:  # INV-CONN-3 : le hook de la liste blanche, valable même sous --dangerously-skip-permissions
            argv += ["--settings", str(self.garde_reglages)]
        elif self.excluded_rules:  # un seul --settings : avec la garde, le réglage est dans son fichier
            argv += ["--settings", json.dumps({"claudeMdExcludes": self.excluded_rules})]
        if consigne:
            argv += ["--append-system-prompt", consigne]
        if modele:
            nom, _, effort = modele.partition("@")  # `modèle@effort` (INV-REX-1, INV-ECO-3)
            argv += ["--model", nom] if nom else []
            if effort in EFFORTS:
                argv += ["--effort", effort]
        return argv

    def _dossier_session(self, session: str | None) -> str:
        """INV-DEPOT-2 : une session Claude est liée au dossier où elle est née ; une reprise lance donc
        le tour dans ce dossier (nouveau dossier du projet, sinon dossier personnel d'avant)."""
        if not session or self.distant:
            return self.dossier
        for d in (self.dossier, str(Path.home())):
            if (self.transcripts / re.sub(r"[^A-Za-z0-9]", "-", d) / f"{session}.jsonl").is_file():
                return d
        return self.dossier

    def _env_compactage(self) -> dict[str, str]:
        # INV-COMPACT-1 : pourcentage (plafond déjà converti) ET fenêtre de référence. Sans la seconde,
        # `modelSettings.<modèle>.autoCompactWindow` des réglages de l'utilisateur (400-450 k) sert de
        # base au pourcentage et le seuil passe au-delà de la fenêtre réelle : aucun compactage avant la
        # limite de l'API (essai réel claude 2.1.337, 06/12 : 113 k non compactés à 45 %, compactés
        # avec la fenêtre posée).
        if not self.compactage:
            return {}
        pct, jetons = self.compactage
        return {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": str(max(1, min(100, round(pct)))),
                "CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(round(100 * jetons / pct))}

    async def lancer(self, message: str, *, session: str | None, deriver: bool,
                     consigne: str, env: dict[str, str],
                     modele: str = "") -> AsyncIterator[Evenement]:
        # INV-CONN-1 : la sélection peut porter un secret ; elle ne reste sur disque que le temps du tour.
        if self.mcp == "aucun" and self.mcp_serveurs and self.mcp_dossier:
            self.mcp_fichier = mcp_tour.ecrire(self.mcp_dossier, self.mcp_serveurs)
        if self.mcp_garde and self.mcp_dossier:
            self.garde_fichiers = self._garde_ecrire()
        try:
            async with aclosing(self._tour(message, session=session, deriver=deriver,
                                           consigne=consigne, env=env, modele=modele)) as flux:
                async for ev in flux:
                    yield ev
        finally:
            mcp_tour.effacer(self.mcp_fichier)
            self.mcp_fichier = None
            for fichier in self.garde_fichiers:
                mcp_tour.effacer(fichier)
            self.garde_fichiers, self.garde_reglages = [], None

    def _garde_ecrire(self) -> list[Path]:
        """INV-CONN-3/4 : la liste (autorisés, soumis à l'accord) et le réglage de hook du tour, à 0600 ; effacés en fin de tour.

        Le hook laisse passer la lecture, fait attendre l'accord de la personne pour l'écriture vue, refuse le reste.
        Si le hook ne peut pas tourner (interpréteur absent), la commande sort en 2 : Claude bloque l'appel.
        """
        liste = mcp_tour.ecrire_json(self.mcp_dossier, "garde", {
            "autorises": list(self.mcp_garde.get("autorises", [])), "soumis": list(self.mcp_garde.get("soumis", [])),
            "accords": str(Path(self.mcp_dossier) / "accords")})
        script = Path(__file__).with_name("garde_mcp.py")
        commande = f'"{sys.executable}" "{script}" "{liste}" || exit 2'
        # INV-CONN-4 : le hook attend la personne jusqu'à DELAI_ACCORD ; sans marge, Claude couperait l'attente avant le refus.
        matcheurs = [{"matcher": f"mcp__{s}__.*",
                      "hooks": [{"type": "command", "command": commande, "timeout": garde_mcp.DELAI_ACCORD + 60}]}
                     for s in self.mcp_garde.get("serveurs", [])]
        excluded = {"claudeMdExcludes": self.excluded_rules} if self.excluded_rules else {}
        self.garde_reglages = mcp_tour.ecrire_json(self.mcp_dossier, "reglages",
                                                   {"hooks": {"PreToolUse": matcheurs}, **excluded})
        return [liste, self.garde_reglages]

    async def _tour(self, message: str, *, session: str | None, deriver: bool,
                    consigne: str, env: dict[str, str],
                    modele: str) -> AsyncIterator[Evenement]:
        env = {**env, **self._env_compactage()}  # INV-COMPACT-1 (transmis aussi au codespace)
        argv = await _distant.envelopper(self._argv(session, deriver, consigne, modele),
                                         self.distant, env)
        # Prompt par stdin : un argument casserait sur les citations de la ligne de commande Windows.
        with ready_stdin(message) as stdin:  # INV-EXEC-13
            self._proc = proc = await asyncio.create_subprocess_exec(
                *argv, cwd=self._dossier_session(session),
                env=environnement(env), limit=LIMITE_LIGNE,
                stdin=stdin, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, **SESSION_PROPRE)
        erreurs = asyncio.create_task(proc.stderr.read())
        try:
            vue, conclu, contexte = "", False, None
            # INV-COMPACT-1 : socle = premier contexte d'une séance neuve ou premier après un compactage.
            socle, a_mesurer = None, not session
            ouverts: set[str] = set()  # sous-agents lancés, pas encore revenus (INV-TRAVAUX-1)
            # Tous les textes du tour : un hook de fin de session (ex. « LIAGE TÂCHE ») force un
            # second message après la vraie réponse, et `result` ne porte que le dernier. Les
            # blocs <fiche>, <decoupage>, <avis> se cherchent donc dans le tour entier
            # (parcours réel du 14/11 : découpage rendu, déclaré « insuffisant »).
            textes: list[str] = []
            async for ligne in proc.stdout:
                try:
                    brut = json.loads(ligne)
                except ValueError:
                    continue
                if not isinstance(brut, dict):
                    continue
                if (sid := brut.get("session_id")) and sid != vue:
                    vue = sid
                    yield Evenement("session", session=sid, brut=brut)
                if brut.get("type") == "system" and brut.get("subtype") == "compact_boundary":
                    a_mesurer = True
                if brut.get("type") == "assistant":
                    contexte = _contexte(brut.get("message")) or contexte  # dernier appel = contexte courant
                    if a_mesurer and contexte:
                        socle, a_mesurer = contexte, False
                    for bloc in _blocs((brut.get("message") or {}).get("content")):
                        if bloc.get("type") == "text" and bloc.get("text"):
                            textes.append(bloc["text"])
                            yield Evenement("texte", texte=bloc["text"], brut=brut)
                        elif bloc.get("type") == "tool_use":
                            yield Evenement("outil", texte=_resume_outil(bloc), brut=brut)
                elif brut.get("type") == "result":
                    conclu = True
                    if brut.get("is_error") or brut.get("subtype", "success") != "success":
                        # `errors` porte la cause (« No conversation found with session ID »)
                        # quand `result` est absent : INV-SESSION-1 la reconnaît.
                        cause = (brut.get("result") or "; ".join(map(str, brut.get("errors") or []))
                                 or brut.get("subtype"))
                        yield Evenement("erreur", brut=brut, mesure=_mesure(brut, contexte, socle),
                                        texte=_distant.indice(str(cause), self.distant))
                    else:
                        yield Evenement("fin", session=brut.get("session_id", vue),
                                        texte=_texte_du_tour(textes, str(brut.get("result") or "")),
                                        brut=brut, mesure=_mesure(brut, contexte, socle))
                for ev in _suivi.claude(brut, ouverts):
                    yield ev
            code = await proc.wait()
            stderr = (await erreurs).decode("utf-8", "replace").strip()
            if not conclu:
                yield Evenement("erreur", texte=stderr[-2000:] or f"processus terminé (code {code})")
        finally:
            # Sortie anormale (exception, annulation, générateur abandonné) : pas d'orphelin.
            if proc.returncode is None:
                await self.arreter()
            erreurs.cancel()

    async def arreter(self) -> None:
        proc = self._proc
        if not proc or proc.returncode is not None:
            return
        await arreter_arbre(proc)

    def chemin_transcript(self, session: str) -> str:
        if self.distant:
            return ""
        fichier = next(self.transcripts.glob(f"*/{session}.jsonl"), None) if session else None
        return str(fichier) if fichier else ""

    def transcript(self, session: str, limite: int) -> list[Message]:
        if self.distant:  # transcript resté dans le codespace : les journaux en tiennent lieu
            raise NotImplementedError
        fichier = next(self.transcripts.glob(f"*/{session}.jsonl"), None) if session else None
        if not fichier:
            return []
        # Analyse mémorisée par (fichier, date, taille) : l'ouverture d'une tâche relit son fil plusieurs fois (premier affichage,
        # puis chaque fin de tour) ; un transcript de plusieurs Mo ne se ré-analyse que s'il a changé.
        st = fichier.stat()
        cle = (str(fichier), st.st_mtime_ns, st.st_size)
        if (vu := _TRANSCRIPTS.get(cle)) is None:
            vu = self._analyser(fichier)
            with _VERROU:  # appelé depuis des fils de travail
                while len(_TRANSCRIPTS) >= 4:
                    _TRANSCRIPTS.pop(next(iter(_TRANSCRIPTS)))
                _TRANSCRIPTS[cle] = vu
        return list(vu[-limite:] if limite > 0 else vu)

    @staticmethod
    def _analyser(fichier: Path) -> list[Message]:
        messages: list[Message] = []
        apres_hook = False
        for ligne in fichier.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                brut = json.loads(ligne)
            except ValueError:
                continue
            if isinstance(brut, dict) and brut.get("subtype") == "local_command" and \
                    (sortie := _SORTIE.search(str(brut.get("content") or ""))) and sortie[1].strip():
                # INV-COMMANDES-2 : réponse d'une commande (/context…), rangée hors des messages de l'agent.
                messages.append(Message("assistant", sortie[1].strip(), [], str(brut.get("timestamp") or "")))
                continue
            if not isinstance(brut, dict) or brut.get("type") not in ("user", "assistant"):
                continue
            blocs = _blocs((brut.get("message") or {}).get("content"))
            textes = [_commande(b.get("text", "")) for b in blocs if b.get("type") == "text"]
            outils = [str(b.get("name", "?")) for b in blocs if b.get("type") == "tool_use"]
            if not any(t.strip() for t in textes) and not outils:
                continue  # message fait de seuls tool_result (ou de réflexion) : bruit
            if brut["type"] == "user" and textes[:1] and textes[0].lstrip().startswith(BRUIT_HARNAIS):
                # Messages que le harnais s'adresse à lui-même sous le rôle « utilisateur » : retour
                # de hook, fin d'une commande d'arrière-plan, rappel système. L'utilisateur ne les a pas
                # écrits (constat du 13/11 : un <task-notification> affiché comme son message).
                apres_hook = apres_hook or textes[0].lstrip().startswith("Stop hook")
                continue
            role = "utilisateur" if brut["type"] == "user" else "assistant"
            if role == "utilisateur":
                apres_hook = False
            messages.append(Message(role, "\n".join(textes).strip(), outils,
                                    str(brut.get("timestamp") or ""),
                                    secondaire=apres_hook and role == "assistant"))
        return messages

    def point_de_reprise(self, session: str, texte: str, date: str) -> str:
        """INV-RETOUR-1 : identifiant de l'entrée qui précède le message `texte` dans la session
        (le message le plus proche de `date` s'il revient plusieurs fois), "" si introuvable ou
        si le message ouvre la session (rien à garder : conversation neuve)."""
        if not (chemin := self.chemin_transcript(session)):
            return ""
        fichier = Path(chemin)
        extrait = " ".join(texte.split())[:80]
        quand = _instant(date)
        retenus = []
        for ligne in fichier.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                brut = json.loads(ligne)
            except ValueError:
                continue
            if not isinstance(brut, dict) or brut.get("type") != "user":
                continue
            textes = [b.get("text", "") for b in _blocs((brut.get("message") or {}).get("content"))
                      if b.get("type") == "text"]
            if extrait and extrait in " ".join(" ".join(textes).split()):
                retenus.append(brut)
        if not retenus:
            return ""
        if quand:
            retenus.sort(key=lambda b: abs(((_instant(str(b.get("timestamp") or "")) or quand)
                                            - quand).total_seconds()))
        return str(retenus[0].get("parentUuid") or "")

    def commande_terminal(self, session: str) -> str:
        commande = " ".join([self.commande, *self.arguments, "--resume", session])
        return _distant.commande_terminal(commande, self.distant) if self.distant else commande

    def argv_natif(self, session: str, neuve: bool, consigne: str, modele: str,
                   message: str) -> list[str]:
        """Interface native (INV-NATIF-1) : `claude` interactif sur la session de la tâche — neuve
        (`--session-id`, premier message en argument) ou reprise —, même consigne qu'un tour."""
        argv = [shutil.which(self.commande) or self.commande, *self.arguments,
                "--session-id" if neuve else "--resume", session]
        if consigne:
            argv += ["--append-system-prompt", consigne]
        if modele:
            nom, _, effort = modele.partition("@")  # `modèle@effort` (INV-REX-1, INV-ECO-3)
            argv += ["--model", nom] if nom else []
            if effort in EFFORTS:
                argv += ["--effort", effort]
        return argv + ([message] if message else [])
