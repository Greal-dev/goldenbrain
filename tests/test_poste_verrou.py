"""Le poste lit les verrous de check_ui au même endroit que scripts/verrou.py (INV-VERROU-1, INV-POSTE-1)."""

import sys
from pathlib import Path

from goldenbrain import poste

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verrou  # noqa: E402


def test_lock_directory_same_as_script(monkeypatch, tmp_path):
    monkeypatch.delenv("GOLDENBRAIN_VERROUS", raising=False)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "etat"))
    assert poste.lock_directory() == verrou.dossier_verrous()


def test_porte_vivante_voit_le_verrou_pris_par_un_autre_tmpdir(monkeypatch, tmp_path):
    monkeypatch.setenv("GOLDENBRAIN_VERROUS", str(tmp_path / "verrous"))
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tache-a"))
    assert poste.porte_vivante() is False
    tenu = verrou.prendre("check_ui")
    try:
        monkeypatch.setenv("TMPDIR", str(tmp_path / "tache-b"))
        assert poste.porte_vivante() is True
    finally:
        tenu.close()
