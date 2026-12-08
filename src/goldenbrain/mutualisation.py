"""Mutualisation des tâches d'un périmètre en tâche unique : aperçu, geste, reprise, « Défaire ».

Rôle : une fois, à l'activation, ranger les tâches existantes du périmètre — closes, faites, abandonnées : une
entrée datée du journal chacune ; à faire, en cours : une ligne « à faire » de la tâche unique ; en attente de
retour : la rubrique « Questions en attente » en tête de la tâche unique — puis déplacer chaque fiche, telle
quelle, dans `<conteneur>/archives/taches/`. Ne touche jamais une tâche dont un tour est actif, une routine, une
tâche permanente ou de pilotage, l'intégration (`integration:` ou cible d'un lien `alimente`), une tâche ouverte
menée par l'humain, ni une tâche ouverte d'opération ou de pilotage : elles restent, listées dans l'aperçu.
Frontières : journal de l'opération dans `<donnees>/etat/mutualisation/` (plan, octets d'avant, étapes faites) ;
écrit la tâche unique et le journal en une passe, puis déplace (`os.rename`, jamais d'écrasement) ; ne lance
aucun tour.
Invariants portés : INV-UNIQUE-2, INV-VAULT-1 (fiche déplacée octet pour octet), INV-VAULT-2 (aucune
destruction), INV-EXEC-5 (geste humain, gardé par la route).
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import re

from . import depot, executant, fiches, langues, lignes, liens, rangement, tache_unique
from .vault import ARCHIVES, Conflit, Invalide, aujourdhui

QUESTIONS = "Questions en attente"  # nom de structure stable (comme « Traces ») : relu pour l'idempotence
GARDEES = ("routine", "permanente", "pilotage")  # natures jamais archivées


def _fichier(moteur, perim: str):
    return moteur.config.donnees / "etat" / "mutualisation" / f"{hashlib.sha1(perim.encode()).hexdigest()[:16]}.json"


def _lire_op(moteur, perim: str) -> dict | None:
    try:
        op = json.loads(_fichier(moteur, perim).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return op if isinstance(op, dict) and op.get("perimetre") == perim else None


def _ecrire_op(moteur, op: dict) -> None:
    f = _fichier(moteur, op["perimetre"])
    f.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(f, json.dumps(op, ensure_ascii=False, indent=1))


def _empreinte(chemin) -> str:
    try:
        return hashlib.sha256(chemin.read_bytes()).hexdigest()
    except OSError:
        return ""


def _exiger(moteur, perim: str) -> str:
    """Tâche unique du périmètre, qui doit déclarer lui-même `tache-unique` (409 sinon)."""
    vault = moteur.vault
    if tache_unique.perimetre(vault, perim) != perim or not (u := tache_unique.unique(vault, perim)):
        raise Conflit(langues.t("serveur.unique.pas_active"))
    return u


# --- aperçu --------------------------------------------------------------------------------------------------
def _motif_garde(moteur, t, integrations: set[str], alimentees: set[str]) -> str:
    """Raison pour laquelle la tâche reste (« » : elle est mutualisée)."""
    if moteur.etat_de(t.id) != "inactif":
        return "tour"
    if (nature := str(t.fm.get("nature") or "")) in GARDEES:
        return nature
    if t.id in integrations or t.id in alimentees:
        return "integration"
    if executant.humain(t) and moteur.vault.ouverte(t):
        return "humain"
    if t.statut not in lignes.FERMEES and rangement.non_technique(
            t.titre, fiches.corps_sans_fiche(fiches.lire(t.chemin)), t.fm.get("genre")):
        return "hors_developpement"
    return ""


def _date(t) -> str:
    v = t.fm.get("updated") or t.fm.get("created")
    return v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else (str(v)[:10] if re.match(r"\d{4}-\d{2}-\d{2}", str(v or "")) else aujourdhui().isoformat())


def plan(moteur, perim: str, u: str | None) -> dict:
    """Classement des tâches du périmètre (la tâche unique et sa descendance exceptées)."""
    from . import decisions  # import tardif : decisions -> moteur
    vault = moteur.vault
    taches = vault.index()[0]
    garde = set(vault.descendance(u)) if u else set()
    # cible d'un lien `alimente`, même depuis une fiche déjà archivée : une seconde passe la laisse aussi
    alimentees = {c for t in (*taches.values(), *getattr(taches, "archivees", {}).values()) for c in liens.ids(t.fm, "alimente")}
    perims: dict[str, str | None] = {}
    integrations: set[str] = set()
    sortie: dict = {"archiver": [], "convertir": [], "questions": [], "laisser": [], "comptes": {}}
    for k, t in taches.items():
        if t.conteneur not in perims:
            perims[t.conteneur] = tache_unique.perimetre(vault, t.conteneur)
            if perims[t.conteneur] == perim and (i := depot.integration(vault, k)):
                integrations.add(i)
        if perims[t.conteneur] != perim or k in garde:
            continue
        sortie["comptes"][t.statut or "?"] = sortie["comptes"].get(t.statut or "?", 0) + 1
        ref = {"id": k, "titre": t.titre, "statut": t.statut}
        if motif := _motif_garde(moteur, t, integrations, alimentees):
            sortie["laisser"].append({**ref, "motif": motif})
            continue
        genre = ("archiver" if t.statut in lignes.FERMEES else "questions" if t.statut == vault.retour else "convertir")
        rel = t.chemin.relative_to(vault.racine).as_posix()
        vers = f"{t.conteneur}/{ARCHIVES}/taches/{t.chemin.name}" if t.conteneur else f"{ARCHIVES}/taches/{t.chemin.name}"
        sortie[genre].append({**ref, "de": rel, "vers": vers, "date": _date(t), "stem": t.chemin.stem,
                              "resume": tache_unique._premiere_phrase(t.fiche.get("resultat") or t.fiche.get("fait")),
                              "question": decisions.question_de(t)[0] if genre == "questions" else ""})
    # une intégration découverte après l'une de ses alimentantes reste quand même
    for genre in ("archiver", "convertir", "questions"):
        for r in [r for r in sortie[genre] if r["id"] in integrations]:
            sortie[genre].remove(r)
            sortie["laisser"].append({k: r[k] for k in ("id", "titre", "statut")} | {"motif": "integration"})
    return sortie


def apercu(moteur, perim: str) -> dict:
    u = _exiger(moteur, perim)
    p = plan(moteur, perim, u)
    op = _lire_op(moteur, perim)
    return {"perimetre": perim, "tache": u, **p, "etat": (op or {}).get("etat", "")}


def etat(moteur, perim: str) -> dict:
    """Pour l'en-tête du projet : dernière opération et possibilité de la défaire."""
    op = _lire_op(moteur, perim)
    if not op:
        return {"etat": "", "annulable": False}
    return {"etat": op.get("etat", ""), "date": op.get("date", ""), "total": len(op.get("items", [])),
            "annulable": _annulable(moteur, op) == ""}


# --- geste ---------------------------------------------------------------------------------------------------
def _inserer_questions(texte: str, nouvelles: list[str]) -> str:
    """Rubrique « Questions en attente » en tête du corps (sous le titre) ; complétée si elle existe déjà."""
    if not nouvelles:
        return texte
    if re.search(rf"^## {QUESTIONS}\r?$", texte, re.M):
        for q in nouvelles:
            texte = fiches.ajouter_a_section(texte, QUESTIONS, q)
        return texte
    eol = fiches.fin_de_ligne(texte)
    corps = fiches.decouper(texte)[3]
    m = re.search(r"^# [^\r\n]*", corps, re.M)
    pos = len(texte) - len(corps) + (m.end() if m else 0)
    bloc = eol.join(["", "", f"## {QUESTIONS}", *(fiches._une_ligne(q) for q in nouvelles)])
    return texte[:pos] + bloc + texte[pos:]


def _ecrire_entrees(moteur, perim: str, u: str, items: list[dict]) -> None:
    """Une passe sur la tâche unique et une sur le journal ; un lien déjà présent n'est pas répété (reprise)."""
    vault = moteur.vault
    tache_unique.ajouter_entrees(vault, perim, [tache_unique.entree(i["titre"], i["date"], i["resume"], lien=f"[[{i['stem']}]]")
                                               for i in items if i["genre"] == "archiver"])

    def transformer(texte: str) -> str:
        liste = fiches.lire_lignes(texte)
        presents = {x["lien"] for x in liste}
        jour = aujourdhui().isoformat()
        liste += [{"fait": False, "texte": lignes._texte(i["titre"]), "date": jour, "auteur": "moi", "lien": f"[[{i['stem']}]]"}
                  for i in items if i["genre"] == "convertir" and f"[[{i['stem']}]]" not in presents]
        texte = fiches.ecrire_lignes(texte, liste)
        qs = [f"- {i['question'] or i['titre']} — [[{i['stem']}]]" for i in items
              if i["genre"] == "questions" and f"[[{i['stem']}]]" not in texte]
        return fiches.modifier_cles(_inserer_questions(texte, qs), {"updated": aujourdhui()})
    vault.reecrire(u, transformer)


def mutualiser(moteur, perim: str) -> dict:
    """INV-UNIQUE-2 : idempotent (rien à ranger = rien d'écrit) ; une opération interrompue reprend son plan."""
    vault = moteur.vault
    u = _exiger(moteur, perim)
    journal = tache_unique.chemin_journal(vault, perim)
    op = _lire_op(moteur, perim)
    if not op or op.get("etat") != "en_cours":
        p = plan(moteur, perim, u)
        items = [{**r, "genre": g, "fait": False} for g in ("archiver", "convertir", "questions") for r in p[g]]
        if not items:
            return {"etat": (op or {}).get("etat") or "rien", "total": 0, "laissees": len(p["laisser"])}
        op = {"perimetre": perim, "tache": u, "etat": "en_cours", "date": dt.datetime.now().isoformat(timespec="seconds"),
              "avant": {"tache": base64.b64encode(vault.tache(u).chemin.read_bytes()).decode(),
                        "journal": base64.b64encode(journal.read_bytes()).decode() if journal.is_file() else None},
              "items": items}
        _ecrire_op(moteur, op)  # le plan d'abord : une coupure reprend là où elle s'est arrêtée
    _ecrire_entrees(moteur, perim, u, op["items"])
    for i in op["items"]:
        if i["fait"]:
            continue
        de, vers = vault.racine / i["de"], vault.racine / i["vers"]
        if de.is_file():
            if vers.exists():  # INV-VAULT-2 : jamais d'écrasement
                raise Conflit(langues.t("serveur.unique.destination_prise", chemin=i["vers"]))
            vers.parent.mkdir(parents=True, exist_ok=True)
            os.rename(de, vers)  # INV-VAULT-1 : déplacée telle quelle, frontmatter compris
        i["fait"] = True
        _ecrire_op(moteur, op)
    vault._index = None
    op.update(etat="faite", apres={"tache": _empreinte(vault.tache(u).chemin), "journal": _empreinte(journal)})
    _ecrire_op(moteur, op)
    moteur.publier("arbre")
    return {"etat": "faite", "total": len(op["items"]), "laissees": len(plan(moteur, perim, u)["laisser"])}


def _annulable(moteur, op: dict) -> str:
    """« » si l'opération se défait encore ; sinon la clé du motif."""
    if op.get("etat") != "faite":
        return "pas_faite"
    vault = moteur.vault
    try:
        chemin_u = vault.tache(op["tache"]).chemin
    except Exception:
        return "ecrite"
    journal = tache_unique.chemin_journal(vault, op["perimetre"])
    if (_empreinte(chemin_u), _empreinte(journal)) != (op["apres"]["tache"], op["apres"]["journal"]):
        return "ecrite"  # une écriture nouvelle (ligne, entrée, réponse) : la défaire la perdrait
    if any((vault.racine / i["de"]).exists() for i in op["items"] if i["fait"]):
        return "occupee"
    return ""


def defaire(moteur, perim: str) -> dict:
    """INV-UNIQUE-2 : tant qu'aucune écriture n'a suivi, chaque fiche revient à sa place et la tâche unique
    comme le journal retrouvent leurs octets d'avant."""
    vault = moteur.vault
    op = _lire_op(moteur, perim)
    if not op:
        raise Invalide(langues.t("serveur.unique.rien_a_defaire"))
    if motif := _annulable(moteur, op):
        raise Conflit(langues.t(f"serveur.unique.defaire_{motif}"))
    chemin_u = vault.tache(op["tache"]).chemin
    journal = tache_unique.chemin_journal(vault, perim)
    for i in reversed(op["items"]):
        de, vers = vault.racine / i["de"], vault.racine / i["vers"]
        if vers.is_file():
            os.rename(vers, de)
            for d in (vers.parent, vers.parent.parent):
                if d.is_dir() and not any(d.iterdir()):
                    d.rmdir()  # dossier d'archives vide : il n'apparaît plus
    fiches.ecrire_atomique(chemin_u, base64.b64decode(op["avant"]["tache"]).decode("utf-8", errors="surrogateescape"))
    if op["avant"]["journal"] is not None:
        fiches.ecrire_atomique(journal, base64.b64decode(op["avant"]["journal"]).decode("utf-8", errors="surrogateescape"))
    vault._index = None
    op["etat"] = "defaite"
    _ecrire_op(moteur, op)
    moteur.publier("arbre")
    return {"etat": "defaite", "total": len(op["items"])}
