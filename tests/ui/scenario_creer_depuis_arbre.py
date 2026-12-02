"""Arbre : « ＋ Nouveau projet » / « ＋ Nouvelle tâche » en pied de liste au survol (INV-ARBRE-3) ;
le dialogue « Nouvelle tâche » tient dans la fenêtre, bouton « Créer » visible."""

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import _ECRITS, charger, deplier_tout, ligne

CAS = "Casquettes/C7-Ajout"


def _univers(serveur):
    _ECRITS.append(serveur.vault / CAS)  # le projet créé y naît aussi : tout part au nettoyage
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-aj/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Écrits AJ\n---\n")
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-aj/taches/aj-mere.md", univers.tache("Mère AJ"))
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-aj/taches/aj-fille.md", univers.tache("Fille AJ", extra="parent: aj-mere\n"))


def _pied(page, rangee):
    """Survole une ligne : le pied de SA liste (et lui seul) se montre."""
    rangee.hover()
    return page.locator("#arbre .pied.vu")


def test_nouveau_projet_sous_une_casquette(page, serveur):
    _univers(serveur)
    charger(page)
    n_lignes = page.locator("#arbre .ligne").count()
    pied = _pied(page, ligne(page, "C7"))
    assert pied.count() == 1 and pied.locator("[data-ajout]").all_inner_texts() == ["＋ Nouveau projet"]
    assert pied.get_attribute("data-pour") == "casquette:casquette:C7"  # le pied de la liste survolée, seul
    assert page.locator("#arbre .ligne").count() == n_lignes  # le pied n'est pas un nœud
    pied.locator("[data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "Roman AJ")
    with page.expect_response(lambda r: r.url.endswith("/api/conteneurs") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 201 and rep.value.json()["id"] == f"{CAS}/Roman-AJ"
    page.wait_for_selector("#arbre .ligne.t-conteneur .titre:text-is('Roman AJ')")
    assert (serveur.vault / CAS / "Roman-AJ/contexte.md").is_file()
    # Projet neuf, vide : relu du serveur, déplié et sélectionné (INV-ARBRE-4).
    assert ligne(page, "Roman AJ").get_attribute("aria-selected") == "true"
    assert not page.erreurs, page.erreurs


def test_nouveau_projet_sous_une_casquette_dont_les_projets_sont_ailleurs(page, serveur):
    # Régression (28/11) : casquette sans projet sous « Casquettes/ » → la création s'arrêtait avant tout envoi,
    # puis le projet naissait dans le dossier propre de la casquette, un niveau trop bas ; il naît désormais
    # au niveau de ses voisins (« Projets/C8-… »).
    seul = "Casquettes/C8-Seul"
    _ECRITS.extend([serveur.vault / seul, serveur.vault / "Projets/C8-Ailleurs", serveur.vault / "Projets/C8-Neuf-C8"])
    univers.ecrire(serveur.vault, f"{seul}/contexte.md", "---\ntype: contexte\ncasquette: C8\nnom: Seul C8\n---\n")
    univers.ecrire(serveur.vault, f"{seul}/taches/c8-t.md", univers.tache("Tâche C8", extra="casquette: C8\n"))
    univers.ecrire(serveur.vault, "Projets/C8-Ailleurs/contexte.md", "---\ntype: contexte\ncasquette: C8\nnom: Ailleurs C8\n---\n")
    charger(page)
    _pied(page, ligne(page, "C8")).locator("[data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "Neuf C8")
    with page.expect_response(lambda r: r.url.endswith("/api/conteneurs") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 201 and rep.value.json()["id"] == "Projets/C8-Neuf-C8", rep.value.text()
    assert "casquette: C8" in (serveur.vault / "Projets/C8-Neuf-C8/contexte.md").read_text(encoding="utf-8")
    page.wait_for_selector("#arbre .ligne.t-conteneur .titre:text-is('Neuf C8')")
    assert not page.erreurs, page.erreurs


def test_nouvelle_tache_sous_un_projet_et_une_tache_groupe(page, serveur):
    _univers(serveur)
    charger(page)
    pied = _pied(page, ligne(page, "Mère AJ"))  # ligne directe du projet : pied du projet
    assert pied.locator("[data-ajout]").all_inner_texts() == ["＋ Nouveau projet", "＋ Nouvelle tâche"]
    pied.locator("[data-ajout=tache]").click()
    assert page.locator("dialog[open] select[name=conteneur]").input_value() == f"{CAS}/Ecrits-aj"
    page.keyboard.press("Escape")
    pied = _pied(page, ligne(page, "Fille AJ"))  # sous-tâche : pied de la tâche-groupe
    assert pied.locator("[data-ajout]").all_inner_texts() == ["＋ Nouvelle tâche"]
    pied.locator("[data-ajout=tache]").click()
    assert page.locator("dialog[open] input[name=sous]").input_value() == "Mère AJ"
    page.fill("dialog[open] input[name=titre]", "Rédiger la préface du recueil")
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 201, rep.value.text()
    assert rep.value.json()["fil"][-1]["id"] == "aj-mere"  # rangée sous la tâche-groupe
    assert not page.erreurs, page.erreurs


def test_dialogue_nouvelle_tache_tient_dans_la_fenetre(page, serveur):
    charger(page, deplier=False)
    for largeur, hauteur in ((1366, 717), (1366, 600), (390, 844)):
        page.set_viewport_size({"width": largeur, "height": hauteur})
        page.click("#btn-nouvelle")
        page.select_option("dialog[open] select[name=conteneur]", label="＋ Nouveau projet…")  # le plus haut
        page.wait_for_selector("[data-id=nouveau-groupe]:not([hidden])")
        dlg = page.locator("dialog[open]").bounding_box()
        btn = page.locator("dialog[open] .dlg-actions .primaire").bounding_box()
        assert dlg["y"] <= 16, (largeur, hauteur, dlg)  # ancré en haut
        assert dlg["y"] + dlg["height"] <= hauteur and btn["y"] + btn["height"] <= hauteur, (largeur, hauteur, btn)
        page.keyboard.press("Escape")
        page.wait_for_selector("dialog[open]", state="detached")
    assert not page.erreurs, page.erreurs


def test_bouton_reduire_d_un_projet_neuf_ouvre_le_dialogue_et_envoie(page, serveur):
    # Régression (28/11) : « Réduire en tâche » sur un projet créé à l'instant (vide, absent de l'arbre du serveur)
    # ne faisait rien : aucune requête, aucun message.
    _univers(serveur)
    charger(page)
    _pied(page, ligne(page, "C7")).locator("[data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "Vide AJ")
    page.click("dialog[open] .primaire")
    page.wait_for_selector("#arbre .ligne.t-conteneur .titre:text-is('Vide AJ')")
    rangee = ligne(page, "Vide AJ")
    rangee.hover()
    rangee.locator("[data-act=reduire]").click()
    dlg = page.locator("dialog[aria-label^='Réduire']")
    dlg.wait_for(timeout=10000)
    dlg.locator("input[name=point_git]").uncheck()
    with page.expect_response(lambda r: r.url.endswith("/api/conteneurs/reduire")) as rep:
        dlg.locator("button[type=submit]").click()
    assert rep.value.request.post_data_json["conteneur"] == f"{CAS}/Vide-AJ"
    page.wait_for_selector("#info-geste:not([hidden]), #banniere:not([hidden])")  # le résultat se dit, réussi ou refusé



def test_sous_projet_vide_visible_en_ouvertes_et_projet_aux_taches_closes_aussi(page, serveur):
    # Incident (02/12) : un sous-projet tout juste créé, vide, disparaissait aussitôt du mode « Ouvertes ».
    _univers(serveur)
    univers.ecrire(serveur.vault, f"{CAS}/Clos-aj/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Clos AJ\n---\n")
    univers.ecrire(serveur.vault, f"{CAS}/Clos-aj/taches/aj-close.md", univers.tache("Close AJ", statut="fait"))
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _pied(page, ligne(page, "Mère AJ")).locator("[data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "Subventions AJ")
    page.click("dialog[open] .primaire")
    nouveau = ligne(page, "Subventions AJ")
    nouveau.wait_for()
    assert nouveau.get_attribute("aria-selected") == "true"
    zone, boite = page.locator("#arbre").bounding_box(), nouveau.bounding_box()
    assert zone["y"] <= boite["y"] and boite["y"] + boite["height"] <= zone["y"] + zone["height"]  # défilé jusqu'à lui
    assert page.locator("#vue-ouvertes").get_attribute("aria-pressed") == "true"
    page.reload()
    page.wait_for_selector("#arbre .ligne")
    deplier_tout(page)
    assert ligne(page, "Subventions AJ").count() == 1  # toujours là en « Ouvertes », vide
    # Un clic, puis Entrée, sur un projet vide ouvre sa vue (jamais le dialogue de création d'une tâche).
    for geste in ("clic", "entree"):
        page.locator("#arbre .ligne .titre", has_text="Mère AJ").click()  # quitte la vue du projet
        rangee = ligne(page, "Subventions AJ")
        if geste == "clic":
            rangee.locator(".titre").click(position={"x": 4, "y": 4})
        else:
            rangee.focus()
            page.keyboard.press("Enter")
        page.wait_for_selector(".casc-outils [data-ajout=tache]")
        assert page.locator(".casc-outils [data-ajout=projet]").is_visible()
        assert page.locator(".casc-outils", has_text="Conversation").count() == 1
        assert page.locator("dialog[open]").count() == 0, geste
        assert ligne(page, "Subventions AJ").get_attribute("aria-selected") == "true"
    assert ligne(page, "Clos AJ").count() == 1 and ligne(page, "Close AJ").count() == 0  # projet clos visible, tâche masquée
    page.click("#vue-toutes")
    page.wait_for_function("document.querySelector('#vue-toutes').getAttribute('aria-pressed') === 'true'")
    ligne(page, "Clos AJ").locator(".chev:not(.vide)").wait_for()  # l'arbre relu porte la tâche close
    deplier_tout(page)
    page.wait_for_selector("#arbre .ligne .titre:text-is('Close AJ')")
    assert not page.erreurs, page.erreurs


def test_doublon_de_casse_propose_d_ouvrir_l_existant_sans_creer_de_dossier(page, serveur):
    _univers(serveur)
    charger(page)
    _pied(page, ligne(page, "Mère AJ")).locator("[data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "Doublon AJ")
    page.click("dialog[open] .primaire")
    ligne(page, "Doublon AJ").wait_for()
    _pied(page, ligne(page, "Mère AJ")).locator("[data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "DOUBLON aj")
    page.click("dialog[open] .primaire")
    page.locator("dialog[open] .primaire", has_text="Ouvrir").click()
    assert ligne(page, "Doublon AJ").get_attribute("aria-selected") == "true"
    assert [d.name for d in (serveur.vault / CAS / "Ecrits-aj").iterdir() if d.is_dir()].count("DOUBLON-aj") == 0
    assert [e for e in page.erreurs if "409" not in e] == []  # le 409 du doublon est le refus attendu
