"""Dictée vocale du composeur (INV-DICTEE-1, 1366×690) : faux SpeechRecognition injecté ; le texte s'insère au curseur,
rien ne part, le brouillon suit ; sans l'API, pas de bouton ; une erreur de micro est dite sans rien perdre."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

SAISIE = ".composer textarea"
BOUTON = "[data-id='dictee']"
FAUX = """
window.SpeechRecognition = window.webkitSpeechRecognition = class {
  constructor() { window.__reco = this; }
  start() { this.demarre = true; }
  stop() { this.demarre = false; this.onend && this.onend(); }
};
window.__dire = (textes) => window.__reco.onresult({ results: textes.map((x) => [{ transcript: x }]) });
"""


def _ouvrir(page, titre):
    ligne(page, titre).click()
    expect(page.locator(".d-titre")).to_have_text(titre)


def test_dictee_insere_au_curseur_sans_envoyer_et_met_le_brouillon_a_jour(page, serveur):
    page.context.add_init_script(FAUX)
    projet(serveur, "C1-Dictee", {"di-a": ("Tâche DI A", "")})
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _ouvrir(page, "Tâche DI A")
    page.fill(SAISIE, "début  fin")
    page.eval_on_selector(SAISIE, "e => { e.focus(); e.setSelectionRange(6, 6); }")  # entre les deux espaces
    expect(page.locator(BOUTON)).to_have_attribute("aria-label", "Dicter le message (micro)")
    page.click(BOUTON)
    expect(page.locator(BOUTON)).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("window.__reco.lang") == "fr-FR" and page.evaluate("window.__reco.continuous")
    page.evaluate("window.__dire(['bonjour'])")  # aperçu provisoire
    expect(page.locator(SAISIE)).to_have_value("début bonjour fin")
    with page.expect_response(lambda r: r.request.method == "PUT" and r.url.endswith("/brouillon")):
        page.evaluate("window.__dire(['bonjour', 'le monde'])")  # le final remplace le provisoire
    expect(page.locator(SAISIE)).to_have_value("début bonjour le monde fin")
    page.click(BOUTON)  # reclic : arrêt
    expect(page.locator(BOUTON)).to_have_attribute("aria-pressed", "false")
    assert page.locator(".conv .msg.user").count() == 0  # jamais d'envoi automatique
    texte = page.evaluate("async () => (await (await fetch('/api/taches/di-a/brouillon')).json()).texte")
    assert texte == "début bonjour le monde fin"
    assert not page.erreurs, page.erreurs


def test_dictee_refus_du_micro_dit_l_erreur_et_garde_le_texte(page, serveur):
    page.context.add_init_script(FAUX)
    projet(serveur, "C1-DicteeRefus", {"dr-a": ("Tâche DR A", "")})
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    _ouvrir(page, "Tâche DR A")
    page.fill(SAISIE, "avant")
    page.click(BOUTON)
    expect(page.locator(BOUTON)).to_have_attribute('aria-pressed', 'true')
    page.evaluate("window.__dire(['acquis'])")
    page.evaluate("window.__reco.onerror({ error: 'not-allowed' })")
    expect(page.get_by_text("l'accès au micro est refusé")).to_be_visible()
    expect(page.locator(SAISIE)).to_have_value("avant acquis")


def test_sans_api_de_reconnaissance_le_bouton_n_apparait_pas(page, serveur):
    page.context.add_init_script("delete window.SpeechRecognition; delete window.webkitSpeechRecognition; Object.defineProperty(navigator, 'mediaDevices', { value: undefined });")
    projet(serveur, "C1-DicteeAbsent", {"da-a": ("Tâche DA A", "")})
    charger(page)
    _ouvrir(page, "Tâche DA A")
    expect(page.locator(SAISIE)).to_be_visible()
    expect(page.locator(BOUTON)).to_have_count(0)
