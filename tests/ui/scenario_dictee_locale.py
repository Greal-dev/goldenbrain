"""Dictée vocale, voie locale (INV-DICTEE-1, 1366×690) : `[dictee] commande` réglée sur un faux programme, faux micro ;
le texte transcrit s'insère au curseur, rien ne part, le brouillon suit ; la voie locale prime sur la reconnaissance du navigateur."""
import json
import shlex
import sys

import pytest
from playwright.sync_api import expect

import univers
from conftest import demarrer
from aides_arbre import charger, ligne

SAISIE = ".composer textarea"
BOUTON = "[data-id='dictee']"
PROGRAMME = "import sys\nassert open(sys.argv[1], 'rb').read(4) == b'RIFF'\nprint('texte du faux whisper', sys.argv[2])\n"
# Faux micro : un flux synthétique, sans périphérique ; faux navigateur à reconnaissance, qui ne doit pas servir.
MICRO = """
navigator.mediaDevices.getUserMedia = async () => new AudioContext().createMediaStreamDestination().stream;
window.SpeechRecognition = window.webkitSpeechRecognition = class { constructor() { window.__reco_navigateur = true; } start() {} stop() {} };
"""


@pytest.fixture(scope="module")
def serveur(tmp_path_factory):
    dossier = tmp_path_factory.mktemp("dictee")
    script = dossier / "faux whisper.py"
    script.write_text(PROGRAMME, encoding="utf-8")
    commande = shlex.join([sys.executable, str(script), "{fichier}", "{langue}"])

    def avant(vault):
        univers.ecrire(vault, "Projets/C1-DicteeL/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: DicteeL\n---\n")
        univers.ecrire(vault, "Projets/C1-DicteeL/taches/dl-a.md", univers.tache("Tâche DL A"))
    for s in demarrer(dossier, f"\n[dictee]\ncommande = {json.dumps(commande)}\n", avant=avant):
        yield s


def test_dictee_locale_insere_le_texte_transcrit_au_curseur_sans_envoyer(page, serveur):
    page.context.add_init_script(MICRO)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    ligne(page, "Tâche DL A").locator(".titre").click(position={"x": 4, "y": 4})
    expect(page.locator(".d-titre")).to_have_text("Tâche DL A")
    page.fill(SAISIE, "début  fin")
    page.eval_on_selector(SAISIE, "e => { e.focus(); e.setSelectionRange(6, 6); }")
    page.click(BOUTON)
    expect(page.locator(BOUTON)).to_have_attribute("aria-pressed", "true")
    with page.expect_response(lambda r: r.request.method == "POST" and "/api/dictee" in r.url):
        page.click(BOUTON)  # reclic : arrêt, envoi de l'audio au programme local
    expect(page.locator(SAISIE)).to_have_value("début texte du faux whisper fr fin")
    assert page.evaluate("window.__reco_navigateur") is None  # la voie locale a primé
    assert page.locator(".conv .msg.user").count() == 0
    page.wait_for_function("async () => (await (await fetch('/api/taches/dl-a/brouillon')).json()).texte.includes('faux whisper')")
    assert not page.erreurs, page.erreurs
