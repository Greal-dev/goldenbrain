"""Relevé de santé de GoldenBrain pour l'agent ops, calculé par du code et jamais par un modèle.

Rôle : réunir les mesures déjà enregistrées (file, intégrations, portes, échecs, relances, gels, charge,
jetons, plafond par parent, questions posées en double) et nommer les seuils
franchis. Frontières : lecture seule ; n'écrit ni fiche,
ni réglage, ni mesure ; ne rend que des nombres et des identifiants de tâches. Une mesure illisible manque seule au relevé.
Invariant porté : INV-OPS-1.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
from collections import Counter

from . import conso, decisions, etat_main, poste_ram, rangement, temps

log = logging.getLogger("goldenbrain.ops")

WINDOW_H = 24
LISTED = 5
# Seuils au-delà desquels l'agent ops a quelque chose à dire ; en deçà, la routine se tait.
MAX_WAIT_H, MAX_DELIVERY_DAYS, MAX_FAILURES, MAX_FOLLOWUPS = 6, 2, 3, 5
MAX_FREEZES, MAX_HELD, MAX_RED_GATES, MAX_SLOT_MIN = 3, 3, 2, 60
MAX_LOAD_PER_CPU, MIN_FREE_RAM_PCT, MAX_QUOTA_PCT = 1.5, 10, 90


def _age_h(stamp, now: dt.datetime) -> float:
    """Heures écoulées depuis un horodatage ISO ; 0 s'il est absent ou illisible."""
    try:
        return max(0.0, (now - dt.datetime.fromisoformat(str(stamp))).total_seconds() / 3600)
    except (ValueError, TypeError):
        return 0.0


def _signals(rows: list[dict], name: str) -> list[dict]:
    return [r for r in rows if name in (r.get("signaux") or [])]


def _names(ids: list[str]) -> str:
    """Les premiers identifiants entre parenthèses ; le compte, lui, porte sur tous."""
    more = f", et {len(ids) - LISTED} autres" if len(ids) > LISTED else ""
    return f" ({', '.join(ids[:LISTED])}{more})" if ids else ""


# Une section rend (données, seuils [(franchi, phrase)], ligne du relevé) : tout ce qui la concerne tient
# ensemble, et son échec n'emporte qu'elle (INV-OPS-1).
def _queue(engine, rows, now):
    public = engine.file_publique()
    oldest_h, task = max(((_age_h(e.get("depuis"), now), e.get("tache") or "") for e in public["file"]),
                         default=(0.0, ""))
    oldest_h = round(oldest_h, 1)
    waits = [r for r in rows if r.get("type") == "attente"]
    total = lambda key: round(sum(float(r.get(key) or 0) for r in waits) / 3600, 1)  # noqa: E731
    d = {"queued": public["en_file"], "running": len(engine.tours), "held": len(engine.retenus),
         "oldest_h": oldest_h, "oldest_task": task, "waited_h": total("file_s"), "waited_slot_h": total("poste_s")}
    checks = [(oldest_h > MAX_WAIT_H, f"message en file depuis {oldest_h} h ({task})"),
              (d["held"] >= MAX_HELD, f"{d['held']} tâches retenues")]
    line = (f"File : {d['queued']} message(s), {d['running']} tour(s) en cours, {d['held']} tâche(s) retenue(s) ; "
            f"plus ancien {oldest_h} h{_names([task] if task else [])} ; attente cumulée {d['waited_h']} h, "
            f"dont poste {d['waited_slot_h']} h")
    return d, checks, line


def _deliveries(engine, rows, now):
    ctx = etat_main.Contexte(engine)
    waiting = sorted(((round(_age_h(t.fm.get("updated") or t.fm.get("created"), now) / 24, 1), t.id)
                      for t in ctx.taches.values()
                      if engine.vault.ouverte(t) and etat_main.livraison_a_integrer(engine, ctx, t)), reverse=True)
    late = sum(days > MAX_DELIVERY_DAYS for days, _ in waiting)
    d = {"count": len(waiting), "late": late, "oldest": [{"task": i, "days": n} for n, i in waiting[:LISTED]]}
    oldest = ", ".join(f"{x['task']} : {x['days']} j" for x in d["oldest"])
    return (d, [(late, f"{late} livraison(s) à intégrer depuis plus de {MAX_DELIVERY_DAYS} j")],
            f"Livraisons à intégrer : {d['count']}" + (f" ({oldest})" if oldest else ""))


def _gates(engine, rows, now):
    slot = engine.poste.public()
    done = [float(r.get("duree_s") or 0) / 60 for r in rows if r.get("type") == "poste"]
    held = 0
    if slot:  # « depuis » repart à chaque renouvellement, « pris » non
        held = (now.timestamp() - float(slot["pris"])) / 60 if slot.get("pris") else _age_h(slot["depuis"], now) * 60
    d = {"holder": slot["tache"] if slot else "", "held_min": round(held),
         "waiting": len(slot["file"]) if slot else 0, "count": len(done),
         "longest_min": round(max(done, default=0)), "total_min": round(sum(done)),
         "red": len(_signals(rows, "porte_rouge"))}
    checks = [(d["red"] >= MAX_RED_GATES, f"{d['red']} portes rouges en {WINDOW_H} h"),
              (d["held_min"] > MAX_SLOT_MIN, f"poste réservé depuis {d['held_min']} min ({d['holder']})")]
    state = (f"tenu par {d['holder']} depuis {d['held_min']} min, {d['waiting']} en attente"
             if d["holder"] else "libre")
    return d, checks, (f"Portes : {d['count']} réservation(s) rendue(s), la plus longue {d['longest_min']} min, "
                       f"total {d['total_min']} min ; {d['red']} rouge(s) ; poste {state}")


def _failures(engine, rows, now):
    since = (now - dt.timedelta(hours=WINDOW_H)).isoformat(timespec="seconds")
    failed = _signals(rows, "tour_en_echec")  # « interrompu » est un geste humain, pas un échec
    causes = Counter(i.get("cause") or "?" for i in engine.incidents.public() if str(i.get("date") or "") >= since)
    d = {"turns": len(failed), "tasks": sorted({r.get("tache") or "" for r in failed}),
         "interrupted": len(_signals(rows, "interrompu")), "incidents": dict(causes)}
    incidents = sum(causes.values())
    detail = _names([f"{k} {v}" for k, v in causes.items()])
    total = d["turns"] + incidents
    return (d, [(total >= MAX_FAILURES, f"{total} échecs ou incidents en {WINDOW_H} h")],
            f"Échecs : {d['turns']} tour(s){_names(d['tasks'])} ; {d['interrupted']} interrompu(s) ; "
            f"incidents {incidents}{detail}")


def _followups(engine, rows, now):
    d = {"resent": len(_signals(rows, "relance")), "refused": len(_signals(rows, "terminee_refusee")),
         "blocked_since_start": engine.relance_fiche.public().get("bloquees", 0)}
    return (d, [(d["resent"] >= MAX_FOLLOWUPS, f"{d['resent']} relances en {WINDOW_H} h")],
            f"Relances : {d['resent']} ; « terminee » refusées : {d['refused']} ; fiches bloquées depuis le "
            f"démarrage : {d['blocked_since_start']}")


def _freezes(engine, rows, now):
    path = engine.config.donnees / "etat" / "reprises_figees.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    floor = now.timestamp() - WINDOW_H * 3600
    resumed = {i: n for i, rec in state.items() if (n := sum(1 for x in rec.get("t") or [] if x >= floor))}
    frozen = Counter(r.get("portee") for r in rows if r.get("type") == "gel")
    watch = getattr(engine, "vigie", None)  # posée par le serveur, absente d'un moteur seul
    d = {"network": frozen["reseau"], "turns": frozen["tache"], "resumed": sum(resumed.values()),
         "abandoned": sorted(i for i, rec in state.items() if i in resumed and rec.get("abandon")),
         "silent": [a["tache"] for a in watch.alertes()] if watch else []}
    checks = [(d["abandoned"], f"reprise abandonnée :{_names(d['abandoned'])}"),
              (d["network"] + d["resumed"] >= MAX_FREEZES,
               f"{d['network']} gel(s) réseau, {d['resumed']} reprise(s)")]
    return d, checks, (f"Gels : {d['network']} réseau, {d['turns']} tour(s) gelé(s), {d['resumed']} reprise(s) de "
                       f"tâche figée, abandons{_names(d['abandoned']) or ' 0'} ; tours silencieux"
                       f"{_names(d['silent']) or ' 0'}")


def _load(engine, rows, now):
    try:
        load = round(os.getloadavg()[0], 2)
    except (AttributeError, OSError):  # Windows ne la donne pas
        load = None
    memory = poste_ram.mesurer()
    d = {"load": load, "cpus": os.cpu_count() or 1,
         "free_ram_pct": round(100 * memory.libre / memory.total) if memory and memory.total else None}
    free = d["free_ram_pct"]
    checks = [(load is not None and load > MAX_LOAD_PER_CPU * d["cpus"], f"charge {load} pour {d['cpus']} cœurs"),
              (free is not None and free < MIN_FREE_RAM_PCT, f"mémoire libre {free} %")]
    return d, checks, (f"Charge : {load if load is not None else 'non lue'} pour {d['cpus']} cœurs ; mémoire libre "
                       + (f"{free} %" if free is not None else "non lue"))


def _tokens(engine, rows, now):
    meter = conso.Conso(engine.config)
    usage = {days: meter.periode(days) for days in (2, 7)}
    total = lambda models: sum(int(m.get("entree") or 0) + int(m.get("sortie") or 0) for m in models.values())  # noqa: E731
    quotas = [{"harness": h, "window": w.nom, "pct": round(100 * w.part)}
              for h in engine.config.harnais for w in meter.fenetres(h)]
    d = {"two_days": total(usage[2]), "week": total(usage[7]), "quotas": quotas}
    checks = [(q["pct"] >= MAX_QUOTA_PCT, f"quota {q['harness']} {q['window']} à {q['pct']} %") for q in quotas]
    listed = ", ".join(f"{q['harness']} {q['window']} {q['pct']} %" for q in quotas) or "non lus"
    return d, checks, f"Jetons : {d['two_days']} sur 2 jours, {d['week']} sur 7 ; quotas : {listed}"


def _crowded(engine, rows, now):
    found = [{"parent": e["id"], "open": e["ouvertes"]}
             for e in rangement.excedents(engine.vault, engine.config.rangement)]
    listed = ", ".join(f"{c['parent']} ({c['open']})" for c in found[:LISTED]) or "respecté"
    return (found, [(found, f"{len(found)} parent(s) au-dessus du plafond de tâches")],
            f"Plafond de tâches : {listed}")


def _duplicates(engine, rows, now):
    asked: dict[str, list[str]] = {}
    for ident, task in engine.vault.index()[0].items():
        # ni reportée, ni déjà répondue (un tour court ou attend) : seule une question encore posée compte
        if task.statut != engine.vault.retour or temps.reportee(task) or engine.etat_de(ident) in ("en_cours", "en_file"):
            continue
        question = " ".join(decisions.question_de(task)[0].casefold().split())
        if question:
            asked.setdefault(question, []).append(ident)
    groups = sorted(sorted(ids) for ids in asked.values() if len(ids) > 1)
    listed = ", ".join(" = ".join(g) for g in groups[:LISTED]) or "aucune"
    return (groups, [(groups, f"{len(groups)} question(s) posée(s) en double")],
            f"Questions en double : {listed}")


SECTIONS = {"queue": _queue, "deliveries": _deliveries, "gates": _gates, "failures": _failures,
            "followups": _followups, "freezes": _freezes, "load": _load, "tokens": _tokens, "crowded": _crowded,
            "duplicates": _duplicates}


def collect(engine, now: dt.datetime | None = None) -> dict:
    """INV-OPS-1 : le relevé des dernières 24 h, en lecture seule ; `unreadable` nomme les mesures manquantes."""
    now = now or dt.datetime.now()
    since = (now - dt.timedelta(hours=WINDOW_H)).isoformat(timespec="seconds")
    try:
        rows = [r for r in engine.mesures.lire() if str(r.get("date") or "") >= since]
    except Exception as e:  # noqa: BLE001 — les sections qui en dépendent manqueront, pas les autres
        log.warning("relevé : journal des mesures illisible : %s", type(e).__name__)
        rows = None
    report = {"date": now.isoformat(timespec="minutes"), "alerts": [], "lines": [], "unreadable": []}
    for name, section in SECTIONS.items():
        try:
            data, checks, line = section(engine, rows, now)
        except Exception as e:  # noqa: BLE001
            log.warning("relevé : %s illisible : %s", name, type(e).__name__)
            report["unreadable"].append(name)
            continue
        report[name] = data
        report["alerts"] += [text for hit, text in checks if hit]
        report["lines"].append(line)
    return report


def render(r: dict) -> str:
    """Le relevé en texte court, tel que l'agent ops le lit."""
    lines = [f"Relevé du {r['date']} (fenêtre {WINDOW_H} h)",
             "Seuils franchis : " + ("; ".join(r["alerts"]) if r["alerts"] else "aucun"), *r["lines"]]
    if r["unreadable"]:
        lines.append("Mesures illisibles : " + ", ".join(r["unreadable"]))
    return "\n".join(lines)
