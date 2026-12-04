"""INV-CONSIGNES-1 : écran « Consignes et skills » à 1366×690 — l'ouvrir par Menu, déplier un skill, éditer et enregistrer
un fichier (copie de secours), « Optimiser » le skill → tâche créée dans le vault. Poste factice (`ORCH_ACCUEIL_HOME`)."""

import shutil

import pytest
from playwright.sync_api import expect

NOM = "skill-scenario-consignes"


@pytest.fixture
def poste(serveur):
    """Le serveur est partagé : le dossier `.claude` du poste factice est retiré à la fin (premiers pas le recrée)."""
    claude = serveur.home / ".claude"
    (claude / "skills" / NOM / "scripts").mkdir(parents=True)
    (claude / "CLAUDE.md").write_text("# Consignes globales\n", encoding="utf-8")
    (claude / "skills" / NOM / "SKILL.md").write_text(
        f"---\nname: {NOM}\ndescription: Skill du scénario\n---\n# Corps\n", encoding="utf-8")
    (claude / "skills" / NOM / "scripts" / "lancer.sh").write_text("echo ok\n", encoding="utf-8")
    yield claude
    shutil.rmtree(claude, ignore_errors=True)


def test_ouvrir_deplier_editer_optimiser(page, serveur, poste):
    page.set_viewport_size({"width": 1366, "height": 690})
    page.on("dialog", lambda d: d.accept())
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")
    if page.locator("#btn-menu").is_visible():  # barre repliée : l'entrée vit dans « Menu »
        page.click("#btn-menu")
    page.click("#btn-consignes")
    expect(page.locator('[data-id="consignes"]')).to_be_visible()
    expect(page.locator('[data-id="cs-assistant-claude"]')).to_contain_text("CLAUDE.md")
    page.locator('[data-id="cs-famille"][data-famille=""] > .sk-rang').click()  # INV-CONSIGNES-2 : skill local seul → « Autres »
    skill = page.locator(f'[data-id="cs-skill"][data-nom="{NOM}"]')
    skill.locator("> .sk-rang").click()
    skill.locator('[data-noeud$="/scripts"] > .sk-rang').click()
    expect(skill.locator('[data-rel="scripts/lancer.sh"]')).to_be_visible()
    contenu = page.locator('[data-id="sk-contenu"]')
    expect(contenu.locator('[data-id="md-rendu"]')).to_contain_text('Corps')  # INV-MDVUE-1 : lu mis en forme d'abord
    page.click('[data-id="sk-contenu"] [data-id="md-source"]')  # puis « Source » pour modifier
    zone = page.locator('[data-id="cs-texte"]')
    expect(zone).to_have_value(f"---\nname: {NOM}\ndescription: Skill du scénario\n---\n# Corps\n")
    zone.fill(f"---\nname: {NOM}\ndescription: Skill du scénario\n---\n# Corps retouché\n")
    page.click('[data-id="cs-enregistrer"]')
    expect(page.locator("#banniere")).to_contain_text("Enregistré")
    assert "# Corps retouché" in (poste / "skills" / NOM / "SKILL.md").read_text(encoding="utf-8")
    assert list((serveur.dossier / "etat" / "consignes-sauvegardes").glob(f"*-{NOM}-SKILL.md"))
    contenu.locator('[data-id="cs-optimiser"]').click()
    expect(page.locator("#banniere")).to_contain_text(f"Tâche lancée : Optimiser le skill « {NOM} »")
    assert list(serveur.vault.rglob(f"*optimiser-le-skill-{NOM}*.md"))
    assert not page.erreurs, page.erreurs


def test_skills_par_famille_et_recherche(page, serveur, poste, tmp_path):
    """INV-CONSIGNES-2 : sections repliables par famille (découvertes), skill local en « Autres » signalé, recherche instantanée."""
    clone = tmp_path / "clone" / "skills"
    for fam, nom in [("general", "sk-alpha"), ("nouvelle", "sk-beta")]:
        (clone / fam / nom).mkdir(parents=True)
        (clone / fam / nom / "SKILL.md").write_text(f"---\nname: {nom}\ndescription: Role {nom}\n---\n", encoding="utf-8")
        (poste / "skills" / nom).symlink_to(clone / fam / nom, target_is_directory=True)
    (clone / "CATALOGUE.md").write_text("| Skill | Rôle | Déclencheur | Origine | Dossier |\n|---|---|---|---|---|\n"
                                        "| `sk-alpha` | Rôle catalogue | sur demande alpha | debian | general |\n", encoding="utf-8")
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#consignes")
    expect(page.locator('[data-id="cs-famille"][data-famille="general"] [data-id="cs-famille-nb"]')).to_have_text("(1)")
    expect(page.locator('[data-id="cs-famille"][data-famille="nouvelle"]')).to_be_visible()
    autres = page.locator('[data-id="cs-famille"][data-famille=""]')
    expect(autres).to_contain_text("Autres (ce poste seulement)")
    expect(autres.locator('[data-id="cs-non-synchro"]')).to_be_hidden()
    autres.locator("> .sk-rang").click()
    expect(autres.locator('[data-id="cs-non-synchro"]')).to_be_visible()
    page.fill('[data-id="cs-recherche"]', "alpha")
    expect(page.locator('[data-id="cs-famille"][data-famille="nouvelle"]')).to_be_hidden()
    alpha = page.locator('[data-id="cs-skill"][data-nom="sk-alpha"]')
    expect(alpha.locator(".sk-role")).to_have_text("Rôle catalogue")
    page.fill('[data-id="cs-recherche"]', "sur demande alpha")  # le déclencheur du catalogue se filtre aussi
    expect(alpha).to_be_visible()
    page.fill('[data-id="cs-recherche"]', "")
    expect(page.locator('[data-id="cs-famille"][data-famille="nouvelle"]')).to_be_visible()
    assert not page.erreurs, page.erreurs
