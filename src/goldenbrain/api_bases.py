"""Routes `/api/bases/*` : un dossier du vault servi comme une table, ses cellules et ses lignes
modifiables.

Rôle : traduire HTTP en appels à `bases.table` (lecture) et `bases_ecriture` (cellule, ligne),
hors de la boucle d'événements. Lecture en GET (et non en POST) : une lecture reste permise depuis
un appareil distant, où les écritures sont gardées.
Frontières : aucun calcul ni édition ici ; tout chemin client passe par `notes.chemin_sur` ; les
écritures suivent les règles de l'éditeur de notes (`PUT /vault/note`) : demi-verrou d'un
conteneur occupé, publication de l'événement `note` ; la famille « notes » fermée ferme aussi ces
routes (`api_interface.FERMEES`).
Invariants portés : INV-BASES-1 (lecture, confinement au vault), INV-BASES-2 (écriture ciblée,
409 avec la ligne courante), INV-NOTE-1, INV-NOTE-2, INV-VERROU-1.
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import bases, bases_ecriture, langues, notes
from .config import Config
from .vault import Invalide, NonTrouve


class CorpsCellule(BaseModel):
    chemin: str
    propriete: str
    valeur: str | bool | int | float | list[str | int | float] | None = None
    mtime_ns: str
    forcer: bool = False  # INV-VERROU-1


class CorpsLigne(BaseModel):
    dossier: str = ""
    nom: str
    proprietes: list[str] = Field(default_factory=list, max_length=200)


def routes(config: Config, routeur_notes) -> APIRouter:
    """`routeur_notes` : routeur des notes (même index, même vault, même demi-verrou)."""
    r = APIRouter(prefix="/api/bases")
    index, vault, motifs = routeur_notes.index, routeur_notes.vault, config.notes.exclure

    def dossier_sur(dossier: str):
        # INV-NOTE-1, INV-BASES-1 : `..`, absolu, lien symbolique sortant → 404 avant toute lecture.
        rel, d = notes.chemin_sur(index.racine, dossier, motifs, vide_ok=True)
        if not d.is_dir():
            raise NonTrouve(langues.t("serveur.api_notes.dossier_introuvable", chemin=dossier))
        return rel, d

    def table(dossier: str, filtres: str, tri: str, groupe: str) -> dict:
        rel, d = dossier_sur(dossier)
        try:
            liste = json.loads(filtres) if filtres else []
        except json.JSONDecodeError:
            raise Invalide(langues.t("serveur.bases.filtres_json")) from None
        if not isinstance(liste, list) or not all(isinstance(f, dict) for f in liste):
            raise Invalide(langues.t("serveur.bases.filtres_json"))
        return bases.table(d, rel, motifs, liste, tri, groupe)

    def cellule(c: CorpsCellule) -> dict:
        index.assurer()
        rel, p = notes.chemin_sur(index.racine, c.chemin, motifs)
        return bases_ecriture.ecrire_cellule(index, vault, rel, p, c.propriete, c.valeur, c.mtime_ns)

    def ligne(c: CorpsLigne) -> dict:
        index.assurer()
        rel, d = dossier_sur(c.dossier)
        return bases_ecriture.creer_ligne(index, vault, rel, d, c.nom, c.proprietes)

    @r.get("/table")
    async def get_table(dossier: str = "", filtres: str = "", tri: str = "", groupe: str = ""):
        return await asyncio.to_thread(table, dossier, filtres, tri, groupe)

    @r.put("/cellule")
    async def put_cellule(c: CorpsCellule):
        await routeur_notes.demi_verrou(c.chemin, c.forcer, seule=True)
        try:
            l = await asyncio.to_thread(cellule, c)
        except notes.ConflitNote as e:
            # INV-BASES-2 : rien n'est écrit ; la ligne courante permet la relecture.
            n = e.courante
            return JSONResponse({"detail": str(e), "courante": bases.ligne(
                n["chemin"], n["frontmatter"], n["mtime_ns"])}, status_code=409)
        await routeur_notes.publier_note({"chemin": l["chemin"]})
        return l

    @r.post("/ligne", status_code=201)
    async def post_ligne(c: CorpsLigne):
        l = await asyncio.to_thread(ligne, c)
        await routeur_notes.publier_note({"chemin": l["chemin"]})
        return l

    return r
