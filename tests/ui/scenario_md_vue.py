"""INV-MDVUE-1 : un fichier .md s'affiche mis en forme (titre, tableau, cases, wikilien), se lit en Source par une bascule mémorisée,
montre son frontmatter replié et n'interprète jamais le HTML brut — dans le lecteur de fichiers comme dans Notes."""
from urllib.parse import quote

import univers

CHEMIN = "Ressources/md-vue-ui/forme.md"
TEXTE = ("---\ntitre: essai\ntags: [x]\n---\n# Titre mis en forme\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n"
         "- [x] fait\n- [ ] à faire\n\nVoir [[cible-md-vue]].\n\n<img src=x onerror=\"document.title='PWNED'\"><script>document.title='PWNED'</script>\n")


def _ouvrir_lecteur(page, serveur):
    univers.ecrire(serveur.vault, CHEMIN, TEXTE)
    page.goto(page.url_serveur + "/#f=" + quote(CHEMIN, safe=""))
    page.wait_for_selector("dialog.lecteur[open] h3:has-text('Titre mis en forme')")


def test_lecteur_md_mis_en_forme(page, serveur):
    _ouvrir_lecteur(page, serveur)
    d = "dialog.lecteur"
    assert page.locator(f"{d} table td").count() == 2
    assert page.locator(f"{d} input[type=checkbox]").count() == 2 and page.locator(f"{d} input[type=checkbox]:checked").count() == 1
    assert page.locator(f"{d} a.wl", has_text="cible-md-vue").count() == 1  # wikilien cliquable comme ailleurs
    assert page.locator(f"{d} [data-id=md-rendu]").is_visible() and page.locator(f"{d} [data-id=md-pre]").is_hidden()
    assert not page.erreurs, page.erreurs


def test_lecteur_bascule_vers_source(page, serveur):
    _ouvrir_lecteur(page, serveur)
    page.click("dialog.lecteur [data-id=md-source]")
    page.wait_for_selector("dialog.lecteur pre.mv-pre:has-text('# Titre mis en forme')")
    assert page.locator("dialog.lecteur [data-id=md-rendu]").is_hidden()
    assert "titre: essai" in page.locator("dialog.lecteur pre.mv-pre").inner_text()  # le frontmatter reste dans la source, intact
    page.click("dialog.lecteur button[data-id=md-forme]")
    assert page.locator("dialog.lecteur table").count() == 1


def test_lecteur_frontmatter_replie(page, serveur):
    _ouvrir_lecteur(page, serveur)
    props = page.locator("dialog.lecteur details.mv-props")
    assert props.count() == 1 and props.get_attribute("open") is None
    assert page.locator("dialog.lecteur [data-id=md-rendu] > :not(details)", has_text="titre: essai").count() == 0  # absent du corps rendu
    props.locator("summary").click()
    assert "titre: essai" in props.inner_text()


def test_html_brut_neutralise_dans_la_vue_mise_en_forme(page, serveur):
    _ouvrir_lecteur(page, serveur)
    assert page.locator("dialog.lecteur [data-id=md-rendu] img, dialog.lecteur [data-id=md-rendu] script").count() == 0
    assert "<script>" in page.locator("dialog.lecteur [data-id=md-rendu]").inner_text()  # montré comme texte
    assert page.title() != "PWNED"


def test_notes_bascule_forme_source(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C1-MdVueUI/note-vue-md.md", TEXTE)
    for _ in range(60):
        r = page.request.get(f"{page.url_serveur}/api/vault/note?chemin=Projets/C1-MdVueUI/note-vue-md.md")
        if r.ok:
            break
        page.wait_for_timeout(500)
    page.goto(page.url_serveur + "/#n=" + quote("Projets/C1-MdVueUI/note-vue-md.md", safe=""))
    page.wait_for_selector(".note-md h3:has-text('Titre mis en forme')")
    assert page.locator(".note-md table").count() == 1
    page.click(".vue-note [data-id=md-source]")
    page.wait_for_selector(".vue-note pre.mv-pre:has-text('titre: essai')")
    page.click("button:has-text('Modifier')")  # l'édition reste l'édition du fichier entier
    page.wait_for_selector(".n-editeur")
    assert "titre: essai" in page.input_value(".n-editeur")
    assert not page.erreurs, page.erreurs
