"""Journal d'usage : gestes et interactions consignés localement pour une analyse ultérieure.

Rôle : un événement par geste (écran quitté, clic, geste d'API, retour arrière) ajouté à
`<donnees>/etat/usage/usage-AAAA-MM.jsonl` (rotation mensuelle), purge par période, résumé lu par `orch usage`.
Frontières : n'écrit que dans son dossier d'état (jamais dans le vault ni le dépôt, rien ne quitte le poste) ;
les délais des tours se lisent dans `mesures.jsonl` (INV-COMPACT-1), sans second journal.
Invariants portés : INV-USAGE-1 (journal local, append-only, champs en liste blanche ; réglage « desactive » :
rien n'est écrit), INV-USAGE-2 (le contenu d'une interaction n'entre au journal que sous « gestes_contenu »).
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)
MODES = ("desactive", "gestes", "gestes_contenu")
TEXT_FIELDS = ("src", "ecran", "methode", "cible")
CHAMPS_ENTIERS = ("statut", "duree_ms", "taille", "longueur")
GESTURE = re.compile(r"^[\w ./:{}()\-]{1,120}$")
CONTENT_LIMIT = 4000
LOT_MAX = 200
ORIGINS = ("interface", "serveur")


@dataclass
class ConfigUsage:
    mode: str = "desactive"  # `[usage] mode` : défaut = rien n'est consigné (config.exemple.toml)

    def __post_init__(self):
        if self.mode not in MODES:
            raise ValueError(f"[usage] mode « {self.mode} » inconnu (attendu : {', '.join(MODES)})")


def _integer(v) -> int | None:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if n >= 0 else None


def clean(e, origin: str, mode: str, now: datetime) -> dict | None:
    """Ligne propre d'un événement, ou None. Liste blanche : aucun champ inconnu n'entre au journal."""
    if not isinstance(e, dict) or not isinstance(e.get("geste"), str) or not GESTURE.match(e["geste"]):
        return None
    out = {"t": now.isoformat(timespec="seconds"), "origine": origin, "geste": e["geste"]}
    for c in TEXT_FIELDS:
        if isinstance(e.get(c), str) and e[c]:
            out[c] = e[c][:80]
    for c in CHAMPS_ENTIERS:
        n = _integer(e[c]) if c in e and not isinstance(e[c], bool) else None
        if n is not None:
            out[c] = min(n, 10**9)
    if mode == "gestes_contenu" and isinstance(e.get("contenu"), str):  # INV-USAGE-2
        out["contenu"] = e["contenu"][:CONTENT_LIMIT]
    return out


def _line(text: str) -> dict | None:
    try:
        d = json.loads(text)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


class UsageLog:
    def __init__(self, data: Path, mode: str = "desactive"):
        self.dossier = Path(data) / "etat" / "usage"
        self.setting = Path(data) / "etat" / "usage.json"
        self.mode = self._lire_mode(mode)

    def _lire_mode(self, default: str) -> str:
        try:
            m = json.loads(self.setting.read_text(encoding="utf-8")).get("mode")
        except (OSError, ValueError, AttributeError):
            m = None
        return m if m in MODES else default  # le réglage posé dans l'interface prime sur config.toml

    def adjust(self, mode: str) -> str:
        self.mode = mode
        self.setting.parent.mkdir(parents=True, exist_ok=True)
        self.setting.write_text(json.dumps({"mode": mode}), encoding="utf-8")
        return self.mode

    def record(self, events: list, origin: str) -> int:
        """Ajoute les événements valides, un fichier par mois. Retourne le nombre consigné."""
        if self.mode == "desactive":
            return 0
        now = datetime.now()
        by_month: dict[str, list[str]] = {}
        for e in events[:LOT_MAX]:
            own = clean(e, origin if origin in ORIGINS else "interface", self.mode, now)
            if own:
                by_month.setdefault(own["t"][:7], []).append(json.dumps(own, ensure_ascii=False))
        try:
            self.dossier.mkdir(parents=True, exist_ok=True)
            for month, lines in by_month.items():
                with open(self.dossier / f"usage-{month}.jsonl", "a", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
        except OSError as e:
            log.warning("usage non consigné : %s", e)
            return 0
        return sum(len(v) for v in by_month.values())

    def lire(self, since: int) -> list[dict]:
        limit = (datetime.now() - timedelta(days=since)).isoformat(timespec="seconds")
        sortie = []
        for f in sorted(self.dossier.glob("usage-*.jsonl")):
            if f.name[6:13] < limit[:7]:
                continue  # mois entier antérieur à la période
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                d = _line(line)
                if d and str(d.get("t", "")) >= limit:
                    sortie.append(d)
        return sortie

    def purge(self, days: int) -> int:
        """Retire les événements plus anciens que `jours` ; supprime les fichiers vidés. Retourne le nombre retiré."""
        limit = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
        removed = 0
        for f in sorted(self.dossier.glob("usage-*.jsonl")):
            kept = []
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                d = _line(line)
                if d and str(d.get("t", "")) >= limit:
                    kept.append(line)
                else:
                    removed += 1
            if kept:
                tmp = f.with_suffix(".tmp")
                tmp.write_text("\n".join(kept) + "\n", encoding="utf-8")
                tmp.replace(f)
            else:
                f.unlink()
        return removed


def measure_api(usage_log: UsageLog):
    """Middleware : un événement par geste d'API non lu (POST, PUT, PATCH, DELETE), identifié par le gabarit
    de sa route (« POST /api/taches/{tache_id}/lancer »), sans identifiant concret ni corps de requête."""

    async def measure(request, call):
        path = request.url.path
        if request.method == "GET" or not path.startswith("/api/") or path.startswith("/api/usage") \
                or usage_log.mode == "desactive":
            return await call(request)
        debut = time.perf_counter()
        response = await call(request)
        template = getattr(request.scope.get("route"), "path", None) or "hors-route"
        usage_log.record([{"geste": f"{request.method} {template}", "methode": request.method,
                            "statut": response.status_code, "duree_ms": (time.perf_counter() - debut) * 1000,
                            "taille": request.headers.get("content-length")}], "serveur")
        return response

    return measure


def _moyenne(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def _tours(measurements: Path) -> tuple[list[float], list[float]]:
    """Durées des tours (`duree_s`) et attentes en file (`file_s`), lues dans le journal de mesure des tours."""
    durations, files = [], []
    try:
        lines = measurements.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return durations, files
    for line in lines:
        d = _line(line)
        if not d:
            continue
        if d.get("type") == "attente" and isinstance(d.get("file_s"), (int, float)):
            files.append(float(d["file_s"]))
        elif not d.get("type") and isinstance(d.get("duree_s"), (int, float)):
            durations.append(float(d["duree_s"]))
    return durations, files


def resumer(usage_log: UsageLog, since: int) -> dict:
    """Matière de l'analyse : gestes, écrans, parcours, délais, frictions, Manager (lecture seule)."""
    ev = usage_log.lire(since)
    gestures = Counter(e["geste"] for e in ev)
    ecrans = [e for e in ev if e["geste"] == "ecran"]
    visites = Counter(e.get("ecran", "?") for e in ecrans)
    passees: dict[str, list[float]] = {}
    for e in ecrans:
        if isinstance(e.get("duree_ms"), int):
            passees.setdefault(e.get("ecran", "?"), []).append(e["duree_ms"] / 1000)
    suite = [e.get("ecran", "?") for e in ecrans]
    route = Counter(f"{a} → {b}" for a, b in zip(suite, suite[1:]))
    api: dict[str, list[float]] = {}
    for e in ev:
        if e.get("origine") == "serveur" and isinstance(e.get("duree_ms"), (int, float)):
            api.setdefault(e["geste"], []).append(float(e["duree_ms"]))
    durations, files = _tours(usage_log.dossier.parent / "mesures.jsonl")
    manager = Counter({g: n for g, n in gestures.items() if re.search(r"manager|proposition|accepter|refuser", g, re.I)})
    return {
        "depuis_jours": since,
        "evenements": len(ev),
        "gestes": gestures.most_common(15),
        "ecrans": [{"ecran": k, "visites": n, "duree_moy_s": _moyenne(passees.get(k, []))} for k, n in visites.most_common(10)],
        "parcours": route.most_common(10),
        "api_delais": sorted(
            [{"geste": g, "appels": len(v), "duree_moy_ms": _moyenne(v)} for g, v in api.items()],
            key=lambda x: -(x["duree_moy_ms"] or 0))[:10],
        "tours": {"nombre": len(durations), "duree_moy_s": _moyenne(durations), "attente_file_moy_s": _moyenne(files)},
        "frictions": {"retours_arriere": gestures.get("retour", 0),
                      "annulations_relances": sum(n for g, n in gestures.items() if re.search(r"annul|relanc", g, re.I))},
        "manager": manager.most_common(10),
    }
