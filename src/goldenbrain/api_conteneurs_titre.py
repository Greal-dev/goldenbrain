"""Route du renommage d'un projet-dossier : changer son titre affiché, sans toucher au dossier.

Rôle : écrire le `# …` du `contexte.md` du conteneur (le créer, minimal, s'il manque) ; l'identifiant du
conteneur, son dossier, les chemins et les liens de ses tâches ne bougent pas.
Frontières : titre validé par `vault.titre_valide` ; le titre se relit par `Vault._conteneur` ; casquettes
et opérations ne sont pas des dossiers à `contexte.md` (nœuds déduits de `casquette:` et `parent:`), donc hors geste.
Invariants portés : INV-RENOMMER-3 (titre seul, frontmatter intact, INV-VAULT-1), INV-EXEC-5 (geste humain :
jamais celui d'un agent, qui propose).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel

from . import fiches, langues
from .vault import ErreurOrch, Invalide, aujourdhui, titre_valide


class Reserve(ErreurOrch):
    code = 403


class CorpsTitre(BaseModel):
    titre: str


def renommer(vault, ident: str, titre: str) -> str:
    """Pose `titre` en `# …` du `contexte.md` de `ident` ; rend le titre retenu."""
    titre = titre_valide(titre)
    c = vault.conteneur(ident)
    if titre == c.titre:
        raise Invalide(langues.t("serveur.api_conteneurs_titre.identique"))
    chemin = vault.racine / ident / vault.cfg.contexte
    if c.contexte:
        texte = fiches.renommer_titre(fiches.lire(chemin), titre)
    else:  # INV-RENOMMER-3 : même gabarit minimal que l'accueil (`accueil_ecriture._projets`)
        cles = {"type": "contexte", "nom": ident.rsplit("/", 1)[-1], "casquette": c.casquette if c.casquette != "?" else None,
                "source": "renommage", "created": aujourdhui(), "statut": "actif", "tags": ["contexte", "projet"]}
        entete = "".join(f"{k}: {fiches.valeur_yaml(v)}\n" for k, v in cles.items() if v)
        texte = f"---\n{entete}---\n\n# {titre}\n"
    vault._index = None
    fiches.ecrire_atomique(chemin, texte)
    return titre


def routes(vault, publier) -> APIRouter:
    r = APIRouter(prefix="/api")

    @r.post("/conteneurs/{ident:path}/renommer")
    async def renommer_conteneur(ident: str, c: CorpsTitre, request: Request):
        if request.headers.get("x-orch-tache"):  # INV-EXEC-5 : l'agent propose, l'humain renomme
            raise Reserve(langues.t("serveur.api_conteneurs_titre.humain_seul"))
        titre = renommer(vault, ident, c.titre)
        publier("arbre")
        return {"id": ident, "titre": titre}

    return r
