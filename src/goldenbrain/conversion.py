"""Transformer une tâche en projet, et un projet vide en tâche, sur place et sans agent.

Rôle : « Transformer en projet » (la tâche devient la conversation du projet né à sa place, ses sous-tâches
en deviennent les tâches) et « Transformer en tâche » (un projet sans enfant redevient une tâche de son parent).
Frontières : écrit par les primitives existantes seulement — `transformations.creer_projet` (création du
conteneur, déplacement des fiches, `contexte.md`), `Vault._deplacer`, `Vault.creer`, `Vault.renommer` ;
ne lance aucun harnais ; le refus « agent au travail » passe par `Moteur.demi_verrou` / `occupation`.
Invariants portés : INV-CONVERSION-1 (conversation gardée, tout ou rien, projet non vide refusé),
INV-VAULT-1 (seules les clés gérées changent), INV-VERROU-1, INV-ARBRE-4 (doublon de nom refusé).
"""

from __future__ import annotations

import posixpath
import re

from . import arbre, fiches, langues, niveaux, pilotage, transformations
from .verrou import Occupee
from .vault import Conflit

ORIGINE = re.compile(r"^Issu de la tâche \[\[[^\]]*\]\]\s*$", flags=re.M)


def description(texte: str) -> str:
    """Corps lisible d'une fiche : sans frontmatter, blocs gérés, titre `# …` ni mention d'origine."""
    corps = re.sub(r"\A# [^\n]*\n*", "", fiches.corps_sans_fiche(texte))
    return ORIGINE.sub("", corps).strip()


def en_projet(moteur, ident: str) -> str:
    """INV-CONVERSION-1 : la tâche devient un projet au même endroit ; rend l'id du conteneur."""
    v = moteur.vault
    t = v.tache(ident)
    if t.pilotage:
        raise Conflit(langues.t("serveur.conversion.deja_projet"))
    try:
        moteur.demi_verrou(ident, False)  # la tâche et sa descendance
    except Occupee as e:
        raise Conflit(str(e)) from None  # INV-CONVERSION-1 : jamais forcé, donc sans `occupee` qui proposerait de forcer
    rel = transformations.creer_projet(v, ident, t.titre, description(fiches.lire(t.chemin)))
    moteur.publier("arbre")
    return rel


def _controler(moteur, cid: str):
    v, cfg = moteur.vault, moteur.vault.cfg
    c = v.conteneur(cid)
    if not c.contexte or cid in (cfg.arrivee, "_meta") or posixpath.dirname(cid) == cfg.casquettes:
        raise Conflit(langues.t("serveur.conversion.pas_un_projet", projet=c.titre))
    taches, conts = v.index()
    s = arbre.structure(v)
    if any(t.conteneur == cid and not t.pilotage for t in taches.values()) \
            or s.noeuds[cid].enfants or any(d.startswith(cid + "/") for d in conts):
        raise Conflit(langues.t("serveur.conversion.projet_non_vide", projet=c.titre))
    p = pilotage.trouver(v, cid)
    dossier = v.racine / cid
    permis = {dossier / cfg.contexte, dossier / "taches"} | ({taches[p].chemin} if p else set())
    if any(x not in permis for x in dossier.rglob("*")):  # aucune note ni pièce perdue
        raise Conflit(langues.t("serveur.conversion.autres_fichiers", chemin=cid))
    if p and (o := moteur.occupation(p)):
        raise Conflit(str(Occupee(o)))  # INV-CONVERSION-1 : jamais forcé
    return c, s, p, dossier


def en_tache(moteur, cid: str) -> str:
    """INV-CONVERSION-1 : un projet sans enfant devient une tâche de son parent ; rend l'id de la tâche.
    Sa conversation (tâche de pilotage), s'il en a une, devient cette tâche ; sinon une tâche neuve naît."""
    v = moteur.vault
    c, s, p, dossier = _controler(moteur, cid)
    parent = transformations._parent(v, s, cid)
    ctx = dossier / v.cfg.contexte
    octets_ctx, desc = ctx.read_bytes(), description(fiches.lire(ctx))
    cas = {"casquette": c.casquette} if c.casquette != "?" else {}
    origine = v.tache(p).chemin if p else None
    octets = origine.read_bytes() if origine else b""
    nouveau, avait = None, (dossier / "taches").is_dir()
    try:
        if p:
            v._deplacer([p], parent, {p: {"parent": None, "nature": None, "pilote": None, **cas}})
            ident, nouveau = p, v.tache(p).chemin
            v.renommer(p, c.titre)
            texte = fiches.lire(nouveau)
            if desc and desc not in texte:
                eol = fiches.fin_de_ligne(texte)
                niveaux.write_task(nouveau, texte.rstrip("\r\n") + eol + eol + desc + eol)
        else:
            ident = v.creer(c.titre, parent, None, desc, cles=cas)
            nouveau = v.tache(ident).chemin
        ctx.unlink()
        if avait:
            (dossier / "taches").rmdir()
        dossier.rmdir()
    except Exception:
        # Tout ou rien : le dossier, son contexte et la conversation retrouvent leurs octets d'origine.
        (dossier / "taches" if avait else dossier).mkdir(parents=True, exist_ok=True)
        ctx.write_bytes(octets_ctx)
        if nouveau and nouveau != origine:
            nouveau.unlink(missing_ok=True)
        if origine:
            origine.write_bytes(octets)
        v._index = None
        raise
    v._index = None
    moteur.publier("arbre")
    return ident
