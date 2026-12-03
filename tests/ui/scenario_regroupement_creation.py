"""Création au-delà du plafond (INV-PLAFOND-1, INV-PLAFOND-2) : 409 → « nouveau groupe » accepté → la reprise
renvoie la demande d'origine intacte, la tâche est lancée et ne porte pas la nature du regroupement."""

import json

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, projet

H = {"X-Orchestrateur": "1"}
DEMANDE = "Choisir les dates et décider du budget du voyage"


def test_creation_apres_regroupement_lance_la_tache_avec_sa_demande(page, serveur):
    projet(serveur, "C1-Regroupe", {"rg-a": ("Livrer le module a", ""), "rg-b": ("Livrer le module b", "")})
    page.set_viewport_size({"width": 1366, "height": 690})
    api = page.url_serveur + "/api"
    cont = next(c["id"] for c in page.request.get(api + "/conteneurs").json() if c["titre"] == "Regroupe")
    assert page.request.put(api + "/rangement", headers=H, data={"plafond": 2, "natures_separees": True}).ok
    assert page.request.put(api + "/execution", headers=H, data={"noeud": cont, "reglage": "regroupee"}).ok
    try:
        envois = []
        page.on("request", lambda r: envois.append(r) if r.method == "POST" and r.url.endswith("/api/taches") else None)
        charger(page)
        page.click("#btn-nouvelle")
        page.fill("input[name=titre]", "Etudier voyage à Paris rg")
        page.fill("textarea[name=description]", DEMANDE)
        page.select_option("select[name=conteneur]", cont)
        page.check("input[name=lancer]")
        page.click(".dlg-actions .primaire")
        page.wait_for_selector("[data-geste=nouveau_groupe] button")
        with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST" and r.status == 201) as rep:
            page.click("[data-geste=nouveau_groupe] button")
        premier, second = json.loads(envois[0].post_data), json.loads(envois[1].post_data)
        assert second["groupe"] and all(second[k] == premier[k] for k in ("titre", "description", "lancer", "conteneur"))
        assert second["description"] == DEMANDE and second["lancer"] is True
        nt = page.request.get(f"{api}/taches/{rep.value.json()['id']}").json()
        assert nt["statut"] != "a-faire" and not nt.get("genre")  # lancée sur place ; nature du seul regroupement
        assert page.request.get(f"{api}/taches/{nt['parent']}").json()["genre"] == "pilotage"
        assert [e for e in page.erreurs if "409" not in e] == [], page.erreurs  # le 409 du plafond est attendu
    finally:
        page.request.put(api + "/rangement", headers=H, data={"plafond": 10, "natures_separees": True})
