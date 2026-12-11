"""Garde du poste de la porte (INV-PORTE-1, INV-POSTE-1) : la porte ne part que sous le poste réservé par sa tâche."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import porte  # noqa: E402


@pytest.fixture
def poste_json(tmp_path, monkeypatch):
    """Fichier de réservation d'une config temporaire ; retourne (dossier_depot, écrire)."""
    cfg = tmp_path / "config.toml"
    cfg.write_text("", encoding="utf-8")
    monkeypatch.setenv("ORCH_CONFIG", str(cfg))
    (tmp_path / "etat").mkdir()

    def ecrire(contenu):
        (tmp_path / "etat" / "poste.json").write_text(json.dumps(contenu), encoding="utf-8")

    return tmp_path, ecrire


def test_poste_reserve_refuse_sans_orch_tache(poste_json, monkeypatch):
    monkeypatch.delenv("ORCH_TACHE", raising=False)
    ok, motif = porte.poste_reserve(Path("."), maintenant=1000.0)
    assert not ok and "ORCH_TACHE absent" in motif


def test_poste_reserve_refuse_si_titulaire_autre(poste_json, monkeypatch):
    _, ecrire = poste_json
    ecrire([{"tache": "autre-tache", "expire": 2000.0}])
    monkeypatch.setenv("ORCH_TACHE", "ma-tache")
    ok, motif = porte.poste_reserve(Path("."), maintenant=1000.0)
    assert not ok and "titulaire : autre-tache" in motif


def test_poste_reserve_refuse_si_reservation_expiree(poste_json, monkeypatch):
    _, ecrire = poste_json
    ecrire([{"tache": "ma-tache", "expire": 900.0}])
    monkeypatch.setenv("ORCH_TACHE", "ma-tache")
    ok, motif = porte.poste_reserve(Path("."), maintenant=1000.0)
    assert not ok and "expiré" in motif


def test_poste_reserve_accepte_titulaire_non_expire(poste_json, monkeypatch):
    _, ecrire = poste_json
    ecrire([{"tache": "ma-tache", "expire": 2000.0}])
    monkeypatch.setenv("ORCH_TACHE", "ma-tache")
    ok, motif = porte.poste_reserve(Path("."), maintenant=1000.0)
    assert ok and "ma-tache" in motif


def test_poste_reserve_refuse_poste_libre(poste_json, monkeypatch):
    _, ecrire = poste_json
    ecrire([])
    monkeypatch.setenv("ORCH_TACHE", "ma-tache")
    ok, motif = porte.poste_reserve(Path("."), maintenant=1000.0)
    assert not ok and "titulaire : aucun" in motif
