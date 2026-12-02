"""Scénario « Ranger avec l'archiviste » (INV-ARCHIVISTE-1), écran 1366×690 : nouvelle note, bouton mis en avant,
discussion à deux échanges (révision sur réponse libre), « Déplacer ici » — la note et le lien entrant suivent."""

import univers

DOSSIER = "Inbox-Archiviste"


def test_nouvelle_note_rangee_par_l_archiviste(page, serveur):
    page.set_viewport_size({"width": 1366, "height": 690})
    univers.ecrire(serveur.vault, f"{DOSSIER}/source-arch.md", "# Source\n\nVoir [[Inbox-Archiviste/brouillon-arch]].\n")
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    page.click("#onglet-notes")
    page.click(f".ligne.t-dossier >> text={DOSSIER}")
    page.click(".ligne.t-note >> text=source-arch")
    page.wait_for_selector(".vue-note .d-titre")

    page.click(".n-barre button:has-text('Nouvelle note')")
    page.fill("dialog[open] input[name=nom]", "brouillon-arch")
    page.click("dialog[open] button:has-text('Créer')")
    page.wait_for_selector(".n-editeur")
    page.click("button:has-text('Terminer')")
    bouton = page.locator(".n-barre [data-archiviste=ouvrir]")
    bouton.wait_for()
    assert "primaire" in bouton.get_attribute("class")  # mis en avant sur une note neuve
    bouton.click()

    disc = page.locator("[data-archiviste=discussion]")
    disc.locator("[data-archiviste=reponse]").first.wait_for()
    assert "Ressources/Archiviste/brouillon-arch.md" in disc.locator("[data-proposition=emplacement]").first.inner_text()
    page.fill("[data-archiviste=champ]", "plutôt dans Ressources/Classement")
    page.press("[data-archiviste=champ]", "Enter")
    seconde = disc.locator("[data-archiviste=reponse]").nth(1)
    seconde.wait_for()
    assert "Ressources/Classement/brouillon-arch.md" in seconde.inner_text()
    deplacer = seconde.locator("[data-proposition=emplacement] button")
    assert deplacer.is_visible()
    deplacer.click()

    page.wait_for_selector(".vue-note .fil >> text=Classement")
    page.locator("[data-archiviste=deplacee]").wait_for()  # la discussion suit la note déplacée
    assert (serveur.vault / "Ressources/Classement/brouillon-arch.md").is_file()
    assert not (serveur.vault / DOSSIER / "brouillon-arch.md").exists()
    assert "[[Ressources/Classement/brouillon-arch]]" in (serveur.vault / DOSSIER / "source-arch.md").read_text(encoding="utf-8")
    assert not page.erreurs, page.erreurs
