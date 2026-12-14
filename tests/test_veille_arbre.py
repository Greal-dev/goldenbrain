"""Veille de l'arbre (INV-REACTIVITE-1) : un changement du vault fait hors de GoldenBrain prévient les écrans ;
un vault au repos n'envoie rien. Moteur factice, vault de test."""

import asyncio
from types import SimpleNamespace

import pytest

from conftest import ecrire, tache_md
from goldenbrain import veille_arbre

FICHE = "Projets/C1-Alpha/taches/mere.md"


def poser(racine, rel, texte):
    """Écriture d'un seul geste, comme un éditeur : la veille ne voit jamais un fichier à moitié écrit."""
    ecrire(racine.parent, "brouillon.md", texte).replace(racine / rel)


def changer(racine):
    poser(racine, FICHE, tache_md(titre="Titre changé dehors"))


def ajouter(racine):
    poser(racine, "Projets/C1-Alpha/taches/venue-de-dehors.md", tache_md(titre="Venue de dehors"))


def retirer(racine):
    (racine / FICHE).unlink()


def renommer_conteneur(racine):
    poser(racine, "Projets/C1-Alpha/contexte.md", "---\ntype: projet\n---\n# Alpha renommé dehors\n")


async def veiller(monkeypatch, vault, geste, pannes=0):
    """Joue la boucle à pas court autour de `geste` ; rend le nombre d'événements avant, puis après."""
    monkeypatch.setattr(veille_arbre, "INTERVAL_S", 0.01)
    vault.cfg.index_ttl_s = 0
    tours, recus, vraie = [], [], veille_arbre.signature

    def comptee(v):
        tours.append(1)
        if len(tours) <= pannes:
            raise OSError("vault illisible")
        return vraie(v)

    monkeypatch.setattr(veille_arbre, "signature", comptee)
    m = SimpleNamespace(vault=vault, ferme=False, publier=recus.append)

    async def passer(n):
        cible = len(tours) + n
        while len(tours) < cible:
            await asyncio.sleep(0.005)

    tache = asyncio.create_task(veille_arbre.watch(m))
    await asyncio.wait_for(passer(pannes + 3), 20)
    avant = len(recus)
    geste(vault.racine)
    await asyncio.wait_for(passer(4), 20)
    m.ferme = True
    await asyncio.wait_for(tache, 20)
    assert set(recus) <= {"arbre"}
    return avant, len(recus)


@pytest.mark.parametrize("geste", [changer, ajouter, retirer, renommer_conteneur])
def test_changement_hors_goldenbrain_annonce_une_fois(monkeypatch, vault, geste):
    assert asyncio.run(veiller(monkeypatch, vault, geste)) == (0, 1)


def test_vault_au_repos_muet(monkeypatch, vault):
    assert asyncio.run(veiller(monkeypatch, vault, lambda racine: None)) == (0, 0)


def test_echec_ponctuel_sans_effet(monkeypatch, vault):
    assert asyncio.run(veiller(monkeypatch, vault, changer, pannes=2)) == (0, 1)
