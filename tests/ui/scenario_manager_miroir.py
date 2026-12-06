"""Miroir manager ↔ Telegram (INV-MANAGER-2) : un message Telegram simulé (faux bot local, discussion autorisée)
paraît dans le volet avec l'icône de son canal ; ce qui est tapé dans le volet part sur Telegram, préfixé.
Frontières : faux serveur Telegram de `faux_telegram.py`, jamais le vrai bot ; serveur propre au module."""

import os

import pytest
from playwright.sync_api import expect

import faux_telegram
from conftest import demarrer

TELEGRAM = '\nactif = true\ndiscussions = ["777"]\nattente_s = 1\njeton_variable = ""\n'


def _jeton(vault):
    etat = vault.parent / "etat"
    etat.mkdir(exist_ok=True)
    fichier = etat / "telegram.jeton"
    fichier.write_text(faux_telegram.JETON, encoding="utf-8")
    os.chmod(fichier, 0o600)  # INV-TELEGRAM-2 : rangé comme le coffre le range hors Windows


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    init = faux_telegram.FauxTelegram.__init__

    def sans_webhook(self):  # le connecteur lit dès le démarrage : pas d'ancien webhook qui le ferait attendre
        init(self)
        self.webhook = ""

    faux_telegram.FauxTelegram.__init__ = sans_webhook
    try:
        yield from demarrer(tmp_path_factory.mktemp("miroir"), TELEGRAM, avant=_jeton)
    finally:
        faux_telegram.FauxTelegram.__init__ = init


def test_message_telegram_visible_dans_le_volet_avec_son_icone(navigateur, srv):
    ctx = navigateur.new_context(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    ctx.add_init_script("try{localStorage.setItem('orch.manager','1');localStorage.setItem('gb.disposition-vu','1')}catch(e){}")
    page = ctx.new_page()
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))
    try:
        page.goto(srv.url + "/")
        volet = page.locator("#volet-manager")
        expect(volet).to_be_visible(timeout=30000)
        recu = volet.locator(".msg.user", has_text="bonjour")
        expect(recu).to_be_visible(timeout=30000)  # « bonjour » d'Ada, lu par getUpdates sur le faux bot
        icone = recu.locator(".mgr-canal-telegram")
        expect(icone).to_have_attribute("title", "via Telegram")

        saisie = page.locator("#mgr-saisie")
        saisie.fill("Relance les travaux")
        saisie.press("Enter")
        expect(volet.locator(".msg.user", has_text="Relance les travaux").locator(".mgr-canal-volet")).to_be_visible()
        for _ in range(100):
            if any(e["text"] == "(depuis GoldenBrain) Relance les travaux" for e in srv.telegram.envoyes):
                break
            page.wait_for_timeout(100)
        assert any(e["text"] == "(depuis GoldenBrain) Relance les travaux" for e in srv.telegram.envoyes)
        assert not erreurs
    finally:
        ctx.close()


def test_saisie_libre_du_moteur_survit_a_une_relecture_du_fil(navigateur, srv):
    """Régression : une relecture du fil sans changement de moteur (fin de tour suivie de la réponse finale
    inscrite) détachait le sélecteur pendant la saisie du modèle libre, qui revenait masqué."""
    ctx = navigateur.new_context(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    ctx.add_init_script("try{localStorage.setItem('orch.manager','1');localStorage.setItem('gb.disposition-vu','1')}catch(e){}")
    page = ctx.new_page()
    try:
        page.goto(srv.url + "/")
        boite = page.locator("#mgr-moteur")
        modele = boite.get_by_label("Modèle", exact=True)
        expect(modele).to_be_enabled(timeout=30000)
        modele.select_option("__autre")
        libre = boite.get_by_label("Modèle (saisie libre)")
        expect(libre).to_be_visible()
        with page.expect_response(lambda r: r.url.endswith("/api/manager") and r.request.method == "GET"):
            page.evaluate("import('/manager.js').then((m) => m.rechargerManager())")  # ce que fait une fin de tour
        page.wait_for_timeout(200)  # le fil relu est redessiné
        expect(libre).to_be_visible()  # « Autre… » reste ouvert : rien n'a changé côté moteur
        libre.fill("modele-en-cours")
        expect(libre).to_have_value("modele-en-cours")
    finally:
        ctx.close()
