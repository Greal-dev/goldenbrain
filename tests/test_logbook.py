"""Tests du journal compagnon (N3) : texte pur, sans disque (INV-NIVEAUX-1)."""

import datetime
from pathlib import Path

from goldenbrain import fiches, logbook, logbook_files

DAY = datetime.date(2026, 12, 11)


def test_log_path_sits_beside_taches_folder():
    tache = Path("Projets/C6-GoldenBrain/taches/2026-12-11-x.md")
    assert logbook.log_path(tache) == Path("Projets/C6-GoldenBrain/journal/2026-12-11-x.md")


def test_new_log_has_title_task_link_and_origin():
    texte = logbook.new_log("Titre  court", "2026-12-11-x", DAY, origin="Archives/x")
    assert texte.startswith(
        "---\ntype: journal-tache\ncreated: 2026-12-11\n---\n\n"
        "# Journal — Titre court\n\nTâche : [[2026-12-11-x]]\n"
    )
    assert "Original : [[Archives/x]]" in texte


def test_add_trace_appends_under_traces_and_skips_exact_duplicate():
    texte = logbook.new_log("T", "x", DAY)
    texte = logbook.add_log_line(texte, "Traces", "- 2026-12-11 10:00 — premier")
    texte = logbook.add_log_line(texte, "Traces", "- 2026-12-11 10:00 — premier")
    texte = logbook.add_log_line(texte, "Traces", "- 2026-12-11 11:00 — second")
    assert logbook.section_lines(texte, "Traces") == [
        "- 2026-12-11 10:00 — premier",
        "- 2026-12-11 11:00 — second",
    ]


def test_demand_repeated_same_day_same_title_is_compacted():
    texte = logbook.new_log("T", "x", DAY)
    long = "- 2026-12-11 — Rétablir la porte sur mvp : détail très long " + "a" * 300
    texte = logbook.add_log_line(texte, "Demandes", long)
    texte = logbook.add_log_line(texte, "Demandes", "- 2026-12-11 — Rétablir la porte sur mvp : autre")
    lignes = logbook.section_lines(texte, "Demandes")
    assert len(lignes) == 1
    assert len(lignes[0]) <= logbook.DEMAND_MAX
    assert lignes[0].endswith("…")


def test_unknown_section_is_refused():
    try:
        logbook.add_log_line(logbook.new_log("T", "x", DAY), "Notes", "- a")
    except ValueError:
        return
    raise AssertionError("une section hors journal doit être refusée")


def test_strip_sections_removes_only_journal_sections():
    tache = (
        "---\nstatut: en_cours\n---\n# T\n\n## Notes\n- une note\n\n"
        "## Demandes\n- 2026-12-11 — a : b\n\n## Traces\n- 2026-12-11 10:00 — t\n\n"
        "## Fiche\n<!-- orchestrateur:debut -->\nx\n<!-- orchestrateur:fin -->\n"
    )
    sortie = logbook.strip_sections(tache)
    assert "## Demandes" not in sortie and "## Traces" not in sortie
    assert "## Notes\n- une note" in sortie
    assert "<!-- orchestrateur:debut -->" in sortie
    assert sortie.startswith("---\nstatut: en_cours\n---\n# T\n")


def test_header_is_added_once_and_keeps_the_text():
    sans = "# Journal — T\r\n\r\n## Traces\r\n- 2026-12-11 10:00 — t\r\n"
    avec = logbook.with_header(sans, DAY)
    assert avec == "---\r\ntype: journal-tache\r\ncreated: 2026-12-11\r\n---\r\n\r\n" + sans
    assert logbook.with_header(avec, datetime.date(2027, 1, 1)) == avec


def test_first_record_creates_a_typed_log_still_readable(tmp_path):
    tache = tmp_path / "Projets/C6/taches/x.md"
    tache.parent.mkdir(parents=True)
    tache.write_text("---\ntype: tache\nstatut: a-faire\n---\n# X\n", encoding="utf-8")
    for ligne in ("- 2026-12-11 10:00 — un", "- 2026-12-11 11:00 — deux"):
        logbook_files.record(tache, tmp_path, "Traces", ligne, "X")
    journal = logbook_files.read_log(tache)
    entete = f"---\ntype: journal-tache\ncreated: {datetime.date.today():%Y-%m-%d}\n---\n"
    assert journal.startswith(entete) and journal.count("type: journal-tache") == 1
    lues = logbook.section_lines(logbook_files.read_with_log(tache), "Traces")
    assert lues == ["- 2026-12-11 10:00 — un", "- 2026-12-11 11:00 — deux"]
    assert "type: tache" in fiches.lire(tache) and "journal-tache" not in fiches.lire(tache)
