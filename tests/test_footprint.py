"""Indicateur de gain de mémoire (footprint, INV-FOOTPRINT-1) : lecture seule des journaux et du disque.

Vault temporaire (`tmp_path`) ; jamais de vrai vault.
"""

import json

from goldenbrain import footprint


def _journal(dossier, nom, entrees):
    dossier.mkdir(parents=True, exist_ok=True)
    with (dossier / nom).open("w", encoding="utf-8") as f:
        for e in entrees:
            f.write(json.dumps(e) + "\n")


def test_gain_vide_sans_journal(tmp_path):
    assert footprint.gain(tmp_path, tmp_path / "journal") == {
        "deletions": 0, "merges": 0,
        "removed": {"files": 0, "bytes": 0}, "created": {"files": 0, "bytes": 0},
        "net": {"files": 0, "bytes": 0}}


def test_gain_compte_suppression_et_regroupement(tmp_path):
    racine = tmp_path / "vault"
    (racine / "Archives" / "supprimes").mkdir(parents=True)
    (racine / "Archives" / "supprimes" / "a.md").write_text("x" * 10, encoding="utf-8")
    (racine / "Archives" / "regroupes").mkdir(parents=True)
    (racine / "Archives" / "regroupes" / "b.md").write_text("y" * 4, encoding="utf-8")
    (racine / "Archives" / "regroupes" / "c.md").write_text("z" * 6, encoding="utf-8")
    (racine / "doc.md").write_text("d" * 5, encoding="utf-8")
    journal = tmp_path / "journal"
    _journal(journal, "suppressions.jsonl", [{"archive": "Archives/supprimes/a.md"}])
    _journal(journal, "regroupements.jsonl", [{"cible": "doc.md",
                                               "archives": ["Archives/regroupes/b.md",
                                                            "Archives/regroupes/c.md"]}])
    g = footprint.gain(racine, journal)
    assert g["deletions"] == 1 and g["merges"] == 1
    assert g["removed"] == {"files": 3, "bytes": 20}
    assert g["created"] == {"files": 1, "bytes": 5}
    assert g["net"] == {"files": 2, "bytes": 15}


def test_gain_ignore_ligne_abimee_et_fichier_absent(tmp_path):
    racine = tmp_path / "vault"
    racine.mkdir()
    journal = tmp_path / "journal"
    journal.mkdir()
    (journal / "suppressions.jsonl").write_text(
        'pas du json\n{"archive": "Archives/supprimes/absent.md"}\n', encoding="utf-8")
    g = footprint.gain(racine, journal)
    assert g["deletions"] == 1
    assert g["removed"] == {"files": 0, "bytes": 0}

