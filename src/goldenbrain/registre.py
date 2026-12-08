"""Registre d'état d'une tâche : état cumulé et durable, réécrit par l'IA en fin de tour, corrigé par l'humain.

Rôle : lire et écrire l'entrée « Registre d'état » en tête du bloc des notes (version courante et
dernière version écrasée, chacune avec son auteur et sa date) ; analyser le bloc `<registre>` du
dernier message ; composer la consigne de tour ; édition et « Rétablir » par l'humain.
Frontières : pas de HTTP ; écrit par `Vault.reecrire` et `executant._remplacer` (bloc des notes
seul, notes personnelles restituées telles quelles).
Invariants portés : INV-REGISTRE-1, INV-EXECUTANT-2, INV-VAULT-1.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re

from . import executant, fiches, langues

COURANT, PRECEDENT = "registre", "registre-precedent"
LIGNES, CARACTERES = 8, 600  # INV-REGISTRE-1 : un état très synthétique, jamais un journal
_ENTETE = re.compile(r"^<!-- (registre|registre-precedent) (ia|humain) (\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) -->\r?$")
_BLOC = re.compile(r"<registre>(.*?)</registre>", re.S)


def _version(x: dict) -> str:
    return hashlib.sha1(f"{x['auteur']}|{x['quand']}|{x['texte']}".encode("utf-8")).hexdigest()[:12]


def lire(texte: str) -> dict:
    """{COURANT: entrée | None, PRECEDENT: entrée | None} ; entrée = auteur, quand, texte, version."""
    out: dict = {COURANT: None, PRECEDENT: None}
    cle = None
    for ligne in executant.tete(texte):
        if m := _ENTETE.match(ligne):
            cle, out[m.group(1)] = m.group(1), {"auteur": m.group(2), "quand": m.group(3), "lignes": []}
        elif cle:
            out[cle]["lignes"].append(ligne)
    for x in filter(None, out.values()):
        x["texte"] = "\n".join(x.pop("lignes")).strip("\n")
        x["version"] = _version(x)
    return out


def vue(texte: str) -> dict | None:
    etat = lire(texte)
    return {**etat[COURANT], "precedent": etat[PRECEDENT]} if etat[COURANT] else None


def _rendre(cle: str, x: dict | None) -> list[str]:
    if not x:
        return []
    # Une ligne du texte n'est jamais prise pour une borne ni pour un en-tête (INV-EXECUTANT-2).
    return [f"<!-- {cle} {x['auteur']} {x['quand']} -->", *executant._MARQUEUR.sub(r" \1", x["texte"]).split("\n")]


def _poser(vault, ident: str, choisir) -> None:
    """`choisir(etat) -> (courant, precedent)` ou None (rien à écrire) ; seule la tête du bloc change."""
    def f(contenu: str) -> str:
        if (choix := choisir(lire(contenu))) is None:
            return contenu
        return executant._remplacer(contenu, executant.notes(contenu), _rendre(COURANT, choix[0]) + _rendre(PRECEDENT, choix[1]))
    vault.reecrire(ident, f)


def _maintenant() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _garde(courant: dict | None, version: str) -> None:
    # INV-REGISTRE-1 : l'humain écrit sur la version qu'il a lue ; sinon 409, rien n'est écrasé.
    if (courant["version"] if courant else "") != (version or ""):
        from .vault import Conflit
        raise Conflit(langues.t("serveur.registre.conflit"))


def editer(vault, ident: str, texte: str, version: str) -> dict | None:
    """Geste humain : la version courante devient la précédente."""
    texte = executant._texte_net(texte)

    def choisir(etat):
        _garde(etat[COURANT], version)
        if etat[COURANT] and etat[COURANT]["texte"] == texte:
            return None
        return {"auteur": executant.HUMAIN, "quand": _maintenant(), "texte": texte}, etat[COURANT]
    _poser(vault, ident, choisir)
    return vue(fiches.lire(vault.tache(ident).chemin))


def retablir(vault, ident: str, version: str) -> dict | None:
    """Geste humain « Rétablir » : la version précédente redevient courante (au nom de l'humain, donc
    prioritaire pour l'IA) ; la version écartée reste rétablissable."""
    def choisir(etat):
        _garde(etat[COURANT], version)
        if not (prec := etat[PRECEDENT]):
            from .vault import Conflit
            raise Conflit(langues.t("serveur.registre.sans_precedent"))
        return {"auteur": executant.HUMAIN, "quand": _maintenant(), "texte": prec["texte"]}, etat[COURANT]
    _poser(vault, ident, choisir)
    return vue(fiches.lire(vault.tache(ident).chemin))


def borner(texte: str) -> str:
    lignes = [x.rstrip() for x in str(texte or "").replace("\r\n", "\n").split("\n") if x.strip()][:LIGNES]
    s = "\n".join(lignes)
    return s if len(s) <= CARACTERES else s[:CARACTERES - 1].rstrip() + "…"


def proposition(final: str | None) -> str:
    """Dernier bloc `<registre>` du message final, borné ; vide s'il est absent ou vide."""
    blocs = _BLOC.findall(final or "")
    return borner(blocs[-1]) if blocs else ""


def conclure(moteur, ident: str, final: str | None) -> None:
    """Fin de tour réussi : la proposition de l'IA remplace le registre, sauf édition humaine faite
    pendant le tour (version différente de celle vue au départ) : l'humain gagne, la proposition
    est gardée en version précédente. Sans bloc, rien ne change (aucune relance, aucun tour)."""
    vu = moteur.__dict__.setdefault("_registre_vu", {}).pop(ident, None)
    if not (texte := proposition(final)):
        return
    ia = {"auteur": executant.IA, "quand": _maintenant(), "texte": texte}

    def choisir(etat):
        courant = etat[COURANT]
        if courant and courant["texte"] == texte:
            return None
        if courant and courant["auteur"] == executant.HUMAIN and courant["version"] != vu:
            return courant, ia  # INV-REGISTRE-1 : l'édition humaine faite pendant le tour n'est jamais écrasée
        return ia, courant
    _poser(moteur.vault, ident, choisir)


def consigne(moteur, ident: str) -> str:
    """Consigne de tour : rendre le registre en partant du registre actuel, transmis ici."""
    try:
        courant = lire(fiches.lire(moteur.vault.tache(ident).chemin))[COURANT]
    except Exception:  # tâche illisible : la consigne reste utile sans le registre
        courant = None
    actuel = courant["texte"] if courant else "(vide : écris le premier registre)"
    return ("\n\nRegistre d'état : avant ton bloc <fiche>, rends un bloc <registre>…</registre> — l'état "
            f"cumulé et durable de la tâche, {LIGNES} lignes au plus, environ {CARACTERES} caractères : état "
            "actuel, décisions acquises, ce qui reste ouvert ou bloquant, prochaine action. C'est un état, pas un "
            "journal : réécris-le en entier à partir du registre actuel, n'empile pas. Les corrections de "
            "l'utilisateur priment : garde-les, sauf si l'état a objectivement changé. Registre actuel"
            + (" (corrigé par l'utilisateur)" if courant and courant["auteur"] == executant.HUMAIN else "")
            + f" :\n{actuel}")


def amorce(courant: dict) -> str:
    """Bloc de l'amorce quand l'humain a corrigé le registre (INV-EXECUTANT-2 : empreinte changée)."""
    return (f"Registre d'état corrigé par l'utilisateur ({courant['quand']}) — garde ses corrections, sauf "
            f"si l'état a objectivement changé :\n{courant['texte']}")
