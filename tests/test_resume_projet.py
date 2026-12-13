"""Résumé de projet (INV-RESUME-1, INV-RESUME-2) : composition bornée à 3 Ko, régénération à chaque trace, pointeur en
tête de consigne, agrégat `orch resume`, sans toucher aux fiches (INV-VAULT-1)."""

from argparse import Namespace

from fastapi.testclient import TestClient

from goldenbrain import api, cli_reflexes, logbook_files, resume_projet, subagents
from goldenbrain.moteur import Moteur
from conftest import ecrire, tache_md

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
ALPHA = "Projets/C1-Alpha"


def texte(racine, rel):
    return (racine / rel).read_text(encoding="utf-8")


def test_composer_liste_les_ouvertes_par_statut_et_les_decisions(vault, racine):
    ecrire(racine, f"{ALPHA}/taches/cloturee.md", tache_md(statut="fait", titre="Close"))
    ecrire(racine, f"{ALPHA}/taches/encours.md", tache_md(statut="en-cours", titre="En route"))
    fiche = racine / ALPHA / "taches" / "encours.md"
    fiche.write_text(fiche.read_text("utf-8") + "\n## Traces\n- 2026-12-01 10:00 — Décision : garder le module\n"
                     "- 2026-12-02 10:00 — simple étape\n", encoding="utf-8")
    corps = resume_projet.composer(vault, ALPHA, "2026-12-10 09:00")
    assert "- en-cours (1) : [[encours]] En route" in corps
    assert "- Prochain pas" not in corps  # aucune fiche ouverte ne porte de prochain pas
    assert "[[cloturee]]" not in corps  # une tâche close n'est pas listée parmi les ouvertes
    assert "Décision : garder le module" in corps and "simple étape" not in corps
    assert corps.startswith("---\ntype: resume-projet\nprojet: C1-Alpha\n")
    bloc = corps.split("<!-- orchestrateur:synthese -->\n")[1].split("<!-- orchestrateur:synthese-fin -->")[0]
    assert len(bloc.strip().split("\n")) <= resume_projet.MAX_LINES  # INV-RESUME-3


def test_composer_reste_sous_3_ko_meme_avec_beaucoup_de_taches(vault, racine):
    for i in range(300):
        ecrire(racine, f"{ALPHA}/taches/t{i:03d}.md", tache_md(titre="Titre très long " * 8))
    corps = resume_projet.composer(vault, ALPHA, "2026-12-10 09:00")
    assert len(corps.encode("utf-8")) <= resume_projet.BOUND
    assert "autre(s) ouverte(s)" in corps  # la troncature s'annonce, elle ne se devine pas
    assert corps.count("\n") < 40


def test_composer_montre_chaque_statut_meme_quand_un_seul_deborde(vault, racine):
    for i in range(60):
        ecrire(racine, f"{ALPHA}/taches/t{i:03d}.md", tache_md(statut="a-faire", titre=f"Attente {i}"))
    ecrire(racine, f"{ALPHA}/taches/encours.md", tache_md(statut="en-cours", titre="En route"))
    corps = resume_projet.composer(vault, ALPHA, "2026-12-10 09:00")
    assert "- en-cours (1) : [[encours]] En route" in corps  # « a-faire », premier trié, n'évince plus les autres
    bloc = corps.split("<!-- orchestrateur:synthese -->\n")[1].split("<!-- orchestrateur:synthese-fin -->")[0]
    assert len(bloc.strip().split("\n")) <= resume_projet.MAX_LINES  # INV-RESUME-3


def test_parts_egales_puis_reste_aux_statuts_fournis():
    assert resume_projet._shares({"a": 50, "b": 1, "c": 3}, 8) == {"a": 4, "b": 1, "c": 3}
    assert resume_projet._shares({"a": 5, "b": 5}, 1) == {"a": 1, "b": 0}
    assert resume_projet._shares({}, 8) == {}


def test_regenerer_n_ecrit_que_le_resume_et_laisse_les_fiches_a_l_octet(vault, racine):
    avant = (racine / ALPHA / "taches" / "mere.md").read_bytes()
    chemin = resume_projet.regenerer(vault, "mere")
    assert chemin == racine / ALPHA / "_RESUME.md" and chemin.is_file()
    assert (racine / ALPHA / "taches" / "mere.md").read_bytes() == avant  # INV-VAULT-1


def test_hors_projet_rien_n_est_ecrit(vault, racine):
    assert resume_projet.regenerer(vault, "fermee") is None  # _meta/taches : pas un projet
    assert resume_projet.instruction(vault, "fermee") == ""
    assert not (racine / "_meta" / "_RESUME.md").exists()


def test_consigne_pointe_le_resume_et_le_retablit_s_il_manque(vault, racine):
    assert not (racine / ALPHA / "_RESUME.md").exists()
    c = resume_projet.instruction(vault, "mere")
    assert "Projets/C1-Alpha/_RESUME.md" in c and "orch resume mere" in c
    assert (racine / ALPHA / "_RESUME.md").is_file()


def test_resume_tache_donne_l_etat_exact_et_les_dernieres_traces(vault, racine):
    fiche = racine / ALPHA / "taches" / "mere.md"
    fiche.write_text(fiche.read_text("utf-8") + "\n## Traces\n" +
                     "".join(f"- 2026-12-0{i} 10:00 — étape {i}\n" for i in range(1, 8)), encoding="utf-8")
    r = resume_projet.resume_tache(vault, "mere")
    assert r["id"] == "mere" and r["titre"] == "Mère" and r["statut"] == "a-faire"
    assert [t["texte"] for t in r["traces"]] == [f"étape {i}" for i in range(3, 8)]  # cinq dernières


def test_traces_du_journal_vues_avec_celles_de_la_fiche(vault, racine):
    """INV-NIVEAUX-1 : une tâche d'avant le journal garde des traces dans son corps ; les suivantes vont au journal."""
    fiche = racine / ALPHA / "taches" / "mere.md"
    fiche.write_text(fiche.read_text("utf-8") + "\n## Traces\n- 2026-12-01 10:00 — ancienne\n", encoding="utf-8")
    vault.consigner("mere", "Traces", "- 2026-12-12 10:00 — Décision : garder le journal")
    assert "Décision : garder le journal" not in fiche.read_text("utf-8")
    assert [t["texte"] for t in resume_projet.resume_tache(vault, "mere")["traces"]] == [
        "ancienne", "Décision : garder le journal"]
    assert "[[mere]] — Décision : garder le journal" in resume_projet.composer(vault, ALPHA, "2026-12-12 11:00")
    assert logbook_files.trace_lines(fiche) == [
        "- 2026-12-01 10:00 — ancienne", "- 2026-12-12 10:00 — Décision : garder le journal"]
    assert subagents.traces_of(vault, "mere") == 2


def test_route_trace_regenere_le_resume(config, vault, racine, faux):
    moteur = Moteur(config, vault, {"faux": faux})
    with TestClient(api.creer_app(config, moteur), base_url=BASE) as client:
        r = client.post("/api/taches/mere/traces", json={"texte": "Résultat : porte verte", "documents": []}, headers=H)
        assert r.status_code == 200, r.text
        assert "Résultat : porte verte" in texte(racine, f"{ALPHA}/_RESUME.md")
        g = client.get("/api/taches/mere/resume", headers=H)
        assert g.status_code == 200 and g.json()["traces"][-1]["texte"] == "Résultat : porte verte"


def test_cli_resume_affiche_l_etat(capsys):
    recu = {}

    def appeler(methode, chemin, corps=None):
        recu["appel"] = (methode, chemin)
        return {"id": "mere", "titre": "Mère", "statut": "a-faire",
                "fiche": {"situation": "en cours", "reste": "", "prochain_pas": "tester"},
                "registre": {"texte": "état court"}, "traces": [{"quand": "2026-12-01 10:00", "texte": "fait"}]}

    sortie = cli_reflexes.executer(Namespace(commande="resume", id="mere"), appeler, lambda x: x)
    assert recu["appel"] == ("GET", "/taches/mere/resume")
    assert sortie[0] == "mere — Mère (a-faire)" and "situation : en cours" in sortie
    assert "reste" not in " ".join(sortie)  # un champ vide ne s'affiche pas
    assert "- 2026-12-01 10:00 — fait" in sortie
