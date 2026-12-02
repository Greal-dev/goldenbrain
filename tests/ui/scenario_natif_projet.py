"""INV-NATIF-1 sur un projet : le bouton « Terminal » de l'en-tête appelle la route native avec le bon projet.
Aucun terminal : la route est servie par `page.route`."""

import json

import univers

PROJET = "Projets/C1-Pilote"


def test_bouton_terminal_dans_l_en_tete_du_projet(page, serveur):
    univers.ecrire(serveur.vault, f"{PROJET}/contexte.md",
                   "---\ntype: contexte\ncasquette: C1-Pro\nnom: Projet piloté\n---\n")
    univers.ecrire(serveur.vault, f"{PROJET}/taches/existante.md", univers.tache("Tâche existante"))
    appels = []

    def servir(route):
        appels.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json",
                      body='{"tache": "t", "harnais": "claude", "session": "s"}')

    page.route("**/api/pilotage/natif", servir)
    page.goto(page.url_serveur + "/")
    assert page.locator("[data-pilotage-natif]").is_hidden()  # vue d'ensemble : aucun projet choisi
    page.click(".ligne.t-conteneur >> text=Projet piloté", position={"x": 4, "y": 4})
    bouton = page.locator("[data-pilotage-natif]")
    bouton.wait_for()
    assert bouton.inner_text() == "Terminal" and bouton.get_attribute("title")
    bouton.click()
    page.wait_for_selector("text=Interface native ouverte (claude)")
    assert appels == [{"noeud": PROJET}]
    assert not page.erreurs, page.erreurs
