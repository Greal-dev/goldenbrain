"""Le Manager s'ouvre par un onglet coloré en tête du volet gauche, seule entrée (INV-MANAGER-4)."""

import pytest
import univers
from playwright.sync_api import expect

LUM = """(c) => { const m = c.match(/[\\d.]+/g).map(Number); const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
  return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]); }"""
COULEURS = """() => { const g = (s) => getComputedStyle(document.querySelector(s));
  const o = g('#onglet-manager'), n = g('#onglet-mails');
  return { fond: o.backgroundColor, texte: o.color, fondNotes: n.backgroundColor }; }"""


def _ouvrir(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C1-MgrOnglet/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: MgrOnglet\n---\n")
    univers.ecrire(serveur.vault, "Projets/C1-MgrOnglet/taches/mo-a.md", univers.tache("Tâche MO"))
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")


def test_onglet_manager_au_dessus_de_mails_et_seule_entree(page, serveur):
    _ouvrir(page, serveur)
    manager = page.locator("#onglet-manager").bounding_box()
    notes = page.locator("#onglet-mails").bounding_box()
    assert manager["y"] + manager["height"] <= notes["y"] + 1, (manager, notes)
    expect(page.locator("#btn-manager")).to_have_count(0)
    expect(page.locator("#btn-manager-secours")).to_be_hidden()  # secours : palier Kanban et fiche au téléphone seulement


def test_clic_sur_l_onglet_ouvre_puis_ferme_le_manager(page, serveur):
    _ouvrir(page, serveur)
    onglet, volet = page.locator("#onglet-manager"), page.locator("#volet-manager")
    expect(volet).to_be_hidden()
    onglet.click()
    expect(volet).to_be_visible()
    expect(onglet).to_have_attribute("aria-pressed", "true")
    onglet.click()
    expect(volet).to_be_hidden()
    expect(onglet).to_have_attribute("aria-pressed", "false")


@pytest.mark.parametrize("schema", ["light", "dark"])
def test_onglet_manager_ressort_par_la_couleur_avec_contraste_aa(page, serveur, schema):
    _ouvrir(page, serveur)
    page.emulate_media(color_scheme=schema)
    c = page.evaluate(COULEURS)
    assert c["fond"] != c["fondNotes"], c
    a, b = sorted((page.evaluate(LUM, c["fond"]), page.evaluate(LUM, c["texte"])))
    assert (b + 0.05) / (a + 0.05) >= 4.5, c


def test_manager_accessible_au_telephone_liste_et_fiche(page, serveur):
    _ouvrir(page, serveur)
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    page.wait_for_selector("#arbre .ligne", state="attached")
    expect(page.locator("#onglet-manager")).to_be_visible()
    expect(page.locator("#btn-manager-secours")).to_be_hidden()
    page.goto(page.url_serveur + "/#t=mo-a")
    expect(page.locator("#btn-manager-secours")).to_be_visible()  # le volet gauche est masqué sur la fiche
    page.locator("#btn-manager-secours").click()
    expect(page.locator("#volet-manager")).to_be_visible()
    expect(page.locator("#btn-manager-secours")).to_have_attribute("aria-pressed", "true")
