"""Lecteur de fichiers (INV-LECTEUR-1) : un .md se lit rendu, un .html reste isolé (son script ne s'exécute pas), un .docx part à
l'application du poste (appel simulé : un test ne lance jamais une vraie application) ; Échap ferme, l'adresse #f= se partage."""
from urllib.parse import quote

import univers

HTML = "<html><body><p id=p>vu</p><script>document.getElementById('p').textContent='EXECUTE'; fetch('/api/taches')</script></body></html>"


def _preparer(serveur):
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/lisez.md", "---\ntitre: x\n---\n# Bonjour lecteur\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/page.html", HTML)
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/doc.docx", "binaire")


def test_md_rendu_puis_echap(page, serveur):
    _preparer(serveur)
    page.goto(page.url_serveur + "/#f=" + quote("Ressources/lecteur-ui/lisez.md", safe=""))
    page.wait_for_selector("dialog.lecteur[open] h3:has-text('Bonjour lecteur')")
    assert page.locator("dialog.lecteur table").count() == 1
    assert page.locator("dialog.lecteur details.mv-props").count() == 1  # frontmatter replié
    page.click("[data-id=md-source]")
    page.wait_for_selector("dialog.lecteur pre.mv-pre:has-text('# Bonjour lecteur')")
    page.keyboard.press("Escape")
    page.wait_for_selector("dialog.lecteur", state="detached")
    assert not page.erreurs, page.erreurs


def test_html_isole(page, serveur):
    _preparer(serveur)
    page.goto(page.url_serveur + "/#f=" + quote("Ressources/lecteur-ui/page.html", safe=""))
    cadre = page.wait_for_selector("iframe.lec-cadre")
    assert cadre.get_attribute("sandbox") == ""  # ni script, ni origine
    page.frame_locator("iframe.lec-cadre").locator("#p").wait_for()
    assert page.frame_locator("iframe.lec-cadre").locator("#p").inner_text() == "vu"  # le script du fichier ne s'est pas exécuté


def test_docx_ouvert_dans_l_application(page, serveur):
    _preparer(serveur)
    appels = []
    page.route("**/api/lecteur/ouvrir", lambda r: (appels.append(r.request.post_data), r.fulfill(json={"message": "ouvert dans Word"}))[1])
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    page.evaluate("import('/lecteur.js').then((m) => m.ouvrirFichier('Ressources/lecteur-ui/doc.docx'))")
    page.wait_for_selector("text=ouvert dans Word")
    assert len(appels) == 1 and "doc.docx" in appels[0]
    assert page.locator("dialog.lecteur").count() == 0  # pas de volet : l'application s'en charge


def test_liens_cliquables_et_dossier_ouvert_dans_l_explorateur(page, serveur):
    """26/11 : les liens écrits par les agents sous toutes leurs formes sont cliquables ; un chemin de dossier du poste
    ouvre l'explorateur (appel simulé), un chemin hors des dossiers autorisés dit pourquoi il ne s'ouvre pas."""
    _preparer(serveur)
    dossier = str(serveur.vault / "Ressources" / "lecteur-ui")
    texte = ("Voir https://exemple.org/a. Lien <https://exemple.org/b> et «https://exemple.org/c» et **https://exemple.org/d** "
             f"et `https://exemple.org/e` et www.exemple.org ; dossier `{dossier}` ; dehors /tmp/nulle-part-gb.txt")
    appels = []
    page.route("**/api/lecteur/dossier", lambda r: (appels.append(r.request.post_data), r.fulfill(json={"message": "Dossier affiché"}))[1])
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    page.evaluate("""(t) => import('/md.js').then((m) => { const d = document.createElement('div'); d.id = 'essai-liens';
      d.className = 'md'; document.body.prepend(d); m.rendreMd(d, t); })""", texte)
    hrefs = page.eval_on_selector_all("#essai-liens a[target=_blank]", "as => as.map((a) => a.getAttribute('href'))")
    assert hrefs == [f"https://exemple.org/{c}" for c in "abcde"] + ["https://www.exemple.org"], hrefs
    page.click(f"#essai-liens a[data-fichier='{dossier}']")
    page.wait_for_selector("text=Dossier affiché")
    assert appels and dossier in appels[0]
    page.click("#essai-liens a[data-fichier='/tmp/nulle-part-gb.txt']")
    page.wait_for_selector("text=hors des dossiers lisibles")
    assert not [e for e in page.erreurs if "403" not in e], page.erreurs  # le refus attendu se journalise en console


def test_lien_markdown_a_chemin_absolu_ouvre_le_lecteur(page, serveur):
    """Un agent conclut par `[x](/chemin/absolu/x.md)` : le lien ouvre le lecteur interne, pas du texte brut."""
    _preparer(serveur)
    chemin = str(serveur.vault / "Ressources" / "lecteur-ui" / "lisez.md")
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    page.evaluate("""(t) => import('/md.js').then((m) => { const d = document.createElement('div'); d.id = 'essai-abs';
      d.className = 'md'; document.body.prepend(d); m.rendreMd(d, t); })""", f"- [lisez.md]({chemin})")
    page.click(f"#essai-abs a[data-fichier='{chemin}']")
    page.wait_for_selector("dialog.lecteur[open] h3:has-text('Bonjour lecteur')")


def test_texte_sans_extension_du_vault_se_modifie_et_se_suit(page, serveur):
    """INV-NOTE-2, INV-COEDIT-1 : un texte sans extension rangé dans le vault propose « Modifier » et la barre IA, et une
    écriture venue d'ailleurs apparaît sans recharger. Une note .md du vault s'édite dans Notes, un programme nulle part."""
    _preparer(serveur)
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/carnet", "premier jet\n")
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/outil", "#!/bin/sh\necho\n")
    page.goto(page.url_serveur + "/#f=" + quote("Ressources/lecteur-ui/carnet", safe=""))
    page.wait_for_selector("dialog.lecteur[open] [data-id=lecteur-ia-consigne]")
    page.click("[data-id=lecteur-editer]")
    zone = page.locator("[data-id=lecteur-edition]")
    zone.fill("saisi à l'écran\n")
    page.click("[data-id=lecteur-enregistrer]")
    fichier = serveur.vault / "Ressources/lecteur-ui/carnet"
    for _ in range(50):
        if fichier.read_text(encoding="utf-8") == "saisi à l'écran\n":
            break
        page.wait_for_timeout(100)
    assert fichier.read_text(encoding="utf-8") == "saisi à l'écran\n"
    fichier.write_text("saisi à l'écran\najouté par l'assistant\n", encoding="utf-8")
    page.wait_for_function("() => document.querySelector('[data-id=lecteur-edition]').value.includes('assistant')", timeout=15000)
    for nom, attendu in (("lisez.md", "h3:has-text('Bonjour lecteur')"), ("outil", "pre.lec-pre")):
        page.keyboard.press("Escape")
        page.wait_for_selector("dialog.lecteur", state="detached")
        page.evaluate("(c) => import('/lecteur.js').then((m) => m.ouvrirFichier(c))", "Ressources/lecteur-ui/" + nom)
        page.wait_for_selector("dialog.lecteur[open] " + attendu)
        assert page.locator("[data-id=lecteur-editer]").count() == 0, nom
        assert page.locator("[data-id=lecteur-ia-consigne]").count() == 0, nom
    assert not page.erreurs, page.erreurs


def test_ia_en_arriere_plan_fusionne_la_saisie_sans_recharger(page, serveur):
    """INV-LECTEUR-IA-1, INV-COEDIT-1 : la réponse de l'IA arrive pendant qu'on écrit ailleurs dans le même fichier ;
    les deux changements se retrouvent fusionnés dans l'éditeur, sans rechargement ni fenêtre bloquante."""
    _preparer(serveur)
    base = "premier jet\n\nfin\n"
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/carnet-ia", base)
    attente = []
    page.route("**/api/lecteur/ia", lambda r: attente.append(r))  # réponse factice, donnée plus tard
    page.goto(page.url_serveur + "/#f=" + quote("Ressources/lecteur-ui/carnet-ia", safe=""))
    page.wait_for_selector("dialog.lecteur[open] [data-id=lecteur-ia-consigne]")
    page.click("[data-id=lecteur-editer]")
    zone = page.locator("[data-id=lecteur-edition]")
    page.wait_for_function("() => document.querySelector('[data-id=lecteur-edition]')?.value === %r" % base)
    page.evaluate("() => { window.__meme_page = 1; }")
    page.fill("[data-id=lecteur-ia-consigne]", "reformule la première ligne")
    page.click("[data-id=lecteur-ia] button.primaire")
    for _ in range(50):
        if attente:
            break
        page.wait_for_timeout(100)
    assert attente, "la demande IA n'est pas partie"
    # pendant l'attente : saisie en fin de texte, l'éditeur reste modifiable
    zone.click()
    page.keyboard.press("Control+End")
    page.keyboard.type("saisie pendant l'attente\n")
    attente[0].fulfill(json={"contenu": base, "mtime_ns": 0, "original": base, "proposition": "premier jet, reformulé\n\nfin\n",
                             "nouveau": "premier jet, reformulé\n\nfin\n", "action": "libre", "harnais": "factice",
                             "modele": None, "cout": None})
    page.wait_for_function("() => document.querySelector('[data-id=lecteur-edition]')?.value.includes('reformulé')", timeout=15000)
    valeur = zone.input_value()
    assert "saisie pendant l'attente" in valeur and "reformulé" in valeur, valeur
    assert page.evaluate("() => window.__meme_page") == 1  # pas de rechargement
    fichier = serveur.vault / "Ressources/lecteur-ui/carnet-ia"
    for _ in range(50):
        if fichier.read_text(encoding="utf-8").count("reformulé") and "saisie pendant" in fichier.read_text(encoding="utf-8"):
            break
        page.wait_for_timeout(100)
    contenu = fichier.read_text(encoding="utf-8")
    assert "reformulé" in contenu and "saisie pendant l'attente" in contenu, contenu
    assert not page.erreurs, page.erreurs


def test_enregistrement_visible_echec_puis_reessai(page, serveur):
    # INV-NOTE-2 : un refus d'écriture (409) se dit à l'écran avec son motif ; « Réessayer » écrit la saisie une fois le disque libre.
    _preparer(serveur)
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/etat-enr", "avant\n")
    refus = []

    def sur_envoi(r):
        # Le premier PUT est refusé (409), les suivants passent : « Réessayer » écrit alors la saisie.
        if r.request.method == "PUT" and not refus:
            refus.append(1)
            r.fulfill(status=409, content_type="application/json", body='{"detail":"conflit"}')
        else:
            r.continue_()

    page.route("**/api/lecteur/edition", sur_envoi)
    page.goto(page.url_serveur + "/#f=" + quote("Ressources/lecteur-ui/etat-enr", safe=""))
    page.wait_for_selector("dialog.lecteur[open] [data-id=lecteur-editer]")
    page.click("[data-id=lecteur-editer]")
    page.wait_for_function("() => document.querySelector('[data-id=lecteur-edition]')?.value === 'avant\\n'")
    page.click("[data-id=lecteur-edition]")
    page.keyboard.press("Control+End")
    page.keyboard.type("après\n")
    page.wait_for_selector("[data-id=lecteur-etat]:has-text('Non enregistré')", timeout=15000)
    assert page.locator("[data-id=lecteur-reessayer]").is_visible()
    page.unroute("**/api/lecteur/edition")
    page.click("[data-id=lecteur-reessayer]")
    page.wait_for_selector("[data-id=lecteur-etat]:has-text('Enregistré à')", timeout=15000)
    assert page.locator("[data-id=lecteur-reessayer]").is_hidden()
    fichier = serveur.vault / "Ressources/lecteur-ui/etat-enr"
    assert "après" in fichier.read_text(encoding="utf-8")
    # Le 409 du premier envoi est voulu : il se journalise en console.
    assert not [e for e in page.erreurs if "409" not in e], page.erreurs


def test_alerte_avant_fermeture_si_saisie_non_ecrite(page, serveur):
    _preparer(serveur)
    univers.ecrire(serveur.vault, "Ressources/lecteur-ui/alerte-fermeture", "texte\n")
    page.route("**/api/lecteur/edition", lambda r: r.abort() if r.request.method == "PUT" else r.continue_())  # écriture impossible
    dialogues = []

    def decider(d):
        dialogues.append(d.message)
        d.dismiss()  # l'utilisateur refuse de fermer

    page.on("dialog", decider)
    page.goto(page.url_serveur + "/#f=" + quote("Ressources/lecteur-ui/alerte-fermeture", safe=""))
    page.wait_for_selector("dialog.lecteur[open] [data-id=lecteur-editer]")
    page.click("[data-id=lecteur-editer]")
    page.wait_for_function("() => document.querySelector('[data-id=lecteur-edition]')?.value === 'texte\\n'")
    page.click("[data-id=lecteur-edition]")
    page.keyboard.press("Control+End")
    page.keyboard.type("non écrit\n")
    page.wait_for_selector("[data-id=lecteur-etat]:has-text('Non enregistré')", timeout=15000)
    page.click("button.lec-fermer")
    page.wait_for_timeout(300)
    assert dialogues, "aucune alerte avant fermeture"
    assert page.locator("dialog.lecteur[open]").count() == 1  # refus de l'utilisateur : le volet reste ouvert
    page.remove_listener("dialog", decider)
    page.unroute("**/api/lecteur/edition")
    # L'abandon réseau du PUT est voulu ici : il se journalise en console.
    assert not [e for e in page.erreurs if "ERR_FAILED" not in e], page.erreurs
