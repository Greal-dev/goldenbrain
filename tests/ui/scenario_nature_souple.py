"""Écart de nature à la création (INV-PLAFOND-3) : aucun 409 pour l'utilisateur, la tâche naît où il l'a demandée,
un bandeau discret propose « Ranger », facultatif ; le geste range la tâche sous un regroupement."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, projet


def test_creation_sans_409_puis_suggestion_facultative_rangee_a_la_demande(page, serveur):
    projet(serveur, "C1-Souple", {"sp-a": ("Livrer le module a", ""), "sp-b": ("Livrer le module b", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    api = page.url_serveur + "/api"
    cont = next(c["id"] for c in page.request.get(api + "/conteneurs").json() if c["titre"] == "Souple")
    charger(page)
    page.click("#btn-nouvelle")
    page.fill("input[name=titre]", "Etudier voyage à Paris sp")
    page.fill("textarea[name=description]", "Choisir les dates et décider du budget du voyage")
    page.select_option("select[name=conteneur]", cont)
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click(".dlg-actions .primaire")
    assert rep.value.status == 201 and rep.value.json()["suggestion"]["genre"] == "pilotage"
    ident = rep.value.json()["id"]
    page.wait_for_selector("[data-id=banniere-action]")
    assert page.locator("[data-geste]").count() == 0  # pas de dialogue de rangement
    assert page.request.get(f"{api}/taches/{ident}").json()["parent"] is None  # là où l'utilisateur l'a demandée
    # L'agent lancé à la création rend la tâche indéplaçable (INV-VERROU-1) : le geste ne s'essaie qu'une fois son tour fini.
    for _ in range(80):
        if page.request.get(f"{api}/taches/{ident}").json()["etat_execution"] not in ("en_cours", "en_file"):
            break
        page.wait_for_timeout(100)
    with page.expect_response(lambda r: r.url.endswith(f"/api/taches/{ident}/ranger")) as rg:
        page.click("[data-id=banniere-action]")
    assert rg.value.status == 200
    parent = page.request.get(f"{api}/taches/{ident}").json()["parent"]
    assert page.request.get(f"{api}/taches/{parent}").json()["genre"] == "pilotage"
    assert [e for e in page.erreurs if "409" in e] == [], page.erreurs
