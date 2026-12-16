"""Routes `/api/lecteur` : renseigner, lire et servir un fichier ; l'ouvrir dans l'application du poste ; réglages.

Rôle : traduire HTTP en gestes de `lecteur`. Frontières : aucune décision ici ; lecture ouverte à l'appareil distant
(vault et livrables seulement, jugé par `lecteur.resoudre`) ; ouverture d'une application, affichage du dossier et
réglages réservés au poste (`api_appareils.POSTE_SEUL`) ET refusés à tout agent (en-tête de tâche ou jeton d'exécuteur).
Invariants portés : INV-LECTEUR-1, INV-API-1.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from . import api_executeurs, langues, lecteur, lecteur_coedition, lecteur_ecriture, lecteur_ia
from .api_appareils import Reserve
from .api_simultanes import ecrire_cles
from .config_lecteur import ConfigLecteur
from .vault import Invalide

CHEMIN = "/api/lecteur/brut"
ISOLES = (CHEMIN, "/api/mail/html")  # INV-MAIL-3 : le corps HTML d'un mail garde la politique d'isolement de sa route


class CorpsChemin(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)


class CorpsEdition(BaseModel):
    # Clés JSON françaises (contrat avec l'interface), noms de champs en anglais (INV-IDENT-1).
    path: str = Field(alias="chemin", min_length=1, max_length=2000)
    content: str = Field(alias="contenu", max_length=lecteur_ecriture.MAX_SIZE)
    mtime_ns: str = Field(min_length=1, max_length=40)  # chaîne : un entier nanoseconde dépasse la précision JS


class CorpsFusion(BaseModel):
    # Le texte de base (dernière version lue) et le texte local ; le disque est relu par le serveur.
    chemin: str = Field(min_length=1, max_length=2000)
    base: str = Field(max_length=lecteur_ecriture.MAX_SIZE)
    local: str = Field(max_length=lecteur_ecriture.MAX_SIZE)


class CorpsRebase(BaseModel):
    # INV-LECTEUR-IA-1 : la proposition de l'IA est rebasée sur le texte courant ; rien n'est lu ni écrit sur le disque.
    base: str = Field(max_length=lecteur_ecriture.MAX_SIZE)
    local: str = Field(max_length=lecteur_ecriture.MAX_SIZE)
    proposition: str = Field(max_length=lecteur_ecriture.MAX_SIZE)


class CorpsIA(BaseModel):
    chemin: str = Field(min_length=1, max_length=2000)
    action: str = Field(max_length=20)
    instruction: str = Field(default="", alias="consigne", max_length=2000)


class CorpsReglage(BaseModel):
    dossiers: list[str] = Field(default_factory=list, max_length=200)
    lecteur: list[str] = Field(default_factory=list, max_length=200)
    application: list[str] = Field(default_factory=list, max_length=200)


def entetes(chemin: str, csp: str | None) -> dict | None:
    """En-têtes du fichier brut : la politique posée par `lecteur.brut` (isolement) remplace celle de l'interface."""
    if chemin not in ISOLES or not csp:
        return None
    return {"X-Frame-Options": "SAMEORIGIN", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store", "Content-Security-Policy": csp}


def routes(config, moteur) -> APIRouter:
    r = APIRouter(prefix="/api/lecteur")

    def distante(request: Request) -> bool:
        return api_executeurs.distante(config, request)

    def geste_humain(request: Request) -> None:
        # INV-LECTEUR-1 : l'application du poste ne s'ouvre ni à distance ni sur ordre d'un agent (défense en profondeur).
        if distante(request) or request.headers.get("x-orch-tache") or request.headers.get(api_executeurs.ENTETE):
            raise Reserve(langues.t("serveur.lecteur.poste_seul"))

    @r.get("/info")
    def lire_info(request: Request, chemin: str):
        remote = distante(request)
        i = lecteur.info(moteur, chemin, remote)
        return i if i["mode"] == "dossier" else {**i, "editable": lecteur_ecriture.editable(moteur, chemin, remote)}

    @r.get("/dossier")
    def lire_dossier(request: Request, chemin: str):
        return lecteur.lister(moteur, chemin, distante(request))

    @r.get("/page")
    def lire_page(request: Request, chemin: str, debut: int = 0):
        return lecteur.lire(moteur, chemin, distante(request), debut)

    @r.get("/brut")
    def lire_brut(request: Request, chemin: str, externe: bool = False):
        p, type_, tetes = lecteur.brut(moteur, chemin, distante(request), externe)
        return FileResponse(p, media_type=type_, headers=tetes, content_disposition_type="inline")

    @r.get("/edition")
    def read_edition(request: Request, chemin: str):
        return lecteur_ecriture.load(moteur, chemin, distante(request))

    @r.get("/version")
    def lire_version(request: Request, chemin: str):
        # INV-COEDIT-1 : l'interface sonde l'empreinte disque (stat seul, rien n'est lu ni écrit)
        return lecteur_coedition.version_of(moteur, chemin, distante(request))

    @r.post("/fusion")
    def merge(c: CorpsFusion, request: Request):
        # INV-COEDIT-1 : fusion à trois voies, base = dernière version lue ; le disque est relu ici, rien n'est écrit
        current = lecteur_ecriture.load(moteur, c.chemin, distante(request))
        return {**lecteur_coedition.fusion(c.base, c.local, current["contenu"]), "courante": current}

    @r.post("/rebase")
    def rebase(c: CorpsRebase):
        # INV-LECTEUR-IA-1 : même fusion que /fusion, la proposition tenant lieu de « disque » ; aucune écriture
        return lecteur_coedition.fusion(c.base, c.local, c.proposition)

    @r.put("/edition")
    def write_edition(c: CorpsEdition, request: Request):
        # INV-LECTEUR-1 : écriture réservée au poste (même garde que l'ouverture) ; INV-NOTE-2 : 409 avec la version courante.
        geste_humain(request)
        try:
            return lecteur_ecriture.write(moteur, c.path, c.content, c.mtime_ns, False)
        except lecteur_ecriture.VersionConflict as e:
            return JSONResponse({"detail": str(e), "courante": e.current}, status_code=409)

    @r.post("/ia")
    async def proposer_ia(c: CorpsIA, request: Request):
        # INV-LECTEUR-IA-1 : proposition seulement (rien n'est écrit) ; poste seul, jamais sur ordre d'un agent.
        geste_humain(request)
        doc = lecteur_ecriture.load(moteur, c.chemin, False)
        return await lecteur_ia.proposer(moteur, doc, c.action, c.instruction)

    @r.post("/ouvrir")
    def ouvrir(c: CorpsChemin, request: Request):
        geste_humain(request)
        return lecteur.ouvrir_application(moteur, c.chemin)

    @r.post("/dossier")
    def dossier(c: CorpsChemin, request: Request):
        geste_humain(request)
        return lecteur.afficher_dossier(moteur, c.chemin)

    def etat() -> dict:
        cfg = config.lecteur
        return {"dossiers": cfg.dossiers, "lecteur": cfg.lecteur, "application": cfg.application, "registre": lecteur.registre(cfg)}

    @r.get("/reglages")
    def lire_reglages():
        return etat()

    @r.put("/reglages")
    def regler(c: CorpsReglage, request: Request):
        geste_humain(request)
        try:
            nouveau = ConfigLecteur(c.dossiers, c.lecteur, c.application)  # valide avant d'écrire
        except ValueError as e:
            raise Invalide(str(e)) from e
        if config.chemin:
            ecrire_cles(config.chemin, "lecteur", {"dossiers": nouveau.dossiers, "lecteur": nouveau.lecteur, "application": nouveau.application})
        config.lecteur = nouveau
        lecteur.vider_cache()
        return etat()

    return r
