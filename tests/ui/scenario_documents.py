"""Documents liés (INV-DOCS-1) à 1366×690 : compteur du projet, filtre par tâche, clic → route d'ouverture (interceptée,
aucune application lancée), intercalaire « Documents liés » d'une tâche avec son compteur."""

import json

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import projet
from playwright.sync_api import expect

import univers

H = {"X-Orchestrateur": "1"}
PROJET = "Projets/C1-Classeur"


def test_documents_lies_projet_filtre_ouverture_et_tache(page, serveur):
    projet(serveur, "C1-Classeur", {"dl-a": ("Tâche classeur A", ""), "dl-b": ("Tâche classeur B", "")})
    liens = {"dl-a": ["devis.pdf"], "dl-b": ["plan.pdf", "budget.xlsx"]}
    for tache, noms in liens.items():
        for nom in noms:
            univers.ecrire(serveur.vault, f"{PROJET}/pieces/{nom}", "x")
            r = page.request.post(page.url_serveur + "/api/documents/lier", headers=H,
                                  data={"tache": tache, "chemin": f"{PROJET}/pieces/{nom}"})
            assert r.status == 200, r.text()
    appels = []

    def servir(route):
        appels.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body='{"message": "ouvert"}')

    page.route("**/api/documents/ouvrir", servir)
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/")
    page.click(".ligne.t-conteneur >> text=Classeur", position={"x": 4, "y": 4})
    bouton = page.locator("[data-id=docs-conteneur]")
    expect(bouton).to_have_text("Documents liés (3)")
    expect(bouton).to_be_in_viewport()
    bouton.click()
    zone = page.locator(".docs-der [data-id=documents]")
    expect(zone.locator(".doc")).to_have_count(3)
    zone.locator("[data-id=docs-filtre]").select_option("dl-b")
    expect(zone.locator(".doc")).to_have_count(2)
    expect(zone).not_to_contain_text("devis.pdf")
    zone.locator("[data-id=doc-ouvrir]", has_text="plan.pdf").click()
    page.wait_for_selector("dialog.lecteur[open] [data-id=lecteur-cadre]")  # PDF : lecteur intégré, pas l'application du poste
    page.keyboard.press("Escape")
    assert appels == []
    if not zone.is_visible():
        bouton.click()  # le déroulant s'est refermé avec le volet de lecture
    zone.locator("[data-id=doc-ouvrir]", has_text="budget.xlsx").click()  # format illisible : route des documents liés
    expect(page.locator("#banniere")).to_contain_text("ouvert")
    assert appels == [{"de": PROJET, "chemin": str(serveur.vault.resolve() / PROJET / "pieces" / "budget.xlsx")}]

    page.goto(page.url_serveur + "/#t=dl-a")
    panneau = page.locator(".volet-t-notes")
    onglet = panneau.locator("[data-id=onglet-documents]")  # onglet à côté de « Notes », dans le même panneau
    expect(onglet.locator("[data-id=docs-compte]")).to_have_text("1")
    expect(onglet).to_be_in_viewport()
    onglet.click()
    expect(onglet).to_have_attribute("aria-selected", "true")
    expect(panneau.locator(".docs-panneau .doc")).to_have_count(1)
    expect(panneau.locator(".docs-panneau")).to_contain_text("devis.pdf")
    expect(panneau.locator(".notes-panneau")).to_be_hidden()
    panneau.locator(".p-onglet", has_text="Notes").click()  # retour aux notes : le choix est réversible
    expect(panneau.locator(".notes-panneau")).to_be_visible()
    assert not page.erreurs, page.erreurs


def test_note_du_vault_produite_par_la_tache_dans_son_onglet_et_dans_le_projet(page, serveur):
    from goldenbrain.fiches import ecrire_fiche, fiche_vide
    projet(serveur, "C1-Etudes", {"dn-a": ("Tâche étude", "")})
    univers.ecrire(serveur.vault, "Projets/C1-Etudes/architecture-offre.md", "# Architecture\n")
    fiche = serveur.vault / "Projets/C1-Etudes/taches/dn-a.md"
    resultat = "Étude rédigée : [[Projets/C1-Etudes/architecture-offre]]"
    fiche.write_text(ecrire_fiche(fiche.read_text("utf-8"), {**fiche_vide(), "resultat": resultat}), encoding="utf-8")
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#t=dn-a")
    panneau = page.locator(".volet-t-notes")
    onglet = panneau.locator("[data-id=onglet-documents]")
    expect(onglet.locator("[data-id=docs-compte]")).to_have_text("1")
    onglet.click()
    expect(panneau.locator(".docs-panneau .doc")).to_have_count(1)
    expect(panneau.locator(".docs-panneau")).to_contain_text("architecture-offre.md")
    page.goto(page.url_serveur + "/")
    page.click(".ligne.t-conteneur >> text=Etudes", position={"x": 4, "y": 4})
    bouton = page.locator("[data-id=docs-conteneur]")
    expect(bouton).to_have_text("Documents liés (1)")
    bouton.click()
    expect(page.locator(".docs-der [data-id=documents] .doc")).to_have_count(1)
    assert not page.erreurs, page.erreurs


def test_lien_sharepoint_de_la_fiche_dans_documents_lies_et_ouvert_au_navigateur(page, serveur):
    from goldenbrain.fiches import ecrire_fiche, fiche_vide
    projet(serveur, "C1-Offres", {"dw-a": ("Tâche offre SharePoint", "")})
    fiche = serveur.vault / "Projets/C1-Offres/taches/dw-a.md"
    lien = "https://contoso.sharepoint.com/sites/Offre/Documents%20partages/offre-finale.docx"
    resultat = f"Offre rédigée, à relire : {lien}"
    fiche.write_text(ecrire_fiche(fiche.read_text("utf-8"), {**fiche_vide(), "resultat": resultat}), encoding="utf-8")
    appels = []

    def servir(route):
        appels.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body='{"message": "ouvert"}')

    page.route("**/api/documents/ouvrir", servir)
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#t=dw-a")
    panneau = page.locator(".volet-t-notes")
    onglet = panneau.locator("[data-id=onglet-documents]")
    expect(onglet.locator("[data-id=docs-compte]")).to_have_text("1")
    onglet.click()
    documents = panneau.locator(".docs-panneau .doc")
    expect(documents).to_have_count(1)
    expect(documents).to_contain_text("contoso.sharepoint.com")  # domaine affiché avec le lien
    panneau.locator("[data-id=doc-ouvrir]", has_text="offre-finale.docx").click()
    expect(page.locator("#banniere")).to_contain_text("ouvert")
    assert len(appels) == 1 and appels[0]["chemin"] == lien  # navigateur du poste, pas le lecteur intégré
    assert not page.erreurs, page.erreurs


def test_documents_importants_et_autres_se_rangent_et_se_replient(page, serveur):
    from goldenbrain.fiches import ecrire_fiche, fiche_vide
    projet(serveur, "C1-Revue", {"dc-a": ("Tâche revue", "")})
    for nom in ("capture.svg", "schema.png", "offre.docx"):
        univers.ecrire(serveur.vault, f"Projets/C1-Revue/{nom}", "x")
    fiche = serveur.vault / "Projets/C1-Revue/taches/dc-a.md"
    lien = "https://contoso.sharepoint.com/sites/Revue/Documents%20partages/revue.docx"
    resultat = (f"Journal : Projets/C1-Revue/capture.svg ; visuel : Projets/C1-Revue/schema.png ; "
                f"offre : Projets/C1-Revue/offre.docx ; relecture sur {lien}")
    fiche.write_text(ecrire_fiche(fiche.read_text("utf-8"), {**fiche_vide(), "resultat": resultat}), encoding="utf-8")
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#t=dc-a")
    panneau = page.locator(".volet-t-notes")
    panneau.locator("[data-id=onglet-documents]").click()
    importants = panneau.locator("[data-id=docs-importants]")
    autres = panneau.locator("[data-id=docs-autres]")
    expect(importants).to_have_attribute("open", "")  # ouverte par défaut
    expect(importants).to_contain_text("offre.docx")
    expect(importants).to_contain_text("contoso.sharepoint.com")
    expect(autres.locator("summary")).to_be_visible()  # repliée par défaut : seul son en-tête est visible
    expect(autres.locator(".doc", has_text="capture.svg")).to_be_hidden()
    expect(autres.locator(".doc", has_text="schema.png")).to_be_hidden()
    autres.locator("summary").click()
    expect(autres.locator(".doc", has_text="capture.svg")).to_be_visible()
    expect(autres.locator(".doc", has_text="schema.png")).to_be_visible()
    assert not page.erreurs, page.erreurs
