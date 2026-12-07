"""Remonter au parent depuis l'en-tête d'une tâche : le parent s'ouvre et se montre dans l'arbre (INV-REMONTER-1)."""

from aides_arbre import charger, ligne, projet
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

BTN = '.d-une [data-id="remonter"]'
MERE = "Mère RM <b>x</b>"  # le balisage du titre reste du texte, dans l'infobulle comme ailleurs


def _univers(serveur):
    projet(serveur, "C1-Remonte", {
        "rm-mere": (MERE, ""),
        "rm-fille": ("Fille RM", "parent: rm-mere\n"),
        "rm-seule": ("Seule RM", ""),
    })


def test_remonter_tache_fille_ouvre_la_mere_selectionnee_et_visible(page, serveur):
    _univers(serveur)
    charger(page)
    ligne(page, "Fille RM").click()
    bouton = page.locator(BTN)
    expect(bouton).to_have_attribute("aria-label", f"Remonter à : {MERE}")
    expect(bouton).to_have_attribute("title", f"Remonter à : {MERE}")
    bouton.click()
    expect(ligne(page, MERE)).to_have_attribute("aria-selected", "true")
    expect(ligne(page, MERE)).to_be_in_viewport()
    assert page.locator(".d-une b, #arbre b").count() == 0


def test_remonter_efface_la_recherche_qui_masque_le_parent(page, serveur):
    _univers(serveur)
    charger(page)
    ligne(page, "Fille RM").click()
    page.fill("#recherche", "Seule RM")  # masque la fille et sa mère ; la fiche ouverte reste
    expect(ligne(page, MERE)).to_have_count(0)
    page.locator(BTN).click()
    expect(page.locator("#recherche")).to_have_value("")
    expect(ligne(page, MERE)).to_have_attribute("aria-selected", "true")


def test_remonter_tache_sans_parent_va_au_projet(page, serveur):
    _univers(serveur)
    charger(page)
    ligne(page, "Seule RM").click()
    page.locator(BTN).click()
    expect(ligne(page, "Remonte")).to_have_attribute("aria-selected", "true")


def test_remonter_absent_pour_une_tache_sans_rien_au_dessus(page, serveur):
    _univers(serveur)
    charger(page)
    # Le serveur donne toujours un conteneur ou une casquette à une tâche rangée : la racine s'éprouve sur une fiche sans fil.
    page.route("**/api/taches/rm-seule", lambda r: r.fulfill(
        json={**r.fetch().json(), "fil": [], "fil_ariane": []}))
    ligne(page, "Seule RM").click()
    expect(page.locator(".d-une .d-titre")).to_be_visible()
    expect(page.locator(BTN)).to_have_count(0)
