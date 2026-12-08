"""Dossier de travail d'une tâche : la racine du dépôt de code de son projet.

Rôle : un projet du vault déclare son dépôt (clé `depot:` de son `contexte.md`, à défaut la
table `<vault>/_meta/projets-externes.md`, colonnes `| dépôt | casquette | projet |`) ; tout tour
d'une tâche de ce projet ou de ses descendants s'exécute dans ce dossier, pour tous les harnais.
Frontières : lecture du vault, sauf la clé `depot:` d'un `contexte.md` posée depuis l'interface (`poser`) ;
ne lance rien. Le repli (dossier du harnais) reste au moteur.
Invariants portés : INV-DEPOT-1, INV-DEPOT-3, INV-INTEG-2 (clé `integration:`), INV-VAULT-1 (par `fiches`).
"""

from __future__ import annotations

from pathlib import Path

from . import arbre, fiches, langues
from .vault import Conflit, Invalide

TABLE = "_meta/projets-externes.md"


def _table(vault) -> list[tuple[str, str]]:
    """(dépôt, projet) des lignes de la table ; absente ou illisible : vide."""
    try:
        lignes = (vault.racine / TABLE).read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return []
    out = []
    for ligne in lignes:
        cases = [c.strip() for c in ligne.strip().strip("|").split("|")]
        if ligne.lstrip().startswith("|") and len(cases) >= 3 and cases[2] and (":" in cases[0] or cases[0].startswith("/")):
            out.append((cases[0], cases[2]))
    return out


def _existe(chemin: str) -> str | None:
    p = Path(chemin.strip().strip('"')).expanduser()  # INV-DEPOT-3 : « ~ » admis
    return str(p) if p.is_dir() else None


def contextes(vault, ident: str) -> list[tuple[str, dict]]:
    """(conteneur, frontmatter de son `contexte.md`), du conteneur de la tâche vers la casquette.
    Partagé par le dossier de travail (INV-DEPOT-1) et le contrôle requis (INV-CONTROLE-1)."""
    return _remonter(vault, vault.tache(ident).conteneur)


def _remonter(vault, cid: str | None) -> list[tuple[str, dict]]:
    s = arbre.structure(vault, vault.index())
    out = []
    while cid is not None and cid in s.noeuds:
        n = s.noeuds[cid]
        if n.type == "conteneur":
            try:
                fm = vault._lire_meta(vault.racine / n.id / vault.cfg.contexte)[0]
            except OSError:
                fm = {}
            out.append((n.id, fm))
        cid = n.parent
    return out


def dossier_de_travail(vault, ident: str) -> tuple[str | None, str]:
    """INV-DEPOT-1 : (dossier, origine) ; `(None, "")` sans dépôt déclaré ou existant.

    On remonte du conteneur de la tâche vers la casquette : le conteneur le plus proche qui
    déclare un dépôt l'emporte. Un `depot:` qui ne désigne pas un dossier existant est ignoré
    (repli, jamais un tour lancé dans un dossier fantôme)."""
    return _chercher(vault, contextes(vault, ident), str(vault.tache(ident).fm.get("projet") or ""))


def _chercher(vault, conts: list[tuple[str, dict]], projet: str) -> tuple[str | None, str]:
    table = _table(vault)
    for c, fm in conts:
        if (d := fm.get("depot")) and (ok := _existe(str(d))):
            return ok, f"depot: de {c}"
        slug = c.rsplit("/", 1)[-1].casefold()
        for chemin, nom in table:
            if nom.casefold() in (slug, projet.casefold()) and (ok := _existe(chemin)):
                return ok, f"{TABLE} ({nom})"
    return None, ""


def vue_conteneur(vault, cid: str) -> dict:
    """INV-DEPOT-3 : `depot:` propre du conteneur et dossier qu'il hériterait sans lui (ancêtres, table)."""
    conts = _remonter(vault, cid)
    if not conts or conts[0][0] != cid:
        raise Invalide(langues.t("serveur.depot.conteneur_inconnu", conteneur=cid))
    propre = str(conts[0][1].get("depot") or "")
    herite, de = _chercher(vault, [(cid, {}), *conts[1:]], "")  # ce qui vaudrait sans son `depot:`
    return {"conteneur": cid, "depot": propre, "valide": bool(propre and _existe(propre)),
            "herite": herite, "herite_de": de.removeprefix("depot: de ")}


def poser(vault, cid: str, chemin: str, confirmer: bool = False) -> dict | None:
    """INV-DEPOT-3 : pose (ou retire, "") la clé `depot:` du `contexte.md` du conteneur, ligne ciblée (INV-VAULT-1).
    Chemin absolu ou en « ~ », dossier existant ; la racine du disque ou le dossier personnel entier exigent
    `confirmer` (sinon rend `{"confirmer": motif}` sans rien écrire)."""
    p = vault.racine / cid / vault.cfg.contexte
    vue_conteneur(vault, cid)
    if not p.is_file():
        raise Conflit(langues.t("serveur.depot.sans_contexte"))
    chemin = chemin.strip().strip('"')
    if chemin:
        d = Path(chemin).expanduser()
        if not d.is_absolute():
            raise Invalide(langues.t("serveur.depot.absolu"))
        if not d.is_dir():
            raise Invalide(langues.t("serveur.depot.absent", chemin=chemin))
        large = d.resolve() == Path(d.resolve().anchor) or d.resolve() == Path.home().resolve()
        if large and not confirmer:
            return {"confirmer": langues.t("serveur.depot.trop_large", chemin=chemin)}
    fiches.ecrire_atomique(p, fiches.modifier_cles(fiches.lire(p), {"depot": chemin or None}))
    vault._index = None
    return None


def dossier_projet(vault, ident: str) -> str | None:
    """INV-DEPOT-2 : dossier `Projets/<X>/` du vault de la tâche (son CLAUDE.md et ceux de ses ancêtres sont
    alors chargés), à défaut le conteneur existant le plus proche ; None si la tâche n'a pas de conteneur."""
    try:
        ids = [c for c, _ in contextes(vault, ident)]
    except Exception:  # noqa: BLE001 — un vault illisible ne bloque pas le tour : repli sur le dossier du harnais
        return None
    for c in ids:
        parts = c.split("/")
        if parts[0] == "Projets" and len(parts) >= 2 and (p := vault.racine / parts[0] / parts[1]).is_dir():
            return str(p)
    return next((str(p) for c in ids if (p := vault.racine / c).is_dir()), None)


def conf_harnais(vault, conf: dict, ident: str) -> dict:
    """Section `[harnais.<nom>]` dont le `dossier` est celui du dépôt du projet (INV-DEPOT-1), à défaut le
    dossier du projet dans le vault (INV-DEPOT-2) ; un `dossier` posé dans la config l'emporte sur ce repli."""
    d, _ = dossier_de_travail(vault, ident)
    if not d and not conf.get("dossier"):
        d = dossier_projet(vault, ident)
    return {**conf, "dossier": d} if d else conf


def integration(vault, ident: str) -> str | None:
    """INV-INTEG-2 : tâche d'intégration déclarée (`integration:` du `contexte.md`), conteneur le plus proche."""
    for _, fm in contextes(vault, ident):
        if c := str(fm.get("integration") or "").strip():
            return c
    return None
