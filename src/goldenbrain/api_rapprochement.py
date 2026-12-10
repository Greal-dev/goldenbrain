"""Routes du rapprochement avant création : tâches proches, compléter une tâche, mesure, groupe.

Rôle : brancher `rapprochement` sur l'API ; `creer` est le corps de POST /api/taches (garde de
rapprochement, puis création, au besoin dans un groupe neuf) ; POST /api/conteneurs crée un
groupe seul ; `api.py` est plafonné à 500 lignes.
Frontières : aucune ressemblance calculée ici (module `rapprochement`) ; la création reste `Moteur.creer`.
Invariants portés : INV-RAPPROCHEMENT-1 (409 + `candidates` sur correspondance forte, sauf `forcer`),
INV-RAPPROCHEMENT-2 (un complément est une création évitée), INV-INTEG-2 (lien d'office vers l'intégration),
INV-PLAFOND-1 (un agent ne lève le rangement que par `hors_rangement`), INV-PLAFOND-3 (pour un humain, l'écart
de nature est une `suggestion` de la réponse 201, appliquée après coup par POST /api/taches/{id}/ranger), INV-LIEN-3 (suggestions à lier,
calculées à la demande ; lien vers une note écrit dans la section « Notes liées » du corps, frontmatter intact),
INV-UNIQUE-1 (sous un périmètre en tâche unique, la création devient une ligne de la tâche unique), INV-UNIQUE-2.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import identite_agent, etiquettes, executant, fiches, langues, liens, notes, rangement, rapprochement, rattachement, recent, responsabilites, tache_unique, transformations
from .api_temps import CorpsGroupe
from .vault import Conflit, Invalide, NonTrouve, exiger_description

SECTION_NOTES = "Notes liées"  # nom de structure stable (comme « Traces ») : ne dépend pas de la langue réglée


class CorpsNote(BaseModel):
    cible: str  # `[[Nom]]`, nom ou chemin d'une note du vault


class CorpsRanger(BaseModel):
    groupe: str  # titre du regroupement proposé par la `suggestion`


class CorpsComplement(BaseModel):
    texte: str
    titre: str = ""  # titre de la demande d'origine : relie le complément au refus qui l'a précédé
    de: str | None = None
    sauts: int = 0


def _groupe_existant(vault, titre: str, parent: str | None, conteneur: str | None) -> str | None:
    """Tâche ouverte de même titre (casse et accents ignorés) directement sous `parent` (ou à la racine du projet)."""
    from .recherche import normaliser  # import tardif : `recherche` importe `vault`
    taches = vault.index()[0]
    parents = vault._parents(taches)
    voulu = normaliser(titre)
    return next((k for k, t in taches.items() if vault.ouverte(t) and normaliser(t.titre) == voulu
                 and (parents[k] == parent if parent else parents[k] is None and t.conteneur == conteneur)), None)


def _regroupement(moteur, groupe: str, titre: str, genre: str, parent: str | None, conteneur: str | None) -> str:
    """Regroupement ouvert de même titre sous `parent` (jamais de doublon), sinon créé ; rend son identifiant."""
    if existant := _groupe_existant(moteur.vault, groupe, parent, conteneur):  # INV-PLAFOND-2
        return existant
    ident = moteur.creer(groupe, langues.t("serveur.rangement.groupe_description", titre=titre), conteneur, parent)
    # INV-PLAFOND-2 : le regroupement porte la nature et l'exécution par tâche (sinon un réglage
    # `regroupee` du projet ferait travailler la coquille vide, la tâche restant « à faire »).
    moteur.vault.modifier(ident, {"genre": genre or None, "execution": "par_tache"})
    return ident


def ranger(moteur, ident: str, groupe: str) -> None:
    """INV-PLAFOND-3 : range après coup une tâche sous un regroupement (réutilisé s'il existe)."""
    vault = moteur.vault
    t = vault.tache(ident)
    parent = vault._parents(vault.index()[0])[ident]
    cible = _regroupement(moteur, groupe, t.titre, rangement.nature_de(t), parent, t.conteneur)
    rattachement.appliquer(vault, moteur.config.rangement, moteur.occupation, [ident], cible)
    moteur.publier("arbre")


def creer(moteur, tache, c, source: str | None):
    """POST /api/taches. `source` : tâche de l'agent appelant (en-tête de `orch`), jamais candidate."""
    mesure = rapprochement.Mesure(moteur.config.donnees)
    origine = source or (c.de if c.de not in (None, "", "orch") else None)  # tâche de l'agent appelant
    if not c.conteneur and not c.parent and origine:  # B2 : sans projet dit, celui de la tâche courante
        try:
            c.conteneur = moteur.vault.tache(origine).conteneur
        except NonTrouve:
            pass
    hors_ligne = tache_unique.ecartee(moteur.vault, c)  # INV-UNIQUE-1 : opération ou pilotage reste une tâche
    if (ligne := tache_unique.router(moteur, c, origine)) is not None:  # INV-UNIQUE-1 : une demande, une ligne
        return ligne
    agent = bool(c.de or source)
    mots = [etiquettes.normaliser(x) for x in c.etiquettes]
    if agent and (inconnue := next((m for m in mots if m not in etiquettes.connues(
            moteur.vault.index()[0], moteur.etiquettes)), None)):  # INV-ETIQUETTE-2 : refus avant toute création
        raise Invalide(langues.t("serveur.etiquettes.agent_inconnue_creation", mot=inconnue))
    ng = c.nouveau_groupe
    if not c.forcer:
        if agent and (held := responsabilites.tenues(moteur.vault, c.titre, exclude=(source, c.de))):
            # INV-RESP-1 : une tâche ouverte tient déjà ce sujet ; l'agent lui demande (`orch demander`), il n'en double pas une.
            mesure.refus(c.titre, held)
            return JSONResponse(status_code=409, content={
                "detail": langues.t("serveur.api_rapprochement.tient_sujet", ids=", ".join(x["id"] for x in held)),
                "candidates": held})
        cands = rapprochement.proches(moteur.vault, c.titre, c.description, ng.dans if ng else c.conteneur,
                                      exclure=(c.parent, source, c.de), etiquettes=mots)
        if rapprochement.forte(cands):
            mesure.refus(c.titre, cands)
            return JSONResponse(status_code=409, content={
                "detail": langues.t("serveur.api_rapprochement.proche"), "candidates": cands})
    if c.genre and not rangement.valide(c.genre):
        raise Invalide(langues.t("serveur.rangement.nature_inconnue", genre=c.genre))
    genre = rangement.valide(c.genre) or hors_ligne or rangement.deduire(c.titre, c.description)  # INV-NATURE-1
    # B3 : pour un agent, `forcer` (--nouvelle) ne lève que la proximité ; le rangement se dérogue par
    # `hors_rangement`. L'interface (ni `de` ni en-tête) garde un `forcer` complet : dérogation humaine.
    # INV-PLAFOND-1, INV-NATURE-1 ; un groupe neuf (`ng`) est vide : rien à y ranger autrement.
    suggestion = None
    if not (c.hors_rangement if agent else c.forcer) and not c.groupe and not ng:
        rang = rangement.propositions(moteur.vault, moteur.config.rangement, c.titre, c.description,
                                      c.conteneur, c.parent, genre)
        # INV-UNIQUE-1 : à côté de la tâche unique (développement), le mélange est voulu, même pour un agent.
        if rang and rang["raison"] == "nature" and (not agent or hors_ligne):
            # INV-PLAFOND-3 : la déduction de nature se trompe trop pour bloquer un humain ; elle suggère.
            suggestion = {"genre": rang["genre"], "groupe": rang["propositions"][-1]["titre"]}
        elif rang:
            return JSONResponse(status_code=409, content={
                "detail": langues.t(f"serveur.api_rapprochement.rangement_{rang['raison']}",
                                    ouvertes=rang["ouvertes"], plafond=rang["plafond"]), "rangement": rang})
    if agent:  # créée par un agent (corps `de` ou en-tête de `orch`)
        c.description = exiger_description(c.description, "tâche")
    if ng:  # ponytail: si la création de la tâche échoue ensuite, le groupe vide reste (inoffensif, réutilisable)
        c.conteneur, c.parent = transformations.creer_conteneur(moteur.vault, ng.dans, ng.nom), None
        moteur.publier("arbre")
    parent, conteneur = c.parent, c.conteneur
    if c.groupe:  # le regroupement demandé naît sous le parent ; la tâche s'y range
        parent = _regroupement(moteur, c.groupe, c.titre, genre, parent, conteneur)
    ident = moteur.creer(c.titre, c.description, conteneur, parent, c.lancer,
                         c.harnais, c.modele, c.echeance, c.priorite, c.mission, c.but)  # INV-BUT-1
    if genre := (rangement.valide(c.genre) if c.groupe else genre):  # INV-PLAFOND-2 : sous un regroupement, jamais la nature déduite
        moteur.vault.modifier(ident, {"genre": genre})
    if c.executant and not agent:  # INV-EXECUTANT-1 : « Garder pour moi » — posé avant tout tour, `lancer` est alors faux
        executant.poser(moteur, ident, c.executant)
    if not agent:
        recent.entrer(moteur.vault, ident)  # INV-RECENT-1 : création par l'utilisateur
    if mots:
        for m in mots if not agent else ():
            moteur.etiquettes.declarer(m)
        etiquettes.appliquer(moteur.vault, ident, mots)
    liens.relier_integration(moteur.vault, ident)  # INV-INTEG-2 : UI, `orch creer`, `orch deleguer`
    mesure.creation(c.titre)
    return {**tache(ident), "suggestion": suggestion} if suggestion else tache(ident)


def _rel(vault, t) -> str:
    return t.chemin.relative_to(vault.racine).as_posix()


def _citees(index, rel: str, texte: str) -> set[str]:
    return {index.resoudre(c, rel) for c in notes.cibles(texte)} - {None}


def _notes(index, vault, titre: str, description: str, exclure=()) -> list[dict]:
    """Notes proches, hors fichiers de tâche (une tâche se suggère comme tâche, avec son type de lien)."""
    if index is None:
        return []
    index.assurer()  # balayage incrémental : une note écrite à l'instant est déjà candidate
    index_t = vault.index()[0]  # INV-UNIQUE-2 : une fiche archivée n'est pas suggérée comme note
    taches = {_rel(vault, t) for t in (*index_t.values(), *getattr(index_t, "archivees", {}).values())}
    return rapprochement.notes_proches(index, titre, description, exclure=taches | set(exclure))


def non_liees(vault, index, ident: str) -> dict:
    """INV-LIEN-3 : tâches ouvertes et notes proches d'une tâche, qui ne lui sont pas déjà reliées (lien
    typé, parent, enfant ou note citée)."""
    t = vault.tache(ident)
    taches, texte = vault.index()[0], fiches.lire(t.chemin)
    desc = fiches.corps_sans_fiche(texte)
    deja = {ident, t.parent_brut, *(k for k, x in taches.items() if x.parent_brut == ident),
            *(x["id"] for groupe in liens.refs(taches, ident).values() for x in groupe)}
    cands = [c for c in rapprochement.proches(vault, t.titre, desc, t.conteneur, exclure=deja) if c["ouverte"]]
    if index is None:
        return {"taches": cands, "notes": []}
    index.assurer()  # avant de résoudre les notes citées
    return {"taches": cands, "notes": _notes(index, vault, t.titre, desc, _citees(index, _rel(vault, t), texte))}


def routes(moteur, index=None, tache=None) -> APIRouter:
    """`index` : `IndexNotes` du routeur des notes ; `tache` : vue d'une tâche, rendue après un lien."""
    r = APIRouter(prefix="/api/rapprochement")
    vault = moteur.vault
    racine = APIRouter()

    @racine.post("/api/taches/{ident}/liens/note")
    async def lier_note(ident: str, c: CorpsNote):
        t = vault.tache(ident)
        rel_t = _rel(vault, t)
        nom = c.cible.strip().removeprefix("[[").removesuffix("]]").partition("|")[0].strip()
        if index is not None and nom:
            await asyncio.to_thread(index.assurer)
        rel = index.resoudre(nom, rel_t) if index is not None and nom else None
        if not rel or not rel.endswith(".md"):
            raise NonTrouve(langues.t("serveur.liens.note_inconnue", cible=c.cible))
        if rel == rel_t or rel in _citees(index, rel_t, fiches.lire(t.chemin)):
            raise Conflit(langues.t("serveur.liens.note_deja", cible=rel[:-3]))
        vault.consigner(ident, SECTION_NOTES, f"- [[{rel[:-3]}]]")  # INV-VAULT-1 : corps seul
        index.maj(rel_t)  # « Notes liées » le montre aussitôt
        moteur.publier("arbre")
        return tache(ident) if tache else {"id": ident}

    @r.get("/taches/{ident}/proches")
    async def proches_non_liees(ident: str):
        return await asyncio.to_thread(non_liees, vault, index, ident)

    @racine.post("/api/taches/{ident}/ranger")
    async def ranger_tache(ident: str, c: CorpsRanger):
        await asyncio.to_thread(ranger, moteur, ident, c.groupe.strip())
        return tache(ident) if tache else {"id": ident}

    @racine.post("/api/conteneurs", status_code=201)
    async def nouveau_groupe(c: CorpsGroupe):
        try:
            rel = transformations.creer_conteneur(vault, c.dans, c.nom, c.prefixe)
        except transformations.ExisteDeja as e:  # INV-ARBRE-4 : l'interface propose d'ouvrir l'existant
            return JSONResponse({"detail": str(e), "existant": e.rel if e.rel in vault.index()[1] else None}, status_code=409)
        moteur.publier("arbre")
        return {"id": rel}

    @r.get("/proches")
    async def lister(titre: str = "", description: str = "", conteneur: str | None = None, etiquettes: str = "",
                     notes: bool = False):
        cands = rapprochement.proches(vault, titre, description, conteneur or None,
                                      etiquettes=[x for x in etiquettes.split(",") if x.strip()])
        sortie = {"candidates": cands, "forte": rapprochement.forte(cands)}
        if notes:  # INV-LIEN-3 : suggestions du formulaire « Nouvelle tâche »
            sortie["notes"] = await asyncio.to_thread(_notes, index, vault, titre, description)
        return sortie

    @r.get("/mesure")
    async def mesure():
        return rapprochement.Mesure(moteur.config.donnees).vue()

    @r.post("/taches/{ident}/completer", status_code=202)
    async def completer(ident: str, c: CorpsComplement, request: Request):
        c = identite_agent.signer(request, c)  # INV-IDENTITE-1
        # Chemin existant des messages d'une tâche : relance le tour si elle est confiée à un agent.
        etat = moteur.soumettre(ident, f"[Complément demandé à la place d'une nouvelle tâche]\n{c.texte}",
                                c.de, c.sauts, humain=not c.de)  # INV-STATUT-2 : geste humain sans `de`
        rapprochement.Mesure(moteur.config.donnees).complement(ident, c.titre)  # INV-RAPPROCHEMENT-2
        return {"etat_execution": etat}

    racine.include_router(r)
    return racine
