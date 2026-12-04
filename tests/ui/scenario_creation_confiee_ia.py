"""Création humaine (INV-EXECUTANT-1) : sans cocher « Garder pour moi », la tâche est confiée à l'IA et lancée
(mission = titre + description) ; case cochée, tâche « Moi » sans tour ; création refusée, la saisie est conservée."""

import json

import pytest
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, projet


_CREEES = []


@pytest.fixture(autouse=True)
def retirer_les_creees(serveur):
    """Une tâche créée sans projet naît à l'arrivée, hors des projets que `nettoyer_vault` retire : sa marque
    d'urgence resterait au bandeau des scénarios suivants (serveur partagé)."""
    yield
    while _CREEES:
        for f in serveur.vault.rglob(f"{_CREEES.pop()}.md"):
            f.unlink()


def _creer(page, titre, description, garder=False, urgente=False):
    page.click("#btn-nouvelle")
    page.fill("input[name=titre]", titre)
    page.fill("textarea[name=description]", description)
    assert not page.locator("input[name=garder]").is_checked()  # décochée à chaque ouverture
    if garder:
        page.check("input[name=garder]")
    assert not page.locator("input[name=urgente]").is_checked()  # décochée à chaque ouverture
    if urgente:
        page.check("input[name=urgente]")
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click(".dlg-actions .primaire")
    _CREEES.append(rep.value.json()["id"] if rep.value.status == 201 else "-")
    return rep.value


def _espion(page):
    envois = []
    page.on("request", lambda r: envois.append(json.loads(r.post_data)) if r.method == "POST" and r.url.endswith("/api/taches") else None)
    return envois


def test_creation_par_defaut_confiee_a_l_ia_et_lancee(page, serveur):
    projet(serveur, "C1-Confiee", {"cf-a": ("Tâche existante cf", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    charger(page)
    envois = _espion(page)
    rep = _creer(page, "Compiler le rapport trimestriel cf", "Rassembler les chiffres de vente")
    assert rep.status == 201
    assert envois[0]["lancer"] is True and "executant" not in envois[0]
    assert envois[0]["mission"] == "Compiler le rapport trimestriel cf\n\nRassembler les chiffres de vente"
    nt = page.request.get(f"{page.url_serveur}/api/taches/{rep.json()['id']}").json()
    assert nt["executant"] == "ia"


def test_case_cochee_garde_la_tache_pour_l_humain_sans_tour(page, serveur):
    projet(serveur, "C1-Gardee", {"gd-a": ("Tâche existante gd", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    charger(page)
    envois = _espion(page)
    rep = _creer(page, "Appeler le notaire gd", "Fixer le rendez-vous", garder=True)
    assert rep.status == 201 and envois[0]["lancer"] is False and envois[0]["executant"] == "humain"
    nt = page.request.get(f"{page.url_serveur}/api/taches/{rep.json()['id']}").json()
    assert nt["executant"] == "humain" and nt["statut"] == "a-faire"


def test_creation_refusee_conserve_le_texte_saisi(page, serveur):
    projet(serveur, "C1-Refusee", {"rf-a": ("Tâche existante rf", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    charger(page)
    page.route("**/api/taches", lambda route: route.fulfill(status=400, content_type="application/json", body='{"detail": "refus simulé"}') if route.request.method == "POST" else route.continue_())
    _creer(page, "Préparer la réunion rf", "Ordre du jour et pièces")
    page.wait_for_selector("input[name=titre]")  # le dialogue se rouvre
    assert page.input_value("input[name=titre]") == "Préparer la réunion rf"
    assert page.input_value("textarea[name=description]") == "Ordre du jour et pièces"


def _fiche(serveur, projet_nom, ident):
    return next(serveur.vault.rglob(f"{ident}.md")).read_text(encoding="utf-8")


def test_case_urgente_marque_la_tache_et_l_affiche_au_bandeau(page, serveur):
    projet(serveur, "C1-Urgente", {"ug-a": ("Tâche existante ug", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    charger(page)
    ident = _creer(page, "Payer la taxe ug", "Avant vendredi", garder=True, urgente=True).json()["id"]
    page.wait_for_selector(f"#urgences [data-id=urgence][data-tache='{ident}']")
    nt = page.request.get(f"{page.url_serveur}/api/taches/{ident}").json()
    assert nt["executant"] == "humain" and nt["statut"] == "a-faire"  # indépendante de « Garder pour moi » : humaine, sans tour
    assert "urgent:" in _fiche(serveur, "C1-Urgente", ident)


def test_urgente_decochee_ne_marque_rien_et_echec_du_marquage_garde_la_tache(page, serveur):
    projet(serveur, "C1-NonUrgente", {"nu-a": ("Tâche existante nu", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    charger(page)
    ident = _creer(page, "Ranger les factures nu", "").json()["id"]
    assert page.locator("#urgences [data-id=urgence]").count() == 0
    assert "urgent:" not in _fiche(serveur, "C1-NonUrgente", ident)
    page.route("**/urgente", lambda route: route.fulfill(status=500, content_type="application/json", body='{"detail": "marquage refusé"}'))
    rep = _creer(page, "Relire le bail nu", "", urgente=True)
    assert rep.status == 201  # créée malgré l'échec du marquage
    assert "urgent:" not in _fiche(serveur, "C1-NonUrgente", rep.json()["id"])
    assert page.locator("#urgences [data-id=urgence]").count() == 0
