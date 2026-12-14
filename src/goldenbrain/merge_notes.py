"""Regrouper plusieurs notes en un document, sur geste humain : brouillon, puis validation ou annulation.

Rôle : `brouillon` assemble le texte d'un document à partir de notes choisies (concaténation sourcée, sans
agent rédacteur) et le garde hors du vault sous `<données>/regroupements/<id>.json` ; `valider` crée le
document dans le vault, range chaque original intact sous `Archives/regroupes/<AAAA-MM-JJ>/<chemin>`,
réécrit les citations de ces originaux vers le document, et trace le geste au journal
`<données>/journal/regroupements.jsonl` ; `annuler` supprime le brouillon, sans rien toucher au vault.
Frontières : lecture de l'index et des fichiers ; écritures sous `notes._ECRITURE` ; une tâche ouverte
(statut dans `statuts_ouverts`) et une note occupée par un tour (`occupe`, INV-ALIGN-2) sont refusées.
Invariants portés : INV-REGRDOC-1 (rien n'est rangé ni réécrit avant validation ; annulable), INV-REGRDOC-2
(citations réécrites vers le document, aucun lien mort ; une source modifiée depuis le brouillon bloque),
INV-SUPPR-2 (rangement, jamais d'effacement ; destination existante refusée, INV-VAULT-2), INV-SUPPR-1
(geste humain, refus d'agent tenu par `api_notes`).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import posixpath
import uuid
from pathlib import Path

from . import fiches, langues, notes
from .vault import Conflit, Invalide, NonTrouve, aujourdhui

ARCHIVES = "Archives/regroupes"
LOG = "regroupements.jsonl"


def _corps(text: str) -> str:
    """Texte sans son frontmatter : le document regroupé ne reprend pas les métadonnées des sources."""
    if text.startswith("---"):
        fin = text.find("\n---", 3)
        if fin != -1:
            return text[fin + 4:].lstrip("\r\n")
    return text


def _verify(vault, pairs: list[tuple[str, Path]], busy) -> None:
    if len(pairs) < 2:
        raise Invalide(langues.t("serveur.regroupement.minimum"))
    rels = [r for r, _ in pairs]
    if len(set(rels)) != len(rels):
        raise Invalide(langues.t("serveur.regroupement.doublon"))
    by_path = {t.chemin: t for t in vault.index()[0].values()}
    for rel, p in pairs:
        notes.est_note(rel)
        if not p.is_file():
            raise NonTrouve(langues.t("serveur.notes.introuvable", chemin=rel))
        if rel.startswith("Archives/"):
            raise Conflit(langues.t("serveur.regroupement.archivee", chemin=rel))
        t = by_path.get(p)
        if t is not None and t.statut in vault.cfg.statuts_ouverts:  # tâche ouverte, en cours ou en file
            raise Conflit(langues.t("serveur.regroupement.tache_ouverte", chemin=rel))
        if t is not None and busy(t.id):
            raise Conflit(langues.t("serveur.notes.seance_en_cours"))


def _charger(brouillons: Path, ident: str) -> dict:
    f = brouillons / f"{ident}.json"
    if not f.is_file():
        raise NonTrouve(langues.t("serveur.regroupement.brouillon_absent", id=ident))
    return json.loads(f.read_text(encoding="utf-8"))


def _quotes(index, vault, srcs: list[str], rel_doc: str, name: str, busy):
    """Notes extérieures qui citent une source, réécrites vers le document : (originaux, modifiées)."""
    root = vault.racine
    originals: dict[str, str] = {}
    rewritten: dict[str, str] = {}
    for src in srcs:
        for f in sorted(index.citing(src) - set(srcs) - {rel_doc}):
            if f.startswith("Archives/") or not (root / f).is_file():
                continue
            if f not in originals:
                originals[f] = fiches.lire(root / f)
                rewritten[f] = originals[f]
            rewritten[f] = notes._renommer_wikilinks(rewritten[f], f, src, name, index.resolve)
    modifiees = {f: t for f, t in rewritten.items() if t != originals[f]}
    by_path = {t.chemin: t for t in vault.index()[0].values()}
    for f in modifiees:  # une note citante occupée par un tour ne se réécrit pas sous lui
        t = by_path.get(root / f)
        if t is not None and busy(t.id):
            raise Conflit(langues.t("serveur.notes.seance_en_cours"))
    return originals, modifiees


def draft(index, vault, pairs: list[tuple[str, Path]], title: str, brouillons: Path, busy) -> dict:
    """Assemble le document à partir des sources et le garde hors du vault (rien n'est rangé)."""
    _verify(vault, pairs, busy)
    name = notes.nom_valide(title)
    dossier = posixpath.dirname(pairs[0][0])
    rel_doc = f"{dossier}/{name}.md" if dossier else f"{name}.md"
    if (vault.racine / rel_doc).exists():
        raise Conflit(langues.t("serveur.notes.destination_existe", chemin=rel_doc))  # INV-VAULT-2
    sections = []
    for rel, p in pairs:
        corps = _corps(fiches.lire(p)).rstrip()
        for other, _ in pairs:  # un lien entre sources devient un lien vers le document
            if other != rel:
                corps = notes._renommer_wikilinks(corps, rel, other, name, index.resolve)
        sections.append(f"## {notes.nom_de(rel)}\n\nSource : `{rel}`\n\n{corps}\n")
    donnee = {
        "id": uuid.uuid4().hex[:12],
        "cree": dt.datetime.now().isoformat(timespec="seconds"),
        "rel": rel_doc,
        "titre": name,
        "texte": f"# {name}\n\n" + "\n".join(sections),
        "sources": [{"chemin": r, "mtime_ns": str(p.stat().st_mtime_ns)} for r, p in pairs],
    }
    brouillons.mkdir(parents=True, exist_ok=True)
    (brouillons / f"{donnee['id']}.json").write_text(json.dumps(donnee, ensure_ascii=False), encoding="utf-8")
    return donnee


def cancel(ident: str, brouillons: Path) -> None:
    _charger(brouillons, ident)  # NonTrouve si absent
    (brouillons / f"{ident}.json").unlink()


def validate(index, vault, ident: str, brouillons: Path, busy, log_dir: Path) -> dict:
    """Crée le document, réécrit les citations vers lui, range les originaux ; tout ou rien."""
    d = _charger(brouillons, ident)
    root = vault.racine
    srcs = [s["chemin"] for s in d["sources"]]
    rel_doc, name = d["rel"], d["titre"]
    with notes._ECRITURE:  # même verrou que les écritures et déplacements de notes
        for s in d["sources"]:  # INV-REGRDOC-2 : une source modifiée depuis le brouillon bloque, nommément
            p = root / s["chemin"]
            if not p.is_file() or str(p.stat().st_mtime_ns) != s["mtime_ns"]:
                raise Conflit(langues.t("serveur.regroupement.source_changee", chemin=s["chemin"]))
        _verify(vault, [(r, root / r) for r in srcs], busy)
        if (root / rel_doc).exists():
            raise Conflit(langues.t("serveur.notes.destination_existe", chemin=rel_doc))
        archives = {s: f"{ARCHIVES}/{aujourdhui().isoformat()}/{s}" for s in srcs}
        if any((root / a).exists() for a in archives.values()):
            raise Conflit(langues.t("serveur.notes.destination_existe", chemin=ARCHIVES))  # INV-VAULT-2
        originals, modifiees = _quotes(index, vault, srcs, rel_doc, name, busy)
        octets = sum((root / s).stat().st_size for s in srcs)
        created = False
        moved: list[tuple[Path, Path]] = []
        facts: list[str] = []
        try:
            notes.creer(index, vault, posixpath.dirname(rel_doc), root / posixpath.dirname(rel_doc),
                        name, d["texte"], creer_dossier=False)
            created = True
            for f, text in modifiees.items():
                fiches.ecrire_atomique(root / f, text)
                facts.append(f)
            for s, a in archives.items():
                q = root / a
                q.parent.mkdir(parents=True, exist_ok=True)
                os.rename(root / s, q)  # rename : échoue si la cible existe
                moved.append((root / s, q))
        except Exception as e:
            for origin, q in reversed(moved):
                os.rename(q, origin)
            for f in facts:
                fiches.ecrire_atomique(root / f, originals[f])
            if created:
                (root / rel_doc).unlink(missing_ok=True)
            raise Conflit(langues.t("serveur.regroupement.echec", erreur=str(e))) from e
        finally:
            vault._index = None
    for f in [rel_doc, *srcs, *modifiees, *archives.values()]:
        if f.lower().endswith(".md"):
            index.maj(f)
    (brouillons / f"{ident}.json").unlink(missing_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    entry = {"quand": dt.datetime.now().isoformat(timespec="seconds"), "qui": "moi",
              "quoi": "regroupement-document", "cible": rel_doc, "sources": srcs,
              "archives": list(archives.values()), "reecrits": sorted(modifiees), "octets": octets}
    with (log_dir / LOG).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"chemin": rel_doc, "archives": list(archives.values()), "reecrits": sorted(modifiees)}
