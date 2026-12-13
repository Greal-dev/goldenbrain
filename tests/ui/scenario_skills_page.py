"""INV-CONSIGNES-2 : page Skills plein écran (#skills) à 1366×768 — ouverte par « Ouvrir en grand » de l'onglet Skills, arborescence
dépliée jusqu'au fichier, lecture à droite, modification puis enregistrement (copie de secours). Poste factice (`ORCH_ACCUEIL_HOME`) ;
le serveur est partagé : le dossier `.claude` est retiré à la fin."""

import shutil

import pytest
from playwright.sync_api import expect

NOM = "sk-page-scenario"
RANG = "> .sk-rang"


@pytest.fixture
def poste(serveur, tmp_path):
    claude = serveur.home / ".claude"
    clone = tmp_path / "clone" / "skills" / "general" / NOM
    (clone / "references").mkdir(parents=True)
    (clone / "SKILL.md").write_text(f"---\nname: {NOM}\ndescription: Skill de la page\n---\n# Titre de la page\n", encoding="utf-8")
    (clone / "references" / "detail.md").write_text("# Detail de la page\n" + "\nUne ligne.\n" * 80, encoding="utf-8")
    (claude / "skills").mkdir(parents=True, exist_ok=True)
    (claude / "skills" / NOM).symlink_to(clone, target_is_directory=True)
    yield clone
    shutil.rmtree(claude, ignore_errors=True)


def test_page_plein_ecran_cascade_lecture_et_modification(page, serveur, poste):
    page.set_viewport_size({"width": 1366, "height": 768})
    page.on("dialog", lambda d: d.accept())
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    page.locator("#onglet-skills").click()  # l'onglet Skills du volet gauche, puis « Ouvrir en grand »
    page.locator('[data-id="sk-ouvrir-grand"]').click()
    expect(page.locator('[data-id="skills-page"]')).to_be_visible()
    assert page.evaluate("() => location.hash") == "#skills"
    page.locator('[data-id="cs-famille"][data-famille="general"] ' + RANG).click()
    skill = page.locator(f'[data-id="cs-skill"][data-nom="{NOM}"]')
    skill.locator(RANG).click()  # skill déplié : SKILL.md en tête, sous-dossier references/ replié
    expect(skill.locator('[data-rel="SKILL.md"]')).to_be_visible()
    skill.locator('[data-noeud$="/references"] > .sk-rang').click()  # sous-dossier : ses fichiers
    skill.locator('[data-rel="references/detail.md"]').click()
    contenu = page.locator('[data-id="sk-contenu"]')
    expect(contenu.locator('[data-id="md-rendu"]')).to_contain_text("Detail de la page")  # lisible à droite
    for height in (0, 60):  # sans bandeau, puis avec : le fichier long défile chez lui, l'écran ne défile pas
        page.evaluate("(n) => { const d = document.createElement('div'); d.style.height = n + 'px'; document.querySelector('#bandeaux').append(d); }", height)
        for block in (".skills-page .sk-arbre-bloc", ".skills-page .sk-contenu"):
            bottom = page.evaluate("(s) => document.querySelector(s).getBoundingClientRect().bottom", block)
            assert bottom <= 768, (height, block, bottom)
        assert page.evaluate("() => { const e = document.querySelector('.skills-page .sk-contenu'); return e.scrollHeight > e.clientHeight; }")
        assert page.evaluate("() => { const e = document.querySelector('#volet-droit'); return e.scrollHeight <= e.clientHeight; }")
    contenu.locator('[data-id="md-source"]').click()
    zone = page.locator('[data-id="cs-texte"]')
    zone.fill("# Detail modifié\n")
    contenu.locator('[data-id="cs-enregistrer"]').click()
    expect(page.locator("#banniere")).to_contain_text("Enregistré")
    assert (poste / "references" / "detail.md").read_text(encoding="utf-8") == "# Detail modifié\n"
    assert not page.erreurs, page.erreurs


@pytest.mark.parametrize("address, frame", [("#skills", "skills-page"), ("#consignes", "consignes")])
def test_failure_names_its_cause_and_retry_loads(page, serveur, poste, address, frame):
    """Une panne du serveur n'est pas un refus à distance : la cause est dite, « Réessayer » recharge."""
    page.route("**/api/consignes", lambda route: route.fulfill(status=500, json={"detail": "panne simulée"}))
    page.goto(page.url_serveur + "/" + address)
    screen = page.locator(f'[data-id="{frame}"]')
    expect(screen).to_contain_text("panne simulée")
    expect(screen).not_to_contain_text("Visible seulement")
    page.unroute("**/api/consignes")
    screen.locator('[data-id="sk-reessayer"]').click()
    expect(screen.locator('[data-id="cs-famille"][data-famille="general"]')).to_be_visible()


def test_remote_refusal_keeps_its_own_message(page, serveur, poste):
    page.route("**/api/consignes", lambda route: route.fulfill(status=403, json={"detail": "refus"}))
    page.goto(page.url_serveur + "/#skills")
    expect(page.locator('[data-id="skills-page"]')).to_contain_text("Visible seulement")
    expect(page.locator('[data-id="skills-page"] [data-id="sk-reessayer"]')).to_have_count(0)
