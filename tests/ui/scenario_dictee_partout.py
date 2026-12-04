"""Micro partout et section « Dictée » des Réglages (INV-DICTEE-1) : le micro flottant se loge DANS toute zone de texte libre
qui a le focus (dialogue, note en édition, Consignes), jamais sur une date ni une liste ; la dictée simulée insère au curseur
avec un événement `input` ; la modale « Nouvelle tâche » tient en 1366×768 ; Réglages : état, enregistrement, essai d'une
commande factice (jamais de vrai whisper)."""

import shlex
import shutil
import sys
import tomllib

import pytest
from playwright.sync_api import expect

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)

MICRO = "[data-id='dictee-champ']"
FAUX = """
window.SpeechRecognition = window.webkitSpeechRecognition = class {
  constructor() { window.__reco = this; }
  start() {}
  stop() { this.onend && this.onend(); }
};
window.__dire = (textes) => window.__reco.onresult({ results: textes.map((x) => [{ transcript: x }]) });
"""
DANS = """([m, c]) => { const a = document.querySelector(m).getBoundingClientRect(), b = document.querySelector(c).getBoundingClientRect();
  return a.left >= b.left && a.right <= b.right && a.top >= b.top && a.bottom <= b.bottom; }"""


def _accueil(page, largeur=1366, hauteur=768):
    page.context.add_init_script(FAUX)
    page.set_viewport_size({"width": largeur, "height": hauteur})
    page.goto(page.url_serveur + "/")
    page.wait_for_selector(".ligne")


def test_dialogue_micro_dans_le_champ_absent_sur_date_et_liste_dictee_au_curseur(page, serveur):
    _accueil(page)
    page.click("#btn-nouvelle")
    desc = 'dialog[open] [name="description"]'
    page.fill(desc, "avant  après")
    page.eval_on_selector(desc, "e => { e.focus(); e.setSelectionRange(6, 6); window.__saisies = 0; e.addEventListener('input', () => window.__saisies++); }")
    expect(page.locator(MICRO)).to_be_visible()
    assert page.evaluate(DANS, [MICRO, desc])  # superposé dans le champ
    h = page.evaluate("() => document.querySelector('dialog[open]').getBoundingClientRect().height")
    interne = page.evaluate("() => { const d = document.querySelector('dialog[open]'); return d.scrollHeight - d.clientHeight }")
    assert h <= 768 * 0.82 and interne <= 1, f"modale haute de {h}px, défilement interne {interne}px"
    page.click(MICRO)
    expect(page.locator(MICRO)).to_have_attribute("aria-pressed", "true")
    page.evaluate("window.__dire(['dicté'])")
    expect(page.locator(desc)).to_have_value("avant dicté après")
    assert page.evaluate("window.__saisies") >= 1  # comme une frappe : suggestions et brouillons suivent
    page.click(MICRO)
    expect(page.locator(MICRO)).to_have_attribute("aria-pressed", "false")
    page.focus('dialog[open] [name="echeance"]')
    expect(page.locator(MICRO)).to_be_hidden()
    page.focus('dialog[open] [name="titre"]')
    expect(page.locator(MICRO)).to_be_visible()
    page.focus('dialog[open] [name="priorite"]')
    expect(page.locator(MICRO)).to_be_hidden()
    assert not page.erreurs, page.erreurs


def test_note_en_edition_porte_le_micro(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C1-DicteeNote/dictee-note.md", "---\ntype: ressource\n---\n\n# Note dictée\n")
    _accueil(page, hauteur=690)
    page.click("#onglet-notes")
    for dossier in ("Projets", "C1-DicteeNote"):
        page.click(f".ligne.t-dossier >> text={dossier}")
    page.click(".ligne.t-note >> text=dictee-note")
    page.click("button:has-text('Modifier')")
    page.focus(".n-editeur")
    expect(page.locator(MICRO)).to_be_visible()
    assert page.evaluate(DANS, [MICRO, ".n-editeur"])


@pytest.fixture
def poste(serveur):
    claude = serveur.home / ".claude"
    (claude / "skills" / "skill-dictee").mkdir(parents=True)
    (claude / "CLAUDE.md").write_text("# Consignes\n", encoding="utf-8")
    (claude / "skills" / "skill-dictee" / "SKILL.md").write_text("---\nname: skill-dictee\ndescription: d\n---\n# Corps\n", encoding="utf-8")
    yield claude
    shutil.rmtree(claude, ignore_errors=True)


def test_consignes_en_source_portent_le_micro(page, serveur, poste):
    _accueil(page, hauteur=690)
    page.goto(page.url_serveur + "/#consignes=skill-dictee%2FSKILL.md")
    page.reload()  # lien profond de l'arbre des skills (INV-CONSIGNES-2)
    page.click('[data-id="sk-contenu"] [data-id="md-source"]')
    page.focus('[data-id="cs-texte"]')
    expect(page.locator(MICRO)).to_be_visible()
    assert page.evaluate(DANS, [MICRO, '[data-id="cs-texte"]'])


def test_reglages_etat_enregistrement_et_essai_d_une_commande_factice(page, serveur, tmp_path):
    script = tmp_path / "faux whisper.py"
    script.write_text("import sys\nassert open(sys.argv[1], 'rb').read(4) == b'RIFF'\nprint('silence', sys.argv[2])\n", encoding="utf-8")
    commande = shlex.join([sys.executable, str(script), "{fichier}", "{langue}"])
    _accueil(page, hauteur=690)
    page.goto(page.url_serveur + "/#reglages/dictee")
    etat = page.locator("[data-id=dictee-etat]")
    expect(etat).to_have_attribute("data-etat", "navigateur")
    page.focus("[data-id=dictee-commande]")
    expect(page.locator(f"{MICRO}:visible")).to_have_count(0)  # réglages exclus : une commande ne se dicte pas
    try:
        page.fill("[data-id=dictee-commande]", commande)
        page.click("[data-id=dictee-tester]")
        expect(page.locator("[data-id=dictee-resultat]")).to_contain_text("silence fr")
        page.click("[data-id=dictee-enregistrer]")
        expect(etat).to_have_attribute("data-etat", "locale")
        assert tomllib.loads(serveur.config.read_text(encoding="utf-8"))["dictee"]["commande"] == commande
        page.fill("[data-id=dictee-commande]", '"C:\\w.exe" {fichier}')
        page.click("[data-id=dictee-enregistrer]")
        expect(page.locator("[data-id=dictee-resultat]")).to_contain_text("guillemet double")
        page.click("[data-id=dictee-guide]")
        expect(page.locator("#guide-dictee-whisper")).to_be_visible()
    finally:  # serveur partagé : la voie du navigateur revient pour les autres scénarios
        page.request.put(page.url_serveur + "/api/dictee/reglage", data={"commande": ""}, headers={"X-Orchestrateur": "1"})
    autres = [e for e in page.erreurs if "status of 400" not in e]  # le refus voulu de la commande à guillemet double
    assert not autres, autres
