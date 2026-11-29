"""Messagerie sur un appareil appairé (INV-MAIL-7) : tablette (1280×800 paysage, 800×1280 portrait) et téléphone (390×844) lisent
la boîte, ouvrent un mail, le masquent (puis annulent) sans bandeau « réservé à l'ordinateur principal » ; les gestes se
touchent au doigt (≥ 40 px) ; les réglages de la messagerie restent refusés (403) ; la pastille « Récent » reste atteignable
(dans « Menu » si la barre est repliée). Serveur dédié (écoute distante 127.0.0.2), faux serveurs IMAP/SMTP, vault temporaire."""

import json
import re
import urllib.request

import pytest
from playwright.sync_api import expect

from conftest import demarrer
from faux_mail import ADRESSE, MDP, FauxMail, message

DISTANT = "127.0.0.2"  # boucle locale distincte : joue l'adresse Tailscale du poste
ECRANS = [(1280, 800), (800, 1280), (390, 844)]


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    faux = FauxMail()
    faux.ajouter("INBOX", message("Rendez-vous chantier", texte="Mardi 9 h."))
    faux.ajouter("INBOX", message("Facture électricité", texte="Montant 120 EUR.", jours=1))
    dossier = tmp_path_factory.mktemp("mail-appareil")
    (dossier / "etat").mkdir()
    (dossier / "etat" / "messagerie.mdp").write_text(MDP, encoding="utf-8")
    reglage = (f'\n[messagerie]\nadresse = "{ADRESSE}"\nimap = "{faux.imap}"\nsmtp = "{faux.smtp}"\ntls = false\ndelai_s = 10\n'
               f'\n[executeurs]\necoute = "{DISTANT}"\n\n[distant]\nappareils = true\n')
    try:
        for s in demarrer(dossier, reglage):
            s.faux = faux
            yield s
    finally:
        faux.arreter()


def _lien(srv) -> str:
    q = urllib.request.Request(f"{srv.url}/api/appareils/appairage", data=json.dumps({"nom": "tablette d'essai"}).encode(),
                               headers={"X-Orchestrateur": "1", "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(q, timeout=10) as r:
        return json.load(r)["lien"]


@pytest.mark.parametrize("largeur,hauteur", ECRANS)
def test_mail_sur_appareil_appaire(navigateur, srv, largeur, hauteur):
    base = f"http://{DISTANT}:{srv.port}"
    ctx = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, is_mobile=True, has_touch=True, locale="fr-FR")
    erreurs = []
    try:
        page = ctx.new_page()
        page.on("pageerror", lambda e: erreurs.append(str(e)))
        page.goto(_lien(srv))
        page.wait_for_url(base + "/")
        assert page.request.get(base + "/api/mail/reglages").status == 403  # les réglages restent au poste
        assert page.request.post(base + "/api/mail/tester", headers={"X-Orchestrateur": "1"}).status == 403

        if largeur > 480:  # la pastille « Récent » : sur la barre, sinon dans « Menu » (au téléphone, la barre basse prend le relais)
            page.wait_for_selector("#arbre .ligne")
            if not page.locator("#btn-recent").is_visible():
                page.click("#btn-menu")
            expect(page.locator("#btn-recent")).to_be_visible()

        page.evaluate("location.hash = '#mail'")
        lignes = page.locator('[data-id="mail-ligne"]')
        expect(lignes).to_have_count(2)
        expect(page.locator("body")).not_to_contain_text("réservé à l'ordinateur principal")
        expect(page.locator("body")).not_to_contain_text("réservé à l’ordinateur principal")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        for b in page.locator(".mail-actions .btn:visible").all():
            assert b.bounding_box()["height"] >= 40
        lignes.first.click()
        expect(page.locator('[data-id="mail-objet"]')).to_have_text("Facture électricité")
        for ident in ("mail-repondre", "mail-archiver", "mail-creer-tache", "mail-rattacher"):
            b = page.locator(f'[data-id="{ident}"]')
            b.scroll_into_view_if_needed()
            assert b.bounding_box()["height"] >= 40, ident

        avant = len(srv.faux.boites["INBOX"])
        page.locator('[data-id="mail-archiver"]').click()
        expect(lignes).to_have_count(1)
        assert len(srv.faux.boites["INBOX"]) == avant - 1  # masqué (archivé), jamais supprimé
        page.click('[data-id="banniere-action"]')
        expect(lignes).to_have_count(2)
        assert not erreurs, erreurs
    finally:
        ctx.close()
