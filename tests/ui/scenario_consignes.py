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
    skill = page.locator(f'[data-id="cs-skill"][data-nom="{NOM}"]')
    skill.locator("summary").click()
    expect(skill.locator('[data-rel="scripts/lancer.sh"]')).to_be_visible()
    skill.locator('[data-rel="SKILL.md"] [data-id="cs-ouvrir"]').click()
    zone = page.locator('[data-id="cs-texte"]')
    expect(zone).to_have_value(f"---\nname: {NOM}\ndescription: Skill du scénario\n---\n# Corps\n")
    zone.fill(f"---\nname: {NOM}\ndescription: Skill du scénario\n---\n# Corps retouché\n")
    page.click('[data-id="cs-enregistrer"]')
    expect(page.locator("#banniere")).to_contain_text("Enregistré")
    assert "# Corps retouché" in (poste / "skills" / NOM / "SKILL.md").read_text(encoding="utf-8")
    assert list((serveur.dossier / "etat" / "consignes-sauvegardes").glob(f"*-{NOM}-SKILL.md"))
    skill.locator('summary [data-id="cs-optimiser"]').click()
    expect(page.locator("#banniere")).to_contain_text(f"Tâche lancée : Optimiser le skill « {NOM} »")
    assert list(serveur.vault.rglob(f"*optimiser-le-skill-{NOM}*.md"))
    assert not page.erreurs, page.erreurs
