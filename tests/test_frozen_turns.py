"""Tour gelé relancé (INV-VIGIE-3) : un tour sans aucun signal depuis `[reprise] freeze_s` est arrêté puis
repris d'office, au plus une fois par tâche sur 24 h ; jamais une tâche humaine, permanente ou en pause RAM.
Harnais factice qui tourne jusqu'à son arrêt, horloges simulées : aucun harnais réel, vault de test."""

import asyncio

import pytest

from conftest import ecrire, tache_md
from test_simultanes import laisser, lent, moteur, poste  # noqa: F401 (fixtures)
from test_vigie import Horloge, vigie_de

GEL = 3600.0
PAS = 15.0
MERE = "Projets/C1-Alpha/taches/mere.md"


def preparer(config, vault, lent, poste):
    m = moteur(config, vault, lent, poste, mode="fixe")
    config.reprise.freeze_s = GEL
    h = Horloge()
    v = vigie_de(m, h)
    v.frozen.wall = h
    return m, v, h


async def avancer(m, v, h, duree):
    """Veilles toutes les PAS secondes pendant `duree` ; rend les instants (relatifs) d'un nouveau tour."""
    t0, tour, relances = h.t, m.tours.get("mere"), []
    while h.t - t0 < duree:
        h.t += PAS
        await v.veiller_une_fois()
        for _ in range(5):
            if v.frozen.pending:
                await asyncio.gather(*list(v.frozen.pending))
            await laisser()
        if (courant := m.tours.get("mere")) is not tour:
            relances.append(h.t - t0)
            tour = courant
    return relances


def traces(config):
    """Fiche et journal compagnon : les traces vivent dans l'un ou l'autre selon la version du vault."""
    fiche = config.vault.racine / MERE
    journal = fiche.parent.parent / "journal" / fiche.name
    return [ligne for f in (fiche, journal) if f.exists() for ligne in f.read_text(encoding="utf-8").splitlines()
            if "gel_" in ligne or "gelé" in ligne]


def test_tour_gele_arrete_puis_repris_une_fois(config, vault, lent, poste):
    async def scenario():
        m, v, h = preparer(config, vault, lent, poste)
        m.soumettre("mere", "travaille")
        await laisser()
        assert await avancer(m, v, h, GEL - PAS) == []  # INV-VIGIE-1 : détection seule sous freeze_s
        assert lent.arrets == []
        assert await avancer(m, v, h, 2 * PAS) != []
        assert len({id(x) for x in lent.arrets}) == 1 and len(lent.lances) == 2
        assert "reprise après interruption" in lent.lances[-1]["message"]
        assert "gelé sans aucun signal" in lent.lances[-1]["message"]
        assert vault.tache("mere").fm.get("statut") == "en-cours"  # INV-REPRISE-1 : statut inchangé
        assert len(traces(config)) == 1
        await m.fermer()
    asyncio.run(scenario())


def test_au_plus_une_relance_par_24_h_puis_de_nouveau(config, vault, lent, poste):
    async def scenario():
        m, v, h = preparer(config, vault, lent, poste)
        m.soumettre("mere", "travaille")
        await laisser()
        assert await avancer(m, v, h, GEL + PAS) != []
        assert await avancer(m, v, h, 86400 - 3 * PAS) == []  # regelé : plafond, le tour continue
        assert len({id(x) for x in lent.arrets}) == 1 and len(traces(config)) == 2  # ligne de plafond, une seule fois
        assert await avancer(m, v, h, GEL + 4 * PAS) != []  # 24 h après la première relance
        assert len({id(x) for x in lent.arrets}) == 2
        await m.fermer()
    asyncio.run(scenario())


def test_un_signal_repousse_le_gel(config, vault, lent, poste):
    async def scenario():
        m, v, h = preparer(config, vault, lent, poste)
        m.soumettre("mere", "travaille")
        await laisser()
        await avancer(m, v, h, GEL - 10 * PAS)
        v.noter({"type": "tour_texte", "tache": "mere", "texte": "Je lance la porte."})  # signe de vie
        assert await avancer(m, v, h, GEL - PAS) == []
        await m.fermer()
    asyncio.run(scenario())


@pytest.mark.parametrize("extra", ["executant: humain\n", "nature: permanente\n"])
def test_jamais_une_tache_humaine_ou_sans_fin(config, vault, lent, poste, extra):
    async def scenario():
        m, v, h = preparer(config, vault, lent, poste)
        m.soumettre("mere", "travaille")
        await laisser()
        # basculée pendant le tour (une tâche humaine ne se lance pas : soumettre la refuse)
        ecrire(config.vault.racine, MERE, tache_md(statut="en-cours", extra=extra, titre="Mère"))
        assert await avancer(m, v, h, 2 * GEL) == [] and lent.arrets == []
        await m.fermer()
    asyncio.run(scenario())


@pytest.mark.parametrize("reglage", [{"freeze_s": 0}, {"auto": False}])
def test_coupe_par_la_configuration(config, vault, lent, poste, reglage):
    async def scenario():
        m, v, h = preparer(config, vault, lent, poste)
        for k, val in reglage.items():
            setattr(config.reprise, k, val)
        m.soumettre("mere", "travaille")
        await laisser()
        assert await avancer(m, v, h, 2 * GEL) == [] and lent.arrets == []
        await m.fermer()
    asyncio.run(scenario())


def test_jamais_en_pause_ram(config, vault, lent, poste, monkeypatch):
    async def scenario():
        m, v, h = preparer(config, vault, lent, poste)
        monkeypatch.setattr(m._sem, "en_pause", lambda ident: True)
        m.soumettre("mere", "travaille")
        await laisser()
        assert await avancer(m, v, h, 2 * GEL) == [] and lent.arrets == []
        await m.fermer()
    asyncio.run(scenario())


def test_reglage_hors_bornes_refuse():
    from goldenbrain.config_reprise import ConfigReprise
    for mauvais in (60, 100000, -1):
        with pytest.raises(ValueError):
            ConfigReprise(freeze_s=mauvais)
