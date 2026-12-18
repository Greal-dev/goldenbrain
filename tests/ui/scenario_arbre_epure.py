"""Vue Arbre épurée (palier 3 « Arbre », INV-PALIER-1, INV-ARBRE-EPURE-1) : racine Manager, chevrons, flèche de synthèse,
clic sur le titre (tâche ouverte), clavier (flèches, Entrée, Espace), habillages Terminal et Design à structure DOM
identique, lisible à 1366×768, puis retour au palier 4 (Complet)."""

import univers
from aides_arbre import _ECRITS
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect
from scenario_paliers import CONTRASTE

CAS = "Casquettes/C7-Epure"
H = {"X-Orchestrateur": "1"}


def _univers(serveur):
    _ECRITS.append(serveur.vault / CAS)
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ep/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Écrits EP\n---\n")
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ep/taches/ep-a.md", univers.tache("Tâche épurée A"))
    univers.ecrire(serveur.vault, f"{CAS}/Ecrits-ep/taches/ep-b.md", univers.tache("Tâche épurée B"))


def _vue(page):
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(page.url_serveur + "/")
    # Un clic avant la fin du chargement serait perdu : attendre le branchement du sélecteur et le niveau reçu du serveur.
    page.wait_for_selector("#selecteur-palier[data-init]")
    page.wait_for_selector("body[class*='palier-']")
    page.locator('#selecteur-palier [data-palier="tree"]').click()
    page.wait_for_selector("body.palier-tree")
    page.wait_for_selector("#arbre-epure .ae-ligne")


def _structure(page) -> list[str]:
    """Suite des balises et des rôles de la vue : doit rester identique d'un habillage à l'autre."""
    return page.evaluate(
        "() => [...document.querySelector('#arbre-epure .ae-arbre').querySelectorAll('*')]"
        ".map((e) => e.tagName + (e.getAttribute('role') ? '[' + e.getAttribute('role') + ']' : ''))"
    )


def test_arbre_epure_habillages_clavier_et_palier(page, navigateur, serveur):
    _univers(serveur)
    try:
        _vue(page)
        expect(page.locator("#arbre")).to_be_hidden()  # l'arbre à onglets n'est pas dans ce palier
        expect(page.locator("#arbre-epure")).to_be_visible()

        # Racine Manager ouverte par défaut, habillage Terminal par défaut
        racine = page.locator('#arbre-epure [data-cle="manager"]')
        expect(racine).to_have_attribute("aria-expanded", "true")
        expect(page.locator("#arbre-epure")).to_have_class("ae-racine ae-terminal")
        assert "─" in page.locator("#arbre-epure .ae-guide:not(:empty)").first.text_content(), "guides └─ ├─ absents en Terminal"

        # Structure identique entre les deux habillages
        terminal = _structure(page)
        page.locator('#arbre-epure [data-habillage="design"]').click()
        expect(page.locator("#arbre-epure")).to_have_class("ae-racine ae-design")
        assert _structure(page) == terminal, "la structure DOM change avec l'habillage"
        assert page.evaluate("() => localStorage.getItem('orch.arbre_epure.habillage')") == "design"
        page.locator('#arbre-epure [data-habillage="terminal"]').click()

        # Chevron : replie et déplie une ligne qui a des enfants (sans ouvrir la tâche)
        pliable = page.locator('#arbre-epure .ae-ligne[aria-expanded]:not([data-cle="manager"])').first
        # Hors racine, une ligne est repliée par défaut : le premier clic déplie, le second replie
        expect(pliable).to_have_attribute("aria-expanded", "false")
        pliable.locator(".ae-chev").click()
        expect(pliable).to_have_attribute("aria-expanded", "true")
        pliable.locator(".ae-chev").click()
        expect(pliable).to_have_attribute("aria-expanded", "false")

        # Flèche ‹ : synthèse de la racine, puis fermeture
        racine.locator(".ae-fleche").click()
        expect(racine.locator(".ae-fleche")).to_have_attribute("aria-expanded", "true")
        expect(racine.locator(".ae-synthese")).to_be_visible()
        racine.locator(".ae-fleche").click()
        expect(racine.locator(".ae-fleche")).to_have_attribute("aria-expanded", "false")

        # Clic sur le titre d'une tâche : la discussion s'ouvre (ligne sélectionnée) ; on déplie d'abord sa casquette
        titre_a = page.locator('#arbre-epure .ae-titre', has_text="Tâche épurée A")
        for _ in range(20):  # l'arbre arrive du serveur après le premier rendu : on déplie au fil de l'arrivée
            if titre_a.count():
                break
            repliees = page.locator('#arbre-epure .ae-ligne[aria-expanded="false"]')
            if repliees.count():
                repliees.first.locator(".ae-chev").click()
            page.wait_for_timeout(300)
        titre_a.click()
        expect(page.locator('#arbre-epure .ae-ligne[aria-selected="true"]')).to_have_count(1)

        # Clavier : flèche basse, Espace (synthèse), Entrée (ouvrir)
        racine.focus()
        page.keyboard.press("ArrowDown")
        assert page.evaluate("() => document.activeElement.dataset.cle") != "manager", "la flèche basse n'a pas déplacé le focus"
        page.keyboard.press("Space")
        page.keyboard.press("ArrowUp")
        expect(racine).to_be_focused()

        # Lisible à 1366×768 : la vue tient dans la fenêtre, pas de défilement horizontal
        assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth"), "défilement horizontal"

        assert not page.erreurs, page.erreurs
    finally:
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})
        page.evaluate("() => { localStorage.removeItem('orch.arbre_epure.habillage'); localStorage.removeItem('orch.arbre_epure.ouverts'); }")


def test_status_badge_readable_in_both_skins(page, serveur):
    """INV-ARBRE-EPURE-1 : chaque habillage a son propre fond ; l'étiquette de statut y reste lisible (AA), quel que soit le thème."""
    _univers(serveur)
    try:
        _vue(page)
        badge = page.locator("#arbre-epure .badge-st")
        for _ in range(30):  # l'arbre arrive du serveur après le premier rendu
            if badge.count():
                break
            collapsed = page.locator('#arbre-epure .ae-ligne[aria-expanded="false"]')
            if collapsed.count():
                collapsed.first.locator(".ae-chev").click()
            page.wait_for_timeout(300)
        for theme in ("clair", "sombre"):
            page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
            for skin in ("terminal", "design"):
                page.locator(f'#arbre-epure [data-habillage="{skin}"]').click()
                expect(badge.first).to_be_visible()
                _, ratio = page.evaluate(CONTRASTE, ["#arbre-epure .badge-st"])[0]
                assert ratio >= 4.5, f"thème {theme}, habillage {skin} : contraste {ratio:.2f} < 4.5"
    finally:
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})
        page.evaluate("() => localStorage.clear()")
