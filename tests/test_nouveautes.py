"""Journal des nouveautés (INV-NOUV-1) : entrées, CHANGELOG.md, « Quoi de neuf », script de publication.

Dépôts git temporaires ; jamais le vrai dépôt, jamais `gh` réellement lancé.
"""

import datetime as dt
import subprocess
import sys
from pathlib import Path

from orchestrateur import nouveautes

ID = ["-c", "user.name=Test", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false"]
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "nouveautes.py"


def git(cwd, *args):
    r = subprocess.run(["git", *ID, *args], cwd=cwd, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def enregistrer(depot, chemin, message):
    f = depot / chemin
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f.read_text(encoding="utf-8") + "x\n" if f.exists() else "x\n", encoding="utf-8")
    git(depot, "add", chemin)
    git(depot, "commit", "-q", "-m", message)
    return git(depot, "rev-parse", "HEAD")


def depot_neuf(tmp_path):
    d = tmp_path / "depot"
    d.mkdir()
    git(d, "init", "-q", "-b", "main")
    return d, enregistrer(d, "a.py", "Départ")


def test_entrees_prend_les_lignes_nouveaute_puis_le_guide_jamais_le_reste(tmp_path):
    d, depart = depot_neuf(tmp_path)
    enregistrer(d, "a.py", "Refonte interne du moteur")  # ni ligne Nouveauté ni guide : muet
    enregistrer(d, "a.py", "Accélérer l'accueil\n\nNouveauté: l'accueil s'ouvre deux fois plus vite.\n"
                           "Nouveauté: Le tri des tâches est mémorisé")
    enregistrer(d, "docs/GUIDE.md", "Réglages : groupes repliables (INV-REG-2)")
    enregistrer(d, "docs/GUIDE.md", "Guide\n\nNouveauté: un guide pas à pas pour débuter")
    assert nouveautes.entrees(d, depart, "HEAD") == [
        "L'accueil s'ouvre deux fois plus vite", "Le tri des tâches est mémorisé",
        "Réglages : groupes repliables", "Un guide pas à pas pour débuter"]


def test_entree_portant_un_motif_sensible_n_est_jamais_publiee(tmp_path):
    d, depart = depot_neuf(tmp_path)
    (d / ".sensible").write_text("# commentaire\nclient-secret\n", encoding="utf-8")
    enregistrer(d, "a.py", "x\n\nNouveauté: tableau pour Client-Secret\nNouveauté: export en PDF")
    assert nouveautes.entrees(d, depart, "HEAD") == ["Export en PDF"]


def test_versions_datees_et_suffixe_le_meme_jour():
    jour = dt.date(2026, 11, 20)
    texte = nouveautes.ajouter("", nouveautes.section(nouveautes.prochaine_version("", jour), ["A"]))
    assert nouveautes.prochaine_version(texte, jour) == "2026.11.20.2"
    texte = nouveautes.ajouter(texte, nouveautes.section("2026.11.20.2", ["B"]))
    assert texte.startswith(nouveautes.ENTETE)
    assert [s["version"] for s in nouveautes.sections(texte)] == ["2026.11.20.2", "2026.11.20"]
    assert nouveautes.sections(texte)[1]["entrees"] == ["A"]


def test_version_sans_nouveaute_visible_le_dit_simplement():
    assert "Corrections et améliorations internes" in nouveautes.section("2026.11.20", [])


def test_quoi_de_neuf_lit_le_journal_distant_absent_du_local(tmp_path):
    d, _ = depot_neuf(tmp_path)
    local = nouveautes.ajouter("", nouveautes.section("2026.11.19", ["Ancien"]))
    (d / "CHANGELOG.md").write_text(local, encoding="utf-8")
    git(d, "add", "CHANGELOG.md")
    git(d, "commit", "-q", "-m", "v1")
    git(d, "checkout", "-q", "-b", "distant")
    (d / "CHANGELOG.md").write_text(nouveautes.ajouter(local, nouveautes.section("2026.11.20", ["Neuf"])),
                                    encoding="utf-8")
    git(d, "commit", "-q", "-am", "v2")
    git(d, "checkout", "-q", "main")
    assert nouveautes.quoi_de_neuf(d, "distant") == [{"version": "2026.11.20", "entrees": ["Neuf"]}]


def test_quoi_de_neuf_sans_journal_lit_l_historique_et_ne_tombe_jamais(tmp_path):
    d, _ = depot_neuf(tmp_path)
    git(d, "checkout", "-q", "-b", "distant")
    enregistrer(d, "a.py", "x\n\nNouveauté: thème sombre")
    git(d, "checkout", "-q", "main")
    assert nouveautes.quoi_de_neuf(d, "distant") == [{"version": None, "entrees": ["Thème sombre"]}]
    assert nouveautes.quoi_de_neuf(d, "inexistante") == []


def test_script_journal_puis_release_sans_envoi(tmp_path):
    d, depart = depot_neuf(tmp_path)
    fin = enregistrer(d, "a.py", "x\n\nNouveauté: export en PDF")
    precedent = tmp_path / "ancien.md"
    precedent.write_text(nouveautes.ajouter("", nouveautes.section("2026.11.19", ["Ancien"])), encoding="utf-8")
    sortie, notes = tmp_path / "CHANGELOG.md", tmp_path / "notes.md"
    r = subprocess.run([sys.executable, str(SCRIPT), "journal", "--depot", str(d), "--depuis", depart,
                        "--jusqua", fin, "--precedent", str(precedent), "--sortie", str(sortie),
                        "--notes", str(notes), "--jour", "2026-11-20"],
                       capture_output=True, text=True, encoding="utf-8", check=True)
    assert r.stdout.strip() == "2026.11.20"
    assert [s["version"] for s in nouveautes.sections(sortie.read_text(encoding="utf-8"))] == ["2026.11.20", "2026.11.19"]
    assert notes.read_text(encoding="utf-8").startswith("- Export en PDF")
    r = subprocess.run([sys.executable, str(SCRIPT), "release", "--version", "2026.11.20", "--depot-distant",
                        "proprietaire/depot", "--cible", "abc1234", "--notes", str(notes)],
                       capture_output=True, text=True, encoding="utf-8", check=True)
    assert r.stdout.startswith("gh release create v2026.11.20 --repo proprietaire/depot --target abc1234")


def test_message_du_commit_public_reporte_les_lignes_nouveaute_sinon_quoi_de_neuf_reste_vide(tmp_path):
    # Le dépôt public reçoit un commit unique : sans ligne « Nouveauté: » dans son message, « Quoi de neuf ? »
    # n'a rien à lire (constat D6). `message` fournit ce message, de la forme que `entrees` relit.
    d, depart = depot_neuf(tmp_path)
    enregistrer(d, "a.py", "x\n\nNouveauté: export en PDF")
    fin = enregistrer(d, "a.py", "y\n\nNouveauté: thème sombre")
    r = subprocess.run([sys.executable, str(SCRIPT), "message", "--depot", str(d), "--depuis", depart,
                        "--jusqua", fin, "--jour", "2026-11-23"],
                       capture_output=True, text=True, encoding="utf-8", check=True)
    assert r.stdout.splitlines()[0] == "v2026.11.23 : Thème sombre (+1)"
    assert "Nouveauté: Export en PDF" in r.stdout and "Nouveauté: Thème sombre" in r.stdout
    public = tmp_path / "public"
    public.mkdir()
    git(public, "init", "-q", "-b", "main")
    base = enregistrer(public, "a.py", "Départ")
    sommet = enregistrer(public, "b.py", r.stdout)
    assert nouveautes.entrees(public, base, sommet) == ["Export en PDF", "Thème sombre"]


def lancer_message(d, depart, fin, *extra):
    r = subprocess.run([sys.executable, str(SCRIPT), "message", "--depot", str(d), "--depuis", depart,
                        "--jusqua", fin, "--jour", "2026-12-07", *extra],
                       capture_output=True, text=True, encoding="utf-8", check=True)
    return r.stdout


def test_message_public_dit_ce_qui_change_et_le_changelog_porte_la_meme_version(tmp_path):
    d, depart = depot_neuf(tmp_path)
    enregistrer(d, "a.py", "x\n\nNouveauté: export en PDF (INV-X)")
    fin = enregistrer(d, "a.py", "y\n\nNouveauté: thème sombre")
    precedent = tmp_path / "ancien.md"
    precedent.write_text(nouveautes.ajouter("", nouveautes.section("2026.12.07", ["Ancien"])), encoding="utf-8")
    cl = tmp_path / "CHANGELOG.md"
    sortie = lancer_message(d, depart, fin, "--precedent", str(precedent), "--changelog", str(cl))
    lignes = sortie.splitlines()
    assert lignes[0] == "v2026.12.07.2 : Thème sombre (+1)"  # même jour qu'une version existante : suffixe
    assert lignes[2:4] == ["Nouveauté: Export en PDF", "Nouveauté: Thème sombre"]
    assert lignes[-1] == "Journal complet : CHANGELOG.md"
    assert "INV" not in sortie
    sections = nouveautes.sections(cl.read_text(encoding="utf-8"))
    assert [s["version"] for s in sections] == ["2026.12.07.2", "2026.12.07"]
    assert sections[0]["entrees"] == ["Export en PDF", "Thème sombre"]


def test_message_public_sans_nouveaute_se_replie_sur_les_titres_des_enregistrements(tmp_path):
    d, depart = depot_neuf(tmp_path)
    enregistrer(d, "a.py", "Corriger le tri des tâches")
    fin = enregistrer(d, "a.py", "Alléger le chargement")
    sortie = lancer_message(d, depart, fin)
    assert sortie.splitlines()[0] == "v2026.12.07 : corrections et améliorations internes"
    assert "- Corriger le tri des tâches" in sortie and "- Alléger le chargement" in sortie
    assert "Nouveauté:" not in sortie


def test_message_public_coupe_un_theme_long_et_filtre_le_message_entier(tmp_path):
    d, depart = depot_neuf(tmp_path)
    (d / ".sensible").write_text("secretperso\n", encoding="utf-8")
    enregistrer(d, "a.py", "x\n\nNouveauté: bureau de secretperso")
    fin = enregistrer(d, "a.py", "y\n\nNouveauté: un thème très long qui dépasse largement la longueur permise "
                                 "pour un sujet de commit lisible")
    sortie = lancer_message(d, depart, fin)
    assert "secretperso" not in sortie.lower()
    sujet = sortie.splitlines()[0]
    assert sujet.endswith("…") and len(sujet) < 80
    fin = enregistrer(d, "a.py", "Titre secretperso seul")
    assert "secretperso" not in lancer_message(d, fin + "~1", fin).lower()


JOUR = dt.date(2026, 12, 7)


def publier(d, p):
    """Ce que fait la CI après `preparer` : un commit neuf portant l'arbre préparé (dépôt temporaire)."""
    return git(d, "commit-tree", p["arbre"], "-m", p["message"])


def test_preparer_premier_envoi_ajoute_le_journal_a_l_arbre_sans_toucher_la_branche(tmp_path):
    d, _ = depot_neuf(tmp_path)
    tete = enregistrer(d, "b.py", "Ajouter b\n\nNouveauté: Le bouton B apparaît.")
    p = nouveautes.preparer_publication(d, "HEAD", None, JOUR)
    assert p["version"] == "2026.12.07"
    assert p["message"].startswith("v2026.12.07 : Le bouton B apparaît\n")
    assert git(d, "show", f"{p['arbre']}:CHANGELOG.md") == p["changelog"].strip()
    assert "Le bouton B apparaît" in p["changelog"]
    assert set(git(d, "ls-tree", "--name-only", p["arbre"]).split()) == {"a.py", "b.py", "CHANGELOG.md"}
    assert git(d, "rev-parse", "HEAD") == tete
    assert "CHANGELOG.md" not in git(d, "ls-tree", "--name-only", "HEAD").split()


def test_preparer_second_envoi_ne_reprend_que_le_neuf_et_prolonge_le_journal(tmp_path):
    d, _ = depot_neuf(tmp_path)
    enregistrer(d, "b.py", "Ajouter b\n\nNouveauté: Le bouton B apparaît.")
    public = publier(d, nouveautes.preparer_publication(d, "HEAD", None, JOUR))
    enregistrer(d, "c.py", "Ajouter c\n\nNouveauté: Le tableau C se trie.")
    p = nouveautes.preparer_publication(d, "HEAD", public, JOUR)
    assert p["version"] == "2026.12.07.2"
    assert "Le tableau C se trie" in p["message"] and "bouton B" not in p["message"]
    assert [s["version"] for s in nouveautes.sections(p["changelog"])] == ["2026.12.07.2", "2026.12.07"]
    assert git(d, "show", f"{p['arbre']}:CHANGELOG.md") == p["changelog"].strip()


def test_preparer_rend_none_quand_rien_n_a_change_depuis_la_tete_publique(tmp_path):
    d, _ = depot_neuf(tmp_path)
    enregistrer(d, "b.py", "Ajouter b\n\nNouveauté: Le bouton B apparaît.")
    public = publier(d, nouveautes.preparer_publication(d, "HEAD", None, JOUR))
    assert nouveautes.preparer_publication(d, "HEAD", public, JOUR + dt.timedelta(days=1)) is None


def test_script_preparer_imprime_version_et_arbre_puis_code_3_sans_changement(tmp_path):
    d, _ = depot_neuf(tmp_path)
    enregistrer(d, "b.py", "Ajouter b\n\nNouveauté: Le résumé s'affiche à l'écran.")
    m, c = tmp_path / "message.txt", tmp_path / "journal.md"
    base = [sys.executable, str(SCRIPT), "preparer", "--depot", str(d), "--jour", "2026-12-07",
            "--message-sortie", str(m), "--changelog-sortie", str(c)]
    r = subprocess.run(base, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    version, arbre = r.stdout.split()
    assert version == "2026.12.07"
    assert "Le résumé s'affiche à l'écran" in m.read_text(encoding="utf-8")
    assert git(d, "show", f"{arbre}:CHANGELOG.md") == c.read_text(encoding="utf-8").strip()
    public = git(d, "commit-tree", arbre, "-m", m.read_text(encoding="utf-8"))
    r = subprocess.run([*base, "--public", public], capture_output=True, text=True, encoding="utf-8")
    assert (r.returncode, r.stdout) == (3, "")


def test_preparer_apres_une_version_publique_sans_journal_part_de_cette_version(tmp_path):
    """Bascule : la tête publique porte l'arbre nu d'un enregistrement de mvp (voie A, avant CHANGELOG.md)."""
    d, _ = depot_neuf(tmp_path)
    enregistrer(d, "b.py", "Ajouter b\n\nNouveauté: Le bouton B apparaît.")
    public = git(d, "commit-tree", git(d, "rev-parse", "HEAD^{tree}"), "-m", "GoldenBrain, version du jour")
    enregistrer(d, "c.py", "Ajouter c\n\nNouveauté: Le tableau C se trie.")
    p = nouveautes.preparer_publication(d, "HEAD", public, JOUR)
    assert p["version"] == "2026.12.07"
    assert "Le tableau C se trie" in p["changelog"] and "bouton B" not in p["changelog"]
