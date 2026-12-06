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


# INV-MDVUE-2 : titres repliables en cascade.
PLIS = ("# Veille\n\n## Idée A\n\n### Explication A1\n\nDétail A1 [[cible-md-vue]].\n\n- puce A1\n\n### Explication A2\n\nDétail A2.\n\n"
        "## Idée B <script>x</script>\n\n### Explication B1\n\nDétail B1.\n")
CH_PLIS = "Ressources/md-vue-ui/plis.md"
R = "dialog.lecteur [data-id=md-rendu]"


def _ouvrir_plis(page, serveur, texte=PLIS, chemin=CH_PLIS):
    univers.ecrire(serveur.vault, chemin, texte)
    page.goto(page.url_serveur + "/#f=" + quote(chemin, safe=""))
    page.wait_for_selector(f"{R} h3:has-text('Veille'), {R} h3:has-text('Seul')")


def test_plis_etat_initial_niveaux_1_2(page, serveur):
    _ouvrir_plis(page, serveur)
    assert page.locator(f"{R} h4").count() == 2 and page.locator(f"{R} h4").first.is_visible()
    assert page.locator(f"{R} h5:has-text('Explication A1')").is_visible()  # ### visible
    assert page.locator(f"{R} p:has-text('Détail A1')").is_hidden()  # paragraphe caché
    assert page.locator(f"{R} .mp-bt").first.get_attribute("aria-expanded") == "true"
    assert page.locator(f"{R} h3 .mp-bt").count() == 0  # le # n'est jamais repliable
    assert not page.erreurs, page.erreurs


def test_plis_clic_sur_titre_deplie_son_paragraphe(page, serveur):
    _ouvrir_plis(page, serveur)
    page.click(f"{R} h5:has-text('Explication A1')")
    assert page.locator(f"{R} p:has-text('Détail A1')").is_visible()
    assert page.locator(f"{R} li:has-text('puce A1')").is_visible() and page.locator(f"{R} a.wl").is_visible()  # contenu intact
    assert page.locator(f"{R} p:has-text('Détail A2')").is_hidden()
    page.locator(f"{R} h5:has-text('Explication A1') .mp-bt").click()  # chevron : accessible au clavier, referme
    assert page.locator(f"{R} p:has-text('Détail A1')").is_hidden()


def test_plis_tout_replier_ne_montre_que_les_h2(page, serveur):
    _ouvrir_plis(page, serveur)
    page.click(f"{R} [data-id=md-plis-replie]")
    assert page.locator(f"{R} h4").first.is_visible() and page.locator(f"{R} h5").first.is_hidden()
    page.click(f"{R} [data-id=md-plis-deplie]")
    assert page.locator(f"{R} p:has-text('Détail B1')").is_visible()


def test_plis_etat_memorise_au_rechargement(page, serveur):
    _ouvrir_plis(page, serveur)
    page.click(f"{R} [data-id=md-plis-replie]")
    page.reload()
    page.wait_for_selector(f"{R} h3:has-text('Veille')")
    assert page.locator(f"{R} h5").first.is_hidden() and page.locator(f"{R} [data-id=md-plis-replie]").get_attribute("aria-pressed") == "true"
    page.click(f"{R} [data-id=md-plis-niveaux]")  # réversible
    assert page.locator(f"{R} h5").first.is_visible()


def test_plis_note_sans_h2_sans_barre(page, serveur):
    _ouvrir_plis(page, serveur, "# Seul\n\nTexte.\n\nCorps.\n", "Ressources/md-vue-ui/sans-h2.md")
    assert page.locator(f"{R} [data-id=md-plis]").count() == 0 and page.locator(f"{R} .mp-bt").count() == 0
    assert page.locator(f"{R} p:has-text('Corps')").is_visible()


def test_plis_titre_avec_balise_reste_echappe(page, serveur):
    _ouvrir_plis(page, serveur)
    assert page.locator(f"{R} script").count() == 0
    assert "<script>x</script>" in page.locator(f"{R} h4").nth(1).inner_text()


def test_plis_impression_deplie_tout(page, serveur):
    _ouvrir_plis(page, serveur)
    page.evaluate("window.dispatchEvent(new Event('beforeprint'))")
    assert page.locator(f"{R} p:has-text('Détail A1')").is_visible()
    page.evaluate("window.dispatchEvent(new Event('afterprint'))")
    assert page.locator(f"{R} p:has-text('Détail A1')").is_hidden()


def test_plis_notes_memorisation_par_note(page, serveur):
    chemin = "Projets/C1-MdVueUI/note-plis.md"
    univers.ecrire(serveur.vault, chemin, PLIS)
    for _ in range(60):
        if page.request.get(f"{page.url_serveur}/api/vault/note?chemin={chemin}").ok:
            break
        page.wait_for_timeout(500)
    page.goto(page.url_serveur + "/#n=" + quote(chemin, safe=""))
    page.wait_for_selector(".note-md [data-id=md-plis]")
    page.click(".note-md [data-id=md-plis-deplie]")
    page.reload()
    page.wait_for_selector(".note-md [data-id=md-plis]")
    assert page.locator(".note-md p:has-text('Détail A1')").is_visible()
    assert not page.erreurs, page.erreurs
