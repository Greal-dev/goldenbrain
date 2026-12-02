"""Mentions de documents (INV-LECTEUR-1, INV-DOCS-1) à 1366×690 : un fichier cité dans l'encart ou la fiche est un lien qui ouvre le
lecteur intégré ; un nom seul se résout par les Documents liés de la tâche (ambigu ou inconnu : texte) ; un clic dans « Documents
liés » ouvre le lecteur pour un format lisible et la route du poste (interceptée) pour les autres."""
import json

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import projet
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}
PROJET = "Projets/C1-Mentions"
BLOC = ("\n<!-- orchestrateur:debut -->\n## Fiche\n- **Fait** : x\n- **Résultat** : {res}\n- **Essai** : lancer\n"
        "- **Situation** : \n- **Reste à faire** : \n- **Prochain pas** : \n<!-- orchestrateur:fin -->\n")


def _preparer(page, serveur, resultat):
    projet(serveur, "C1-Mentions", {})
    univers.ecrire(serveur.vault, f"{PROJET}/taches/mn-a.md", univers.tache("Tâche mentions", statut="en-cours") + BLOC.format(res=resultat))
    for chemin, texte in [("pieces/etude.md", "# Étude rendue\n\ncorps"), ("pieces/a/notes.md", "# A"), ("pieces/b/notes.md", "# B"),
                          ("pieces/plan.pdf", "%PDF-1.4"), ("pieces/devis.docx", "binaire")]:
        univers.ecrire(serveur.vault, f"{PROJET}/{chemin}", texte)
        r = page.request.post(page.url_serveur + "/api/documents/lier", headers=H, data={"tache": "mn-a", "chemin": f"{PROJET}/{chemin}"})
        assert r.status == 200, r.text()
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#t=mn-a")
    page.wait_for_selector(".d-une")


def test_mention_dans_l_encart_ouvre_le_lecteur_et_le_nom_ambigu_reste_du_texte(page, serveur):
    _preparer(page, serveur, "Livré : etude.md, notes.md et fantome.md.")
    encart = page.locator("[data-id=encart-etat] [data-ligne=fait] .encart-txt")
    liens = encart.locator("a.wl")
    expect(liens).to_have_count(1)  # etude.md seul : notes.md est ambigu, fantome.md inconnu
    expect(liens).to_have_text("etude.md")
    expect(page.locator(".f-champ a.wl[data-fichier$='etude.md']")).to_have_count(1)  # même chemin de rendu dans la fiche
    liens.click()
    page.wait_for_selector("dialog.lecteur[open] h3:has-text('Étude rendue')")
    expect(page.locator("[data-id=lecteur-notes]")).to_be_visible()  # note du vault : « Modifier dans Notes »
    assert not page.erreurs, page.erreurs


def test_relatif_au_vault_cite_en_clair_est_un_lien(page, serveur):
    _preparer(page, serveur, f"Voir {PROJET}/pieces/etude.md pour le détail.")
    page.locator("[data-id=encart-etat] a.wl").click()
    page.wait_for_selector("dialog.lecteur[open] h3:has-text('Étude rendue')")
    assert not page.erreurs, page.erreurs


def test_documents_lies_ouvrent_le_lecteur_sauf_format_illisible(page, serveur):
    _preparer(page, serveur, "RAS")
    appels = []

    def servir(route):
        appels.append(json.loads(route.request.post_data))
        route.fulfill(status=200, content_type="application/json", body='{"message": "ouvert au poste"}')

    page.route("**/api/documents/ouvrir", servir)
    page.locator("[data-id=onglet-documents]").click()
    zone = page.locator(".docs-panneau")
    zone.locator("[data-id=doc-ouvrir]", has_text="plan.pdf").click()
    page.wait_for_selector("dialog.lecteur[open] [data-id=lecteur-cadre]")
    page.keyboard.press("Escape")
    zone.locator("[data-id=doc-ouvrir]", has_text="etude.md").click()
    page.wait_for_selector("dialog.lecteur[open] h3:has-text('Étude rendue')")
    page.keyboard.press("Escape")
    assert appels == []  # ni le PDF ni la note ne partent à l'application du poste
    zone.locator("[data-id=doc-ouvrir]", has_text="devis.docx").click()
    expect(page.locator("#banniere")).to_contain_text("ouvert au poste")
    assert [a["chemin"].rsplit("/", 1)[-1] for a in appels] == ["devis.docx"]
    assert page.locator("dialog.lecteur").count() == 0
    assert not page.erreurs, page.erreurs
