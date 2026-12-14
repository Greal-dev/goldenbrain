"""Fiche disparue du vault pendant ou après un tour (INV-EXEC-11) : sa file tombe et ne compte plus."""

import json

import pytest

from goldenbrain import langues
from test_moteur import executer, finir, moteur


@pytest.mark.parametrize("ttl", [0, 60])  # 60 : l'index gardé en mémoire connaît encore la fiche
def test_fiche_disparue_pendant_le_tour_la_file_tombe(config, vault, faux, ttl):
    # INV-EXEC-11 : retenue, la file n'aurait plus aucun geste pour repartir et fausserait le compteur.
    vault.cfg.index_ttl_s = ttl

    async def scenario():
        m = moteur(config, vault, faux)
        chemin, avant = m.vault.tache("mere").chemin, m.point_avant_tour

        async def retire(*a, **k):
            await avant(*a, **k)
            m.vault.index()
            chemin.unlink()
            raise RuntimeError("plantage")

        m.point_avant_tour = retire
        m.soumettre("mere", "premier")
        m.soumettre("mere", "second")
        await finir(m)
        return m

    m = executer(scenario())
    assert not m.files["mere"] and "mere" not in m.retenus and not m.occupe()
    assert m.etat_global()["en_file"] == 0 and m.etat_global()["file"] == []
    assert json.loads((config.donnees / "etat" / "file.json").read_text("utf-8")) == []
    assert [i["action"] for i in m.incidents.liste] == [langues.t("serveur.reveil.fiche_disparue")]


def test_vault_illisible_pendant_le_tour_le_message_reste_garde(config, vault, faux, monkeypatch):
    # INV-EXEC-11 : un index vide (disque démonté) ne prouve pas la disparition de la tâche.
    faux.scenario = [RuntimeError("plantage")]

    async def scenario():
        m = moteur(config, vault, faux)
        conclure = m._conclure_tour

        async def demonte(*a, **k):
            await conclure(*a, **k)
            monkeypatch.setattr(m.vault, "index", lambda: ({}, {}))

        m._conclure_tour = demonte
        m.soumettre("mere", "premier")
        await finir(m)
        return m

    m = executer(scenario())
    assert [e.texte for e in m.files["mere"]] == ["premier"] and "mere" in m.retenus


def test_fiche_supprimee_apres_le_blocage_ne_compte_plus_en_file(config, vault, faux):
    faux.scenario = [RuntimeError("plantage")]

    async def scenario():
        m = moteur(config, vault, faux)
        m.soumettre("mere", "premier")
        await finir(m)
        return m

    m = executer(scenario())
    assert m.file_publique()["en_file"] == 1  # bloquée, sa fiche présente : le message attend bien un geste
    vault.tache("mere").chemin.unlink()
    assert m.file_publique()["en_file"] == 0
