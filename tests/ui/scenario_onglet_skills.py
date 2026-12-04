"""INV-CONSIGNES-2 : 4ᵉ onglet « Skills » du volet gauche — présent au poste sans déborder (1366×768 et 390×844), rien demandé à
/api/consignes avant son ouverture, familles avec comptes, filtre, clic → SKILL.md mis en forme à droite, dans l'écran Consignes.
Poste factice (`ORCH_ACCUEIL_HOME`) ; le serveur est partagé : le dossier `.claude` est retiré à la fin."""

import shutil

import pytest
from playwright.sync_api import expect

NOM = "skill-scenario-onglet"


@pytest.fixture
def poste(serveur, tmp_path):
    claude = serveur.home / ".claude"
    clone = tmp_path / "clone" / "skills" / "general" / "sk-onglet"
    clone.mkdir(parents=True)
    (clone / "SKILL.md").write_text("---\nname: sk-onglet\ndescription: Role onglet\n---\n# Corps onglet\n", encoding="utf-8")
    (claude / "skills" / NOM).mkdir(parents=True)
    (claude / "skills" / NOM / "SKILL.md").write_text(f"---\nname: {NOM}\ndescription: Skill local\n---\n# Corps local\n", encoding="utf-8")
    (claude / "skills" / "sk-onglet").symlink_to(clone, target_is_directory=True)
    yield claude
    shutil.rmtree(claude, ignore_errors=True)


def test_onglet_skills_arbre_recherche_et_ouverture(page, serveur, poste):
    appels = []
    page.on("request", lambda r: appels.append(r.url) if "/api/consignes" in r.url else None)
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    onglet = page.locator("#onglet-skills")
    expect(onglet).to_be_visible()
    barre = page.locator("#onglets").bounding_box()
    boite = onglet.bounding_box()
    assert boite["x"] + boite["width"] <= barre["x"] + barre["width"] + 1  # la barre ne déborde pas
    assert page.evaluate("() => document.querySelector('#onglets').scrollWidth <= document.querySelector('#onglets').clientWidth + 1")
    assert not appels, appels  # chargement paresseux
    onglet.click()
    expect(onglet).to_have_attribute("aria-selected", "true")
    expect(page.locator("#pan-skills")).to_be_visible()
    expect(page.locator('[data-id="sk-famille"][data-famille="general"] [data-id="sk-famille-nb"]')).to_have_text("(1)")
    expect(page.locator('[data-id="sk-famille"][data-famille=""]')).to_contain_text("Autres (ce poste seulement)")
    page.fill('[data-id="sk-recherche"]', "sk-onglet")
    expect(page.locator('[data-id="sk-famille"][data-famille=""] [data-id="sk-famille-nb"]')).to_have_text("(0/1)")
    expect(page.locator('[data-id="sk-famille"][data-famille="general"]')).to_have_attribute("aria-expanded", "true")  # dépliée d'office
    page.locator('[data-id="sk-skill"][data-nom="sk-onglet"]').click(position={"x": 4, "y": 4})
    expect(page.locator('[data-id="consignes"]')).to_be_visible()
    expect(page.locator('[data-id="sk-contenu"] [data-id="md-rendu"]')).to_contain_text("Corps onglet")  # à droite, mis en forme
    assert page.evaluate("() => decodeURIComponent(location.hash)") == "#consignes=sk-onglet/SKILL.md"
    assert not page.erreurs, page.erreurs


def test_onglet_skills_clavier_memorise_et_etroit(page, serveur, poste):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne", state="attached")
    page.evaluate("() => localStorage.setItem('orch.onglet', 'mails')")
    page.reload()
    page.wait_for_selector(".ligne", state="attached")
    page.locator("#onglet-mails").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#onglet-skills")).to_have_attribute("aria-selected", "true")
    page.reload()
    expect(page.locator("#onglet-skills")).to_have_attribute("aria-selected", "true")  # mémorisé comme les autres
    assert page.evaluate("() => document.querySelector('#onglets').scrollWidth <= document.querySelector('#onglets').clientWidth + 1")
    assert not page.erreurs, page.erreurs
