"""Documents liés — classement « importants » ou « autres » (INV-DOCS-1).

Rôle : répartir les documents du relevé en deux sections. « Importants » : ce que la tâche a créé, modifié ou livré, ce
qu'on a lié à la main, les documents bureautiques cités, et les pages web de travail. « Autres » : images, journaux,
fichiers techniques ou temporaires, sorties d'outils, et tout ce qui n'a été que consulté. La règle est pure (sans E/S) ;
un geste humain (`classify`) peut promouvoir ou rétrograder un document, et ce choix persiste dans le registre de la tâche.
Frontières : ne touche ni au relevé ni au disque ; `report` enveloppe `documents.releve` sans la modifier ; `classify`
passe par le registre de `documents` et ne crée ni n'efface aucun fichier.
Invariants portés : INV-DOCS-1.
"""

from __future__ import annotations

import os

from . import documents, langues
from .vault import NonTrouve

MAIN, OTHER = "importants", "autres"
SECTIONS = (MAIN, OTHER)
# Extensions qui ne sont jamais des documents de travail (images, journaux, fichiers techniques, temporaires).
TECHNICAL = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".heic", ".ico",
    ".log", ".out", ".err",
    ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".lock", ".xml", ".map", ".py", ".js", ".ts", ".sh",
    ".db", ".sqlite", ".pyc", ".tmp", ".bak", ".cache",
}
# Extensions bureautiques : citées par une tâche, elles comptent comme documents de travail.
OFFICE = {
    ".doc", ".docx", ".odt", ".rtf", ".xls", ".xlsx", ".ods", ".csv", ".ppt", ".pptx", ".odp", ".key", ".pdf",
    ".md", ".txt",
}


def section_of(nature: str, path: str, web: bool, forced: str | None = None) -> str:
    """Section d'un document. Ordre des règles (la première qui tient gagne) :
    1. choice humain persistant (`forced`) ; 2. lien posé à la main → importants ;
    3. lien web : importants sauf s'il n'a été que consulté ; 4. fichier technique ou image → autres ;
    5. consulté seulement → autres ; 6. créé ou modifié → importants ;
    7. cité par la fiche → importants si bureautique, autres sinon."""
    if forced in SECTIONS:
        return forced
    if nature == "manuel":
        return MAIN
    if web:
        return OTHER if nature == "consulte" else MAIN
    if os.path.splitext(path)[1].lower() in TECHNICAL or nature == "consulte":
        return OTHER
    if nature in ("cree", "modifie"):
        return MAIN
    return MAIN if os.path.splitext(path)[1].lower() in OFFICE else OTHER


def report(engine, requester: str, remote: bool = False) -> dict:
    """`documents.releve` enrichi de la section de chaque document (`classe`) et du compte par section (`compte`)."""
    r = documents.releve(engine, requester, remote)
    forced = {}
    for t in r["taches"]:
        for k, v in documents.lire(engine.config, t["id"]).get("classes", {}).items():
            forced[(t["id"], k)] = v
    for x in r["documents"]:
        x["classe"] = section_of(x["nature"], x["chemin"], x["web"], forced.get((x["tache"], documents.cle(x["chemin"]))))
    r["compte"] = {c: sum(1 for x in r["documents"] if x["classe"] == c) for c in SECTIONS}
    return r


def classify(engine, ident: str, path: str, choice: str) -> dict:
    """Promeut ou rétrograde un document lié à la tâche `ident` ; le choice persiste dans son registre. Le document
    doit figurer au relevé de la tâche (comme pour `retirer`)."""
    rec = documents.lire(engine.config, ident)
    k = documents.cle(path)
    if not any(documents.cle(x["chemin"]) == k for x in documents.releve(engine, ident, de_tache=True)["documents"]):
        raise NonTrouve(langues.t("serveur.documents.inconnu"))
    rec.setdefault("classes", {})[k] = choice
    documents._ecrire(engine, rec)
    engine.publier("documents", tache=ident)
    return report(engine, ident)
