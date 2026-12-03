"""Création humaine (INV-EXECUTANT-1) : sans cocher « Garder pour moi », la tâche est confiée à l'IA et lancée
(mission = titre + description) ; case cochée, tâche « Moi » sans tour ; création refusée, la saisie est conservée."""

import json

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, projet


def _creer(page, titre, description, garder=False):
    page.click("#btn-nouvelle")
    page.fill("input[name=titre]", titre)
    page.fill("textarea[name=description]", description)
    assert not page.locator("input[name=garder]").is_checked()  # décochée à chaque ouverture
    if garder:
        page.check("input[name=garder]")
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click(".dlg-actions .primaire")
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
