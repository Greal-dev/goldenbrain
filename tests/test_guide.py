"""Guide d'utilisation (INV-GUIDE-1) : route en texte brut, `orch guide`, porte rouge si une section manque."""

import json

from fastapi.testclient import TestClient

from orchestrateur import api, cli, guide
from orchestrateur.moteur import Moteur


def test_route_rend_le_guide_en_texte_brut(config, vault, faux):
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as c:
        r = c.get("/api/guide")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/markdown")
    assert r.text.startswith("# Guide de GoldenBrain") and "## Pour un agent IA" in r.text


def test_orch_guide_imprime_le_guide_sans_serveur(capsys):
    assert cli.main(["guide"]) == 0
    assert capsys.readouterr().out.startswith("# Guide de GoldenBrain")


def test_le_guide_du_depot_couvre_tout_le_registre():
    assert guide.manquements(guide.lire()) == []


def test_section_retiree_rend_la_porte_rouge():
    texte = guide.lire().replace("### Routines\n", "### Routines programmées\n")
    assert any("« Routines »" in e for e in guide.manquements(texte))


def test_date_de_mise_a_jour_absente_rend_la_porte_rouge():
    texte = guide.lire().replace("Mis à jour le", "Revu le", 1)
    assert any("Mis à jour le" in e for e in guide.manquements(texte))


def test_ancre_incoherente_avec_son_titre_est_signalee():
    assert guide.manquements("## Réglages\nMis à jour le 2026-01-01.\n", {"parametres": "Réglages"})


def test_titre_reformule_garde_son_ancre_explicite():
    texte = "## Ordinateurs d'appoint {#executeurs-distants}\nMis à jour le 2026-01-01.\n"
    assert guide.manquements(texte, {"executeurs-distants": "Ordinateurs d'appoint"}) == []
    assert guide.manquements(texte, {"autre": "Ordinateurs d'appoint"})


def test_traduction_plus_ancienne_que_le_francais_rend_la_porte_rouge(tmp_path, monkeypatch):
    ancres = "\n".join(f"## Titre {{#{a}}}" for a in guide.SECTIONS)
    (tmp_path / "GUIDE.md").write_text("# Guide\n\nMis à jour le 2026-12-04.\n", encoding="utf-8")
    for code, ligne in (("en", "Updated on 2026-12-04."), ("de", "Aktualisiert am 2026-12-05."),
                        ("es", "Actualizado el 2026-11-28.")):
        (tmp_path / f"GUIDE.{code}.md").write_text(f"# Guide\n\n{ligne}\n\n{ancres}\n", encoding="utf-8")
    _suivre(tmp_path)
    monkeypatch.setattr(guide, "FICHIER", tmp_path / "GUIDE.md")
    erreurs = guide.manquements_traduits()
    assert len(erreurs) == 1 and "GUIDE.es.md" in erreurs[0] and "2026-11-28" in erreurs[0]


def test_retouche_du_francais_le_meme_jour_rend_les_traductions_perimees(tmp_path, monkeypatch):
    ancres = "\n".join(f"## Titre {{#{a}}}" for a in guide.SECTIONS)
    (tmp_path / "GUIDE.md").write_text("# Guide\n\nMis à jour le 2026-12-04.\n", encoding="utf-8")
    for code in ("en", "de", "es"):
        (tmp_path / f"GUIDE.{code}.md").write_text(f"# Guide\n\nUpdated on 2026-12-04.\n\n{ancres}\n", encoding="utf-8")
    _suivre(tmp_path)
    monkeypatch.setattr(guide, "FICHIER", tmp_path / "GUIDE.md")
    assert guide.manquements_traduits() == []
    (tmp_path / "GUIDE.md").write_text("# Guide\n\nMis à jour le 2026-12-04.\n\nRetouche.\n", encoding="utf-8")
    erreurs = guide.manquements_traduits()
    assert len(erreurs) == 3 and all("GUIDE.traductions.json" in e for e in erreurs)


def _suivre(dossier):
    """Les trois traductions déclarent suivre le guide français tel qu'il est écrit dans `dossier`."""
    e = guide.empreinte(guide.lire(dossier / "GUIDE.md"))
    (dossier / "GUIDE.traductions.json").write_text(json.dumps({c: e for c in ("en", "de", "es")}), encoding="utf-8")


def test_ancre_sans_accents_ni_ponctuation():
    assert guide.ancre("Mise à jour d'un clic") == "mise-a-jour-d-un-clic"
    assert guide.ancre("Service au démarrage (Linux)") == "service-au-demarrage-linux"
