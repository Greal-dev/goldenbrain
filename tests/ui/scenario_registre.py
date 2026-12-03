"""Registre d'état (INV-REGISTRE-1) à 1366×690 : visible en tête des Notes, au-dessus des notes datées, repère
d'auteur (l'IA puis vous), édition, version précédente et « Rétablir »."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import projet
from playwright.sync_api import expect

import univers

FICHIER = "Projets/C1-RegistreUI/taches/reg-ui.md"
BLOC = ("\n<!-- orchestrateur:notes -->\n## Notes\n<!-- registre ia 2026-12-01 10:00:00 -->\nÉtat : maquette livrée\n"
        "Prochaine action : relire\n<!-- note 2026-12-01 09:00 -->\nMa note personnelle\n<!-- orchestrateur:notes-fin -->\n")


def test_registre_en_tete_edition_repere_et_retablir(page, serveur):
    projet(serveur, "C1-RegistreUI", {"reg-ui": ("Registre UI", "")})
    chemin = serveur.vault / FICHIER
    univers.ecrire(serveur.vault, FICHIER, chemin.read_text("utf-8") + BLOC)
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#t=reg-ui")
    panneau = page.locator(".volet-t-notes")
    panneau.wait_for()
    if "replie" in (panneau.get_attribute("class") or ""):
        panneau.locator(".p-replier").click()
    reg = panneau.locator(".registre-etat")
    expect(reg).to_contain_text("État : maquette livrée")
    expect(reg).to_be_in_viewport()
    expect(reg.locator(".registre-repere")).to_contain_text("écrit par l’IA · 2026-12-01 10:00:00")
    note = panneau.locator(".note-t").first
    expect(note).to_contain_text("Ma note personnelle")
    assert reg.bounding_box()["y"] < note.bounding_box()["y"]  # en tête, au-dessus des notes datées

    reg.locator(".registre-modifier").click()
    reg.locator(".registre-edition textarea").fill("État : corrigé par moi\nProchaine action : livrer")
    reg.locator(".registre-edition .btn.primaire").click()
    expect(reg.locator(".registre-corps")).to_contain_text("État : corrigé par moi")
    expect(reg.locator(".registre-repere")).to_contain_text("modifié par vous")
    assert "<!-- registre humain " in chemin.read_text("utf-8")
    expect(note).to_contain_text("Ma note personnelle")

    reg.locator(".registre-precedent summary").click()
    expect(reg.locator(".registre-precedent")).to_contain_text("État : maquette livrée")
    reg.locator(".registre-retablir").click()
    expect(reg.locator(".registre-corps")).to_contain_text("État : maquette livrée")
    expect(reg.locator(".registre-precedent")).to_contain_text("État : corrigé par moi")
    assert not page.erreurs, page.erreurs
