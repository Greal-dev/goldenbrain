"""Écran « Workflow » (INV-WORKFLOW-7) : chaîne A→B (relais) + A→C (contrôle) + prérequis B→D en couches de gauche à droite,
flèches typées, clic sur une boîte, racine par l'adresse, message d'aide quand rien n'est relié, zoom et déplacement,
actualisation en direct, et module jamais chargé au premier affichage.
Serveur dédié (vide de tout lien au départ) : `test_message_d_aide_quand_rien_n_est_relie` passe avant les tests qui posent des liens."""

import pytest
from playwright.sync_api import expect

import univers
from conftest import demarrer

H = {"X-Orchestrateur": "1"}
PROJET = "Projets/C1-Wfv"


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    yield from demarrer(tmp_path_factory.mktemp("ui-wfvue"))


def _tache(srv, ident, titre, extra=""):
    univers.ecrire(srv.vault, f"{PROJET}/taches/{ident}.md", univers.tache(titre, extra=extra))


def _lier(page, srv, de, type_, vers):
    r = page.request.post(f"{srv.url}/api/taches/{de}/liens", headers=H, data={"type": type_, "cible": vers})
    assert r.ok, r.text()


@pytest.fixture
def p(navigateur, srv):
    ctx = navigateur.new_context(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    ctx.add_init_script("try{localStorage.setItem('gb.detail-ouvert','1')}catch(e){}")  # INV-DETAIL-1 : cartes de la fiche dépliées
    ctx.add_init_script("try{localStorage.setItem('gb.disposition','{\"tout\":true}')}catch(e){}")
    page = ctx.new_page()
    page.erreurs = []
    page.on("console", lambda m: page.erreurs.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: page.erreurs.append(str(e)))
    yield page
    ctx.close()


def _chaine(p, srv):
    univers.ecrire(srv.vault, f"{PROJET}/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Wfv\n---\n")
    _tache(srv, "wv-a", "Rédiger la note")
    _tache(srv, "wv-b", "Relire la note")
    _tache(srv, "wv-c", "Contrôler la note")
    _tache(srv, "wv-d", "Publier la note", "prerequis: [wv-b]\nexecutant: humain\n")
    _lier(p, srv, "wv-a", "relais", "wv-b")
    _lier(p, srv, "wv-a", "controle_par", "wv-c")


def _arete(p, de, vers, type_):
    return p.locator(f'[data-id=workflow-arete][data-de={de}][data-vers={vers}][data-type={type_}]')


def test_message_d_aide_quand_rien_n_est_relie(p, srv):
    p.goto(srv.url + "/#workflow")
    expect(p.locator("[data-id=workflow-vide]")).to_contain_text("Passer le relais à…")
    assert not p.locator("[data-id=workflow-noeud]").count()
    assert not p.erreurs, p.erreurs


def test_chaine_relais_controle_et_prerequis_en_couches(p, srv):
    _chaine(p, srv)
    p.goto(srv.url + "/#workflow")
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(4)
    expect(_arete(p, "wv-a", "wv-b", "relais")).to_have_attribute("data-etat", "attente")
    expect(_arete(p, "wv-a", "wv-c", "controle")).to_have_attribute("data-etat", "attente")
    expect(_arete(p, "wv-a", "wv-c", "controle").locator("text")).to_have_text("✓")
    expect(_arete(p, "wv-b", "wv-d", "prerequis")).to_have_count(1)
    assert not _arete(p, "wv-a", "wv-b", "relais").locator("text").count()
    x = {i: p.locator(f"[data-tache={i}]").bounding_box()["x"] for i in ("wv-a", "wv-b", "wv-c", "wv-d")}
    assert x["wv-a"] < x["wv-b"] < x["wv-d"] and x["wv-a"] < x["wv-c"], x
    expect(p.locator("[data-tache=wv-d] .wf-humain")).to_have_count(1)
    expect(p.locator("[data-tache=wv-a] .wf-humain")).to_have_count(0)
    assert p.locator("[data-tache=wv-a]").get_attribute("title") == "Rédiger la note"
    assert not p.erreurs, p.erreurs


def test_clic_sur_une_boite_ouvre_la_tache(p, srv):
    p.goto(srv.url + "/#workflow")
    p.locator("[data-tache=wv-b]").click()
    expect(p.locator(".d-titre")).to_have_text("Relire la note")
    assert p.url.endswith("#t=wv-b"), p.url


def test_racine_dans_l_adresse_restreint_et_bouton_voir_le_workflow(p, srv):
    _tache(srv, "wv-x", "Autre amont")
    _tache(srv, "wv-y", "Autre aval")
    _lier(p, srv, "wv-x", "relais", "wv-y")
    p.goto(srv.url + "/#workflow")
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(6)
    p.goto(srv.url + "/#workflow=wv-a")
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(4)
    expect(p.locator("[data-tache=wv-x]")).to_have_count(0)
    p.locator("[data-id=workflow-tout]").click()
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(6)
    p.goto(srv.url + "/#t=wv-x")
    p.locator("[data-id=workflow-voir]").click()
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(2)
    assert p.url.endswith("#workflow=wv-x"), p.url
    assert not p.erreurs, p.erreurs


def test_zoom_deplacement_et_recentrer(p, srv):
    p.goto(srv.url + "/#workflow=wv-a")
    scene = p.locator(".wf-scene")
    expect(scene).to_be_visible()
    p.wait_for_timeout(500)  # le cadrage suit la mise en page tant que rien n'est déplacé
    avant = scene.get_attribute("style")
    boite = p.locator(".wf-vp").bounding_box()
    cx, cy = boite["x"] + boite["width"] / 2, boite["y"] + 8
    p.mouse.move(cx, cy)
    p.mouse.down()
    p.mouse.move(cx + 80, cy + 30, steps=4)
    p.mouse.up()
    assert scene.get_attribute("style") != avant
    assert p.url.endswith("#workflow=wv-a")  # un glisser n'ouvre aucune tâche
    p.mouse.move(cx, cy)
    p.mouse.wheel(0, -300)
    apres = scene.get_attribute("style")
    assert apres != avant
    p.locator("[data-id=workflow-recentrer]").click()
    assert scene.get_attribute("style") == avant
    # Toute la scène reste dans la zone utile à l'ouverture (1366×768).
    vp, bas = p.locator(".wf-vp").bounding_box(), p.locator("[data-tache=wv-d]").bounding_box()
    assert bas["x"] + bas["width"] <= vp["x"] + vp["width"] + 1, (vp, bas)


def test_actualisation_en_direct_sans_rechargement(p, srv):
    p.goto(srv.url + "/#workflow=wv-a")
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(4)
    p.evaluate("window.__marque = 1")
    _tache(srv, "wv-e", "Archiver la note")
    _lier(p, srv, "wv-d", "relais", "wv-e")
    expect(_arete(p, "wv-d", "wv-e", "relais")).to_have_count(1, timeout=15000)
    expect(p.locator("[data-id=workflow-noeud]")).to_have_count(5)
    assert p.evaluate("window.__marque") == 1  # la page n'a pas été rechargée


def test_entree_du_menu_et_module_absent_du_premier_affichage(p, srv):
    p.goto(srv.url + "/", wait_until="commit")
    p.wait_for_selector("#volet-gauche .ligne", timeout=60000)
    p.wait_for_timeout(1500)
    vus = p.evaluate("performance.getEntriesByType('resource').map((r) => r.name)")
    assert not [u for u in vus if "workflow-vue" in u], "workflow-vue.js chargé avant qu'on ouvre l'écran"
    if not p.locator("#btn-workflow").is_visible():
        p.click("#btn-menu")
    p.click("#btn-workflow")
    p.wait_for_selector(".vue-workflow")
    assert p.url.endswith("#workflow"), p.url
    assert any("workflow-vue.js" in u for u in p.evaluate("performance.getEntriesByType('resource').map((r) => r.name)"))
    assert not p.erreurs, p.erreurs
