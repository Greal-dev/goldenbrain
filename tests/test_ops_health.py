"""Relevé de santé de l'agent ops : calculé par du code, en lecture seule, seuils nommés, et rien du
contenu des tâches (INV-OPS-1)."""

import datetime as dt

import pytest

from conftest import ecrire, tache_md
from goldenbrain import ops_health, poste_ram
from test_moteur import moteur


@pytest.fixture
def calm(monkeypatch):
    """La charge et la mémoire du poste qui joue les tests ne doivent franchir aucun seuil."""
    monkeypatch.setattr(ops_health.os, "getloadavg", lambda: (0.5, 0.5, 0.5), raising=False)
    monkeypatch.setattr(poste_ram, "mesurer", lambda: poste_ram.Mesure(1000, 600))


def row(hours_ago: float = 1, **fields) -> dict:
    stamp = (dt.datetime.now() - dt.timedelta(hours=hours_ago)).isoformat(timespec="seconds")
    return {"date": stamp, "tache": "mere", **fields}


def snapshot(*roots) -> dict:
    return {p: p.read_bytes() for root in roots for p in sorted(root.rglob("*")) if p.is_file()}


def test_calm_engine_reports_no_alert_and_writes_nothing(config, vault, faux, calm):
    engine = moteur(config, vault, faux)
    before = snapshot(config.vault.racine, config.donnees)

    report = ops_health.collect(engine)
    text = ops_health.render(report)

    assert report["alerts"] == []
    assert text.startswith("Relevé du ")
    assert "Seuils franchis : aucun" in text
    assert report["load"]["free_ram_pct"] == 60
    assert snapshot(config.vault.racine, config.donnees) == before


def test_crossed_thresholds_are_named(config, vault, faux, calm):
    engine = moteur(config, vault, faux)
    for signal, count in (("porte_rouge", 2), ("relance", 5), ("tour_en_echec", 3)):
        for _ in range(count):
            engine.mesures.ajouter(row(signaux=[signal]))
    engine.mesures.ajouter(row(type="poste", duree_s=1800))

    report = ops_health.collect(engine)
    alerts = " ; ".join(report["alerts"])

    assert "2 portes rouges" in alerts
    assert "5 relances" in alerts
    assert "3 échecs" in alerts
    assert report["gates"]["count"] == 1 and report["gates"]["longest_min"] == 30


def test_rows_older_than_the_window_are_ignored(config, vault, faux, calm):
    engine = moteur(config, vault, faux)
    for _ in range(5):
        engine.mesures.ajouter(row(hours_ago=30, signaux=["relance"]))

    assert ops_health.collect(engine)["followups"]["resent"] == 0


def test_report_carries_identifiers_never_task_contents(config, vault, faux, calm):
    engine = moteur(config, vault, faux)
    engine.mesures.ajouter(row(signaux=["tour_en_echec"]))

    text = ops_health.render(ops_health.collect(engine))

    assert "mere" in text
    assert "Mère" not in text and "Corps." not in text


def test_a_question_asked_twice_is_named_by_task_ids(config, vault, faux, calm):
    engine = moteur(config, vault, faux)
    later = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    for name, question, extra in (("first", "Publier la page ?", ""), ("second", "publier  la page ?", ""),
                                  ("other", "Payer la facture ?", ""),
                                  ("postponed", "Publier la page ?", f"reporte_jusqu_au: {later}\n")):
        ecrire(config.vault.racine, f"Projets/C1-Alpha/taches/{name}.md",
               tache_md(statut=engine.vault.retour, extra=f'commentaire: "{question}"\n{extra}', titre=name))

    report = ops_health.collect(engine)
    text = ops_health.render(report)

    assert report["duplicates"] == [["first", "second"]]
    assert "Questions en double : first = second" in text
    assert "1 question(s) posée(s) en double" in text
    assert "publier" not in text.casefold()
