"""Porte : un contrôle rouge rend la porte rouge sans lancer pytest (check.main).

Régression (08/12) : porte rouge sur la seule CODE_MAP, mais les lignes CONTRÔLE
n'apparaissaient qu'après 13 min de pytest. Un contrôle en échec doit sortir tout de suite.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import check  # noqa: E402


def test_main_controle_rouge_ne_lance_pas_pytest(monkeypatch, capsys):
    monkeypatch.setattr(check, "controles", lambda: ["docs/CODE_MAP.md : fichier absent"])

    def pytest_interdit(*args, **kwargs):
        pytest.fail("pytest ne doit pas être lancé quand un contrôle est rouge")

    monkeypatch.setattr(check.subprocess, "run", pytest_interdit)
    assert check.main() == 1
    sortie = capsys.readouterr().out
    assert "CONTRÔLE : docs/CODE_MAP.md : fichier absent" in sortie
    assert "GATE : rouge" in sortie
