"""Tests de la migration vers le journal (ontologie v3, étape 3) : vault temporaire, jamais le vrai vault.

Invariants : INV-NIVEAUX-1 (le journal sort du corps), INV-VAULT-1 (le texte hors sections est intact),
migration idempotente, original archivé octet pour octet avant toute modification.
"""

import importlib.util
from pathlib import Path

from goldenbrain import fiches, logbook

_SPEC = importlib.util.spec_from_file_location(
    "migrer_journal", Path(__file__).resolve().parents[1] / "scripts" / "migrer_journal.py"
)
migrer = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migrer)

TACHE = (
    "---\ntype: tache\nstatut: a-faire\ntitre: Migrer le compte\n---\n"
    "# Migrer le compte\n\nCorps libre à garder.\n\n"
    "## Demandes\n"
    "- 2026-12-01 — Premier : détail long\n"
    "- 2026-12-01 — Premier : autre détail\n"
    "- 2026-12-02 — Second\n\n"
    "## Notes\nUne note à garder.\n\n"
    "## Traces\n"
    "- 2026-12-03 10:00 — Trace un\n"
)


def _vault(tmp_path: Path) -> Path:
    racine = tmp_path / "vault"
    (racine / "Projets" / "C6" / "taches").mkdir(parents=True)
    (racine / "Projets" / "C6" / "taches" / "2026-12-01-compte.md").write_text(TACHE, encoding="utf-8")
    return racine


def test_dry_run_ne_touche_rien(tmp_path):
    racine = _vault(tmp_path)
    rapport = migrer.migrer_tache(
        racine, racine / "Projets/C6/taches/2026-12-01-compte.md", "essai", appliquer=False
    )
    assert rapport.startswith("à migrer")
    assert (racine / "Projets/C6/taches/2026-12-01-compte.md").read_text(encoding="utf-8") == TACHE
    assert not (racine / "Projets/C6/journal").exists()
    assert not (racine / "Archives").exists()


def test_apply_archive_original_avant_et_cree_le_journal(tmp_path):
    racine = _vault(tmp_path)
    tache = racine / "Projets/C6/taches/2026-12-01-compte.md"
    migrer.migrer_tache(racine, tache, "essai", appliquer=True)
    archive = racine / "Archives/essai/Projets/C6/taches/2026-12-01-compte.md"
    assert archive.read_text(encoding="utf-8") == TACHE  # copie octet pour octet
    journal = (racine / "Projets/C6/journal/2026-12-01-compte.md").read_text(encoding="utf-8")
    assert "Original : [[Archives/essai/Projets/C6/taches/2026-12-01-compte]]" in journal
    assert "# Journal — Migrer le compte" in journal
    assert journal.startswith("---\ntype: journal-tache\ncreated: ")
    assert "## Demandes" in journal and "## Traces" in journal
    assert "- 2026-12-02 — Second" in journal


def test_apply_dedoublonne_et_retire_les_sections_du_corps(tmp_path):
    racine = _vault(tmp_path)
    tache = racine / "Projets/C6/taches/2026-12-01-compte.md"
    migrer.migrer_tache(racine, tache, "essai", appliquer=True)
    journal = (racine / "Projets/C6/journal/2026-12-01-compte.md").read_text(encoding="utf-8")
    assert journal.count("- 2026-12-01 — Premier") == 1  # même date et titre : une seule ligne
    texte = tache.read_text(encoding="utf-8")
    assert "## Demandes" not in texte and "## Traces" not in texte
    assert "Corps libre à garder." in texte and "## Notes\nUne note à garder." in texte
    assert 'journal: "[[Projets/C6/journal/2026-12-01-compte]]"' in texte
    assert texte.startswith("---\ntype: tache\nstatut: a-faire\n")  # frontmatter intact (INV-VAULT-1)


def test_second_passage_est_sans_effet(tmp_path):
    racine = _vault(tmp_path)
    tache = racine / "Projets/C6/taches/2026-12-01-compte.md"
    migrer.migrer_tache(racine, tache, "essai", appliquer=True)
    apres_premier = tache.read_text(encoding="utf-8")
    rapport = migrer.migrer_tache(racine, tache, "essai", appliquer=True)
    assert rapport.startswith("ignorée")
    assert tache.read_text(encoding="utf-8") == apres_premier


def test_retour_arriere_recolle_les_demandes_dans_le_corps(tmp_path):
    racine = _vault(tmp_path)
    tache = racine / "Projets/C6/taches/2026-12-01-compte.md"
    migrer.migrer_tache(racine, tache, "essai", appliquer=True)
    migrer.retour_tache(racine, tache, appliquer=True)
    texte = tache.read_text(encoding="utf-8")
    assert "## Demandes\n- 2026-12-01 — Premier : détail long" in texte
    assert "## Traces\n- 2026-12-03 10:00 — Trace un" in texte
    assert "journal:" not in fiches.lire(tache)
    assert not (racine / "Projets/C6/journal/2026-12-01-compte.md").exists()


def _split_history(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Tâche migrée où un code antérieur au journal a réécrit une demande et une trace dans le corps."""
    racine = _vault(tmp_path)
    tache = racine / "Projets/C6/taches/2026-12-01-compte.md"
    migrer.migrer_tache(racine, tache, "essai", appliquer=True)
    texte = fiches.ajouter_a_section(fiches.lire(tache), "Demandes", "- 2026-12-12 — Tardive")
    tache.write_text(fiches.ajouter_a_section(texte, "Traces", "- 2026-12-12 09:00 — Trace deux"), encoding="utf-8")
    return racine, tache, racine / "Projets/C6/journal/2026-12-01-compte.md"


def test_retour_arriere_sans_seconde_section_quand_le_corps_a_repris_des_lignes(tmp_path):
    racine, tache, _ = _split_history(tmp_path)
    migrer.retour_tache(racine, tache, appliquer=True)
    texte = tache.read_text(encoding="utf-8")
    assert texte.count("## Traces") == 1 and texte.count("## Demandes") == 1
    # un lecteur s'arrête à la première section : toutes les lignes doivent s'y trouver
    traces = logbook.section_lines(texte, "Traces")
    assert sorted(traces) == ["- 2026-12-03 10:00 — Trace un", "- 2026-12-12 09:00 — Trace deux"]
    assert len(logbook.section_lines(texte, "Demandes")) == 3


def test_reliquat_du_corps_verse_au_journal_existant(tmp_path):
    racine, tache, journal = _split_history(tmp_path)
    avant, journal_avant = fiches.lire(tache), fiches.lire(journal)
    assert migrer.migrer_tache(racine, tache, "complement", appliquer=False).startswith("à compléter")
    assert (fiches.lire(tache), fiches.lire(journal)) == (avant, journal_avant)  # dry-run
    assert migrer.migrer_tache(racine, tache, "complement", appliquer=True).startswith("complétée")
    archives = racine / "Archives/complement/Projets/C6"
    assert fiches.lire(archives / "taches/2026-12-01-compte.md") == avant
    assert fiches.lire(archives / "journal/2026-12-01-compte.md") == journal_avant
    apres = fiches.lire(journal)
    assert logbook.section_lines(apres, "Traces")[-1] == "- 2026-12-12 09:00 — Trace deux"
    assert logbook.section_lines(apres, "Demandes")[-1] == "- 2026-12-12 — Tardive"
    assert apres.count("type: journal-tache") == 1 and "Archives/essai/" in apres  # en-tête d'origine gardé
    texte = fiches.lire(tache)
    assert "## Traces" not in texte and "## Demandes" not in texte and "Corps libre à garder." in texte


def test_archives_ignorees_par_le_balayage(tmp_path):
    racine = _vault(tmp_path)
    (racine / "Archives" / "x" / "taches").mkdir(parents=True)
    (racine / "Archives" / "x" / "taches" / "vieille.md").write_text(TACHE, encoding="utf-8")
    noms = [p.name for p in migrer.taches(racine)]
    assert noms == ["2026-12-01-compte.md"]


def test_arbres_de_travail_des_agents_jamais_touches(tmp_path):
    racine = _vault(tmp_path)
    copie = racine / ".claude/worktrees/agent-x/Projets/C6/taches/2026-12-01-compte.md"
    copie.parent.mkdir(parents=True)
    copie.write_text(TACHE, encoding="utf-8")
    assert migrer.main([str(racine), "--appliquer", "--archives", "essai"]) == 0
    assert copie.read_text(encoding="utf-8") == TACHE
    assert not (copie.parent.parent / "journal").exists()
    assert (racine / "Projets/C6/journal/2026-12-01-compte.md").exists()


def _bare_log(racine: Path, projet: str, texte: str) -> Path:
    """Tâche et journal sans en-tête, tels que la passe du 2026-12-11 les a créés."""
    for dossier, contenu in (("taches", TACHE), ("journal", texte)):
        (racine / projet / dossier).mkdir(parents=True, exist_ok=True)
        (racine / projet / dossier / "t.md").write_bytes(contenu.encode("utf-8"))
    return racine / projet / "journal" / "t.md"


def test_entetes_ajoutes_aux_journaux_existants_sans_toucher_au_texte(tmp_path):
    racine = tmp_path / "vault"
    migre = "# Journal — A\n\nOriginal : [[Archives/migration-journal-2026-12-11/x]]\n\n## Traces\n- 2026-11-02 — t\n"
    neuf = "# Journal — B\n\n## Traces\n- 2026-12-12 09:00 — t\n"
    session = "---\ntype: journal-session\n---\n# Session\n"
    a, b = _bare_log(racine, "Projets/A", migre), _bare_log(racine, "Projets/B", neuf)
    c = _bare_log(racine, "Projets/C", session)
    cache = _bare_log(racine, ".claude/worktrees/agent/Projets/A", migre)
    seul = racine / "Projets/A/journal/sans-tache.md"
    seul.write_bytes(neuf.encode("utf-8"))
    taches_avant = (racine / "Projets/A/taches/t.md").read_bytes()

    migrer.main([str(racine), "--entetes"])
    assert a.read_bytes().decode("utf-8") == migre  # dry-run : rien d'écrit

    for _ in range(2):  # le second passage est sans effet
        migrer.main([str(racine), "--entetes", "--appliquer"])
        assert a.read_bytes().decode("utf-8") == "---\ntype: journal-tache\ncreated: 2026-12-11\n---\n\n" + migre
        assert b.read_bytes().decode("utf-8") == "---\ntype: journal-tache\ncreated: 2026-12-12\n---\n\n" + neuf
    assert c.read_bytes().decode("utf-8") == session
    assert cache.read_bytes().decode("utf-8") == migre  # copie d'un autre agent
    assert seul.read_bytes().decode("utf-8") == neuf
    assert (racine / "Projets/A/taches/t.md").read_bytes() == taches_avant
