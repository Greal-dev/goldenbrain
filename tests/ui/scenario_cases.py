"""Cases d'une tâche toujours visibles (INV-CASES-1) : décompte et cases en tête du fil sans ouvrir « Détails », liste entière au
clic par-dessus le fil, mention explicite sans case, mise à jour à la fin d'un tour, au bureau comme au téléphone."""
import os

import pytest
from playwright.sync_api import expect

import univers
from aides_arbre import charger, ligne, nettoyer_vault  # noqa: F401  (fixture autouse)

BLOCK = "\n<!-- orchestrateur:debut -->\n## Fiche\n- **Fait** : lu\n{boxes}\n<!-- orchestrateur:fin -->\n"
BOXES = "\n### Sous-tâches\n- [x] Lire le dossier\n- [ ] Écrire la synthèse\n- [x] Relire\n- [ ] Livrer au client"


def put(serveur, ident, title, boxes):
    univers.ecrire(serveur.vault, f"Projets/C1-Cases/taches/{ident}.md",
                   univers.tache(title, "en-cours") + (BLOCK.format(boxes=boxes) if boxes is not None else ""))


def opened(page, ident):
    page.goto(page.url_serveur + f"/#t={ident}")
    expect(page.locator("[data-id=boxes]")).to_be_visible(timeout=30000)
    return page.locator("[data-id=boxes]")


@pytest.mark.parametrize("size", [(1366, 768), (390, 844)])
def test_cases_et_decompte_visibles_sans_ouvrir_les_details(page, serveur, size):
    put(serveur, "ca-a", "Avec cases", BOXES)
    charger(page)
    page.set_viewport_size({"width": size[0], "height": size[1]})  # après `charger`, qui impose sa fenêtre haute
    strip = opened(page, "ca-a")
    if page.locator("[data-id=details]").is_visible():  # épinglés par le réglage du serveur partagé
        page.click("[data-id=details-bascule]")
    expect(page.locator("[data-id=details]")).to_be_hidden()
    expect(strip.locator(".box-count")).to_contain_text("2/4")
    expect(strip.locator(".box-item").first).to_contain_text("Écrire la synthèse")  # les vides d'abord
    assert strip.bounding_box()["height"] <= 28, "la barre tient sur une ligne"
    thread = page.locator(".d-defile").bounding_box()
    strip.click()
    panel = page.locator("[data-id=boxes-panel]")
    expect(panel).to_be_visible()
    expect(panel.locator("li")).to_have_count(4)
    expect(panel.locator("li").first).to_contain_text("Lire le dossier")  # ordre de la fiche
    expect(panel.locator("input:checked")).to_have_count(2)
    expect(panel.locator("input:not([disabled])")).to_have_count(0)  # l'agent les coche, pas l'écran
    assert page.locator(".d-defile").bounding_box() == thread, "la liste s'ouvre par-dessus le fil, sans le pousser"
    if shots := os.environ.get("CASES_CAPTURES"):
        page.screenshot(path=f"{shots}/cases-{size[0]}.png")
    box = panel.bounding_box()
    assert box["x"] >= 0 and box["x"] + box["width"] <= size[0] + 1
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    strip.click()
    expect(panel).to_be_visible()
    page.locator(".conv-titre, .d-titre, h2").locator("visible=true").first.click()  # un clic ailleurs la referme aussi
    expect(panel).to_be_hidden()
    assert not page.erreurs, page.erreurs


def test_conversation_repliee_les_cases_restent(page, serveur):
    put(serveur, "ca-d", "Repliée", BOXES)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 768})
    strip = opened(page, "ca-d")
    page.click(".volet-t-conv .p-replier")
    expect(page.locator(".volet-t-conv .composer")).to_be_hidden()
    expect(page.locator(".volet-t-conv .conv")).to_be_hidden()
    expect(strip.locator(".box-count")).to_contain_text("2/4")
    for item in strip.locator(".box-item").all():
        expect(item).to_be_in_viewport(ratio=1)  # en colonne : les quatre cases se lisent en entier
    expect(strip.locator(".box-item")).to_have_count(4)
    if shots := os.environ.get("CASES_CAPTURES"):
        page.screenshot(path=f"{shots}/cases-replie.png")
    page.click(".volet-t-conv .p-replier")
    expect(page.locator(".volet-t-conv .composer")).to_be_visible()
    assert not page.erreurs, page.erreurs


@pytest.mark.parametrize("boxes", [None, ""])
def test_sans_case_la_barre_le_dit(page, serveur, boxes):
    put(serveur, "ca-b", "Sans case", boxes)
    charger(page)
    strip = opened(page, "ca-b")
    expect(strip).to_contain_text("0/0")
    expect(strip).to_contain_text("Aucune case")
    strip.click()
    expect(page.locator("[data-id=boxes-panel]")).to_contain_text("une case par étape")
    assert not page.erreurs, page.erreurs


def test_la_barre_suit_la_fiche_rendue_en_fin_de_tour(page, serveur):
    put(serveur, "ca-c", "Suivie", BOXES)
    charger(page)
    strip = opened(page, "ca-c")
    expect(strip.locator(".box-count")).to_contain_text("2/4")
    page.fill(".composer textarea", "Bonjour")
    page.press(".composer textarea", "Control+Enter")
    expect(strip.locator(".box-count")).to_contain_text("1/1", timeout=20000)  # fiche du harnais factice
    assert not page.erreurs, page.erreurs


def test_l_arbre_montre_le_decompte_des_taches_qui_ont_des_cases(page, serveur):
    put(serveur, "ca-e", "Décomptée", BOXES)
    put(serveur, "ca-f", "Toutes cochées", BOXES.replace("[ ]", "[x]"))
    put(serveur, "ca-g", "Nue", None)
    charger(page)
    expect(ligne(page, "Décomptée").locator(".box-tally")).to_have_text("2/4")
    expect(ligne(page, "Décomptée").locator(".box-tally")).to_have_attribute("title", "2 case(s) cochée(s) sur 4")
    expect(ligne(page, "Toutes cochées").locator(".box-tally")).to_have_text("4/4")
    expect(ligne(page, "Nue").locator(".box-tally")).to_have_count(0)  # rien à dire, rien d'affiché
    if shots := os.environ.get("CASES_CAPTURES"):
        page.screenshot(path=f"{shots}/cases-arbre.png")
    assert not page.erreurs, page.erreurs
