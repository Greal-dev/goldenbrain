"""Arbre : les chevrons déplient et replient au vrai clic souris (1366×690), une seule bascule par clic,
sans que la ligne bouge sous le curseur (INV-ARBRE-3)."""

import univers
from aides_arbre import _ECRITS, charger, ligne, projet
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

CAS = "Casquettes/C7-Chev"


def _univers(serveur):
    _ECRITS.append(serveur.vault / CAS)
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ch/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Écrits CH\n---\n")
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ch/taches/ch-mere.md", univers.tache("Mère CH", extra="prerequis: [ch-pre]\n"))  # badge « ⏳ 1 » dans la ligne
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ch/taches/ch-pre.md", univers.tache("Préalable CH"))
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ch/taches/ch-fille.md", univers.tache("Fille CH", extra="parent: ch-mere\n"))
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ch/Sous-ch/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Sous CH\n---\n")
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ch/Sous-ch/taches/ch-petite.md", univers.tache("Petite CH"))
    projet(serveur, "C7-Voisin", {"ch-v1": ("Voisine CH", "")}, casquette="C7")


def _chev(page, titre):
    return ligne(page, titre).locator(".chev")


def _centre(page, titre):
    _chev(page, titre).scroll_into_view_if_needed()  # l'arbre du serveur partagé dépasse la fenêtre de 690 px
    b = _chev(page, titre).bounding_box()
    return b["x"] + b["width"] / 2, b["y"] + b["height"] / 2


def _calme(page, lus, ms=500):
    """L'arbre unique relit des dossiers du vault après un dépliage et se redessine à chaque réponse : on tape quand plus rien ne part."""
    n = -1
    while n != len(lus):
        n = len(lus)
        page.wait_for_timeout(ms)


def _haut(page, titre):
    """Position de la ligne dans le contenu de l'arbre : indépendante du défilement que `hover` provoque."""
    return ligne(page, titre).evaluate("(e) => { const c = document.querySelector('#arbre'); return e.getBoundingClientRect().top - c.getBoundingClientRect().top + c.scrollTop; }")


def _etat(page, titre):
    return ligne(page, titre).get_attribute("aria-expanded")


def _clic_souris(page, titre, depuis):
    """Vrai geste : le pointeur part d'une ligne voisine (pied et boutons de ligne affichés), vise le chevron, clique."""
    ligne(page, depuis).hover()
    page.mouse.move(*_centre(page, titre), steps=4)
    x, y = _centre(page, titre)
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.up()
    return y


def test_chevron_zone_de_clic_large_et_jamais_recouverte(page, serveur):
    _univers(serveur)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    for titre in ("C7", "Écrits CH", "Sous CH", "Mère CH"):
        ligne(page, titre).hover()  # boutons de ligne affichés
        b = _chev(page, titre).bounding_box()
        assert b["width"] >= 24 and b["height"] >= 24, (titre, b)
        for dx in (0.1, 0.5, 0.9):  # coins et centre : toujours le chevron, jamais un voisin ni un bouton
            haut = page.evaluate("([x, y]) => document.elementFromPoint(x, y).classList.contains('chev')",
                                 [b["x"] + b["width"] * dx, b["y"] + b["height"] / 2])
            assert haut, (titre, dx)


def test_chevron_une_seule_bascule_par_clic_souris_apres_survol_voisin(page, serveur):
    _univers(serveur)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    for titre, depuis in (("Sous CH", "Voisine CH"), ("Mère CH", "Voisine CH"), ("Écrits CH", "Voisine CH"), ("C7", "Voisine CH")):
        avant = _etat(page, titre)
        _clic_souris(page, titre, depuis)
        assert _etat(page, titre) != avant, f"{titre} : clic sans effet"
        page.wait_for_timeout(300)  # un click tardif ne doit pas rebasculer
        assert _etat(page, titre) != avant, f"{titre} : double bascule"
        assert page.locator("#arbre .ligne.sel").count() <= 1  # la fiche ne s'est pas ouverte à la place
        _clic_souris(page, titre, titre)
        assert _etat(page, titre) == avant, f"{titre} : second clic sans effet"
    assert not page.erreurs, page.erreurs


def test_chevron_la_ligne_ne_saute_pas_quand_le_pointeur_change_de_liste(page, serveur):
    _univers(serveur)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    # Le pied de la liste quittée se retire, celui de la liste atteinte paraît : la ligne atteinte reste où elle était.
    for depuis in ("Petite CH", "Voisine CH", "Fille CH", "Mère CH", "Petite CH"):
        ligne(page, depuis).hover()
        avant = _haut(page, "Voisin")
        ligne(page, "Voisin").hover()
        assert abs(_haut(page, "Voisin") - avant) < 1, f"la ligne a sauté sous le pointeur en venant de {depuis}"


def test_chevron_etat_memorise_apres_rechargement(page, serveur):
    _univers(serveur)
    charger(page)
    _clic_souris(page, "Écrits CH", "Mère CH")
    assert _etat(page, "Écrits CH") == "false"
    page.reload()
    page.wait_for_selector("#arbre .ligne")
    assert _etat(page, "Écrits CH") == "false"


def test_chevron_clic_pas_perdu_si_l_arbre_se_redessine_entre_appui_et_relachement(page, serveur):
    _univers(serveur)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    x, y = _centre(page, "Mère CH")
    page.mouse.move(x, y)
    page.mouse.down()
    page.evaluate("import('./store.js').then((m) => m.emit('arbre'))")  # l'arbre se rafraîchit seul : la ligne est remplacée
    page.wait_for_timeout(100)
    page.mouse.up()
    expect(ligne(page, "Mère CH")).to_have_attribute("aria-expanded", "false")
    page.wait_for_timeout(300)
    assert _etat(page, "Mère CH") == "false"  # une seule bascule


def test_chevron_glisser_depuis_la_zone_du_chevron_ne_bascule_pas(page, serveur):
    _univers(serveur)
    charger(page)
    avant = _etat(page, "Écrits CH")
    x, y = _centre(page, "Écrits CH")
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + 5, y + 3, steps=3)
    page.mouse.move(x + 60, y + 60, steps=10)
    page.mouse.up()
    assert _etat(page, "Écrits CH") == avant


def test_chevron_bascule_malgre_un_tremblement_de_la_souris(page, serveur):
    """Régression : la ligne est déplaçable ; 4 px de tremblement entre appui et relâchement lançaient un glisser qui
    avalait le relâchement, donc la bascule (projets, sous-projets, tâche-groupe portant un badge « ⏳ »)."""
    _univers(serveur)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    expect(ligne(page, "Mère CH").locator(".badge-attend")).to_have_text("⏳ 1")
    for titre in ("Écrits CH", "Mère CH", "Sous CH", "Écrits CH"):
        assert ligne(page, titre).get_attribute("draggable") == "true", titre
        for i in range(2):  # plier puis déplier : la ligne suivante reste visible ; un rafraîchissement de l'arbre entre chacune
            avant = _etat(page, titre)
            if i:  # ligne au bord bas de l'arbre : le glisser y fait défiler la liste sous le pointeur
                ligne(page, titre).evaluate("(e) => e.scrollIntoView({ block: 'end' })")
            x, y = _centre(page, titre)
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 5, y + 2, steps=3)
            page.mouse.up()
            expect(ligne(page, titre)).not_to_have_attribute("aria-expanded", avant)
            page.wait_for_timeout(300)
            assert _etat(page, titre) != avant, f"{titre} : double bascule ({i})"
            page.evaluate("import('./store.js').then((m) => m.emit('arbre'))")
    assert not page.erreurs, page.erreurs


def test_chevron_tap_tactile_bascule_a_chaque_fois(navigateur, serveur):
    _univers(serveur)
    ctx = navigateur.new_context(viewport={"width": 1366, "height": 690}, locale="fr-FR", has_touch=True)
    tab = ctx.new_page()
    erreurs = []
    tab.on("pageerror", lambda e: erreurs.append(str(e)))
    lus = []
    tab.on("request", lambda r: lus.append(r.url) if "/api/vault/dossier" in r.url else None)
    tab.goto(serveur.url + "/")
    tab.wait_for_selector("#arbre .ligne")
    _calme(tab, lus)
    for titre in ("C7", "Écrits CH", "Mère CH", "Sous CH"):
        if _etat(tab, titre) == "false":
            tab.touchscreen.tap(*_centre(tab, titre))
            expect(ligne(tab, titre)).to_have_attribute("aria-expanded", "true")
            _calme(tab, lus)
    for titre in ("Mère CH", "Sous CH", "Écrits CH"):
        for i in range(3):
            avant = _etat(tab, titre)
            tab.touchscreen.tap(*_centre(tab, titre))
            expect(ligne(tab, titre)).not_to_have_attribute("aria-expanded", avant)
            tab.wait_for_timeout(300)
            assert _etat(tab, titre) != avant, f"{titre} : double bascule au tap ({i})"
            _calme(tab, lus)
    assert not erreurs, erreurs
    ctx.close()


def test_chevron_replie_meme_sous_un_filtre_memorise(page, serveur):
    """Incident 30/11 : un filtre mémorisé dans le navigateur dépliait tout d'office et rendait les chevrons inertes."""
    _univers(serveur)
    page.add_init_script("localStorage.setItem('orch.filtres', JSON.stringify({statuts: ['a-faire']}))")
    page.goto(serveur.url + "/")
    page.wait_for_selector("#arbre .ligne")
    for titre in ("Écrits CH", "Mère CH"):
        expect(ligne(page, titre)).to_have_attribute("aria-expanded", "true")
        page.mouse.click(*_centre(page, titre))
        expect(ligne(page, titre)).to_have_attribute("aria-expanded", "false")
        page.mouse.click(*_centre(page, titre))
        expect(ligne(page, titre)).to_have_attribute("aria-expanded", "true")


def test_pied_nouveau_reste_offert_sous_un_filtre_memorise(page, serveur):
    """Incident 30/11 : sous un filtre mémorisé, « ＋ Nouvelle tâche » et « ＋ Nouveau projet » disparaissaient de l'arbre."""
    _univers(serveur)
    page.add_init_script("localStorage.setItem('orch.filtres', JSON.stringify({statuts: ['a-faire']}))")
    page.goto(serveur.url + "/")
    page.wait_for_selector("#arbre .ligne")
    ligne(page, "Écrits CH").hover()
    pied = page.locator("#arbre .pied.vu .btn-pied").first
    expect(pied).to_be_visible()
    pied.click()
    expect(page.locator("dialog[open]").first).to_be_visible()
