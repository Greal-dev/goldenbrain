"""Scénario de la boîte de décision (INV-ATTENDU-1) : fixée sous le fil, au-dessus de la saisie, à 1366×768 ;
un message postérieur s'affiche au-dessus d'elle, atténué, sans la déplacer."""

import datetime as dt
import json

import pytest
import univers
from aides_arbre import _ECRITS, nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

BLOC = ("\n<!-- orchestrateur:debut -->\n## Fiche\n- **Fait** : page prête\n- **Résultat** : {res}\n"
        "- **Essai** : {essai}\n- **Situation** : \n- **Reste à faire** : \n- **Prochain pas** : {pas}\n"
        "<!-- orchestrateur:fin -->\n")


@pytest.fixture(autouse=True)
def _ranger(serveur):
    _ECRITS.append(serveur.vault / "Projets" / "C1-Boite")  # retiré en sortie : rien ne fuit vers les autres scénarios
    univers.ecrire(serveur.vault, "Projets/C1-Boite/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Boite\n---\n")


def _journal(serveur, ident, lignes):
    d = serveur.dossier / "journal" / dt.date.today().isoformat()
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{ident}-090000.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lignes), encoding="utf-8")


def test_boite_attendu_fixee_sous_le_fil_message_posterieur_au_dessus(page, serveur):
    pas = "Publier la page ? a) oui, elle part ce soir b) non, elle reste en brouillon"
    univers.ecrire(serveur.vault, "Projets/C1-Boite/taches/bo-question.md",
                   univers.tache("Boite Question", statut="retour-humain") + BLOC.format(res="", essai="", pas=pas))
    lignes = [{"type": "orch_message", "texte": f"Message {i}", "date": f"2026-12-05T09:00:{i:02d}"} if i % 2 == 0
              else {"type": "texte", "texte": "Réponse de l'agent. " * 30} for i in range(12)]
    _journal(serveur, "bo-question", [*lignes, {"type": "texte", "texte": pas},
                                      {"type": "orch_remontee", "texte": "« Autre » a fini un tour", "date": "2026-12-05T10:00:00"}])
    page.goto(f"{serveur.url}/#t=bo-question")
    boite = page.locator("[data-id=boite-decision]")
    expect(boite).to_have_attribute("data-genre", "attendu")
    expect(boite).to_have_attribute("role", "region")
    expect(boite).to_have_attribute("aria-live", "polite")
    expect(boite.locator(".boite-titre")).to_have_text("Attendu de vous")
    expect(boite.locator(".boite-texte")).to_have_text("Publier la page ?")
    expect(boite.locator(".boite-choix button")).to_have_count(2)
    if page.locator("[data-id=details]").is_visible():  # « Détails » épinglé par un scénario précédent : la vue par défaut est repliée
        page.click("[data-id=details-bascule]")
        expect(page.locator("[data-id=details]")).to_be_hidden()
    remontee = page.locator(".conv .msg.systeme.remontee")
    expect(remontee).to_be_visible()
    b, saisie, defile = boite.bounding_box(), page.locator("form.composer textarea").bounding_box(), page.locator(".d-defile").bounding_box()
    assert b["y"] + b["height"] <= saisie["y"] + 1  # au-dessus du champ de saisie, en tête de la zone de réponse
    assert defile["y"] + defile["height"] <= b["y"] + 1  # hors du fil qui défile : toujours visible
    assert b["height"] <= 768 / 3  # jamais plus d'un tiers de la hauteur utile
    page.locator(".d-defile").evaluate("d => d.scrollTop = 0")  # remonter le fil ne déplace pas la boîte
    assert abs(boite.bounding_box()["y"] - b["y"]) < 1
    page.locator(".d-defile").evaluate("d => d.scrollTop = d.scrollHeight")
    assert remontee.bounding_box()["y"] + remontee.bounding_box()["height"] <= b["y"] + 1  # le message postérieur : au-dessus
    assert float(remontee.evaluate("e => getComputedStyle(e).opacity")) < 1  # en journal atténué
    boite.locator(".boite-choix button").first.click()
    expect(page.locator("form.composer textarea")).to_have_value("oui, elle part ce soir")
    assert not page.erreurs


def test_boite_livre_a_valider_puis_absente_sans_attente(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C1-Boite/taches/bo-livre.md",
                   univers.tache("Boite Livre", statut="fait", extra="session: s-bo\n")
                   + BLOC.format(res="https://exemple.test/page", essai="ouvrir l'adresse", pas=""))
    univers.ecrire(serveur.vault, "Projets/C1-Boite/taches/bo-rien.md", univers.tache("Boite Rien", statut="a-faire"))
    page.goto(f"{serveur.url}/#t=bo-livre")
    boite = page.locator("[data-id=boite-decision]")
    expect(boite).to_have_attribute("data-genre", "livre")
    expect(boite.locator(".boite-essai")).to_contain_text("ouvrir l'adresse")
    page.goto(f"{serveur.url}/#t=bo-rien")
    page.wait_for_selector(".d-une")
    expect(page.locator(".d-une")).to_contain_text("Boite Rien")
    expect(page.locator("[data-id=boite-decision]")).to_have_count(0)
    assert not page.erreurs


def test_details_epingle_le_fil_garde_40_pourcent_et_la_boite_tient_sur_une_ligne(page, serveur):
    pas = "Publier la page ? a) oui, elle part ce soir b) non, elle reste en brouillon"
    univers.ecrire(serveur.vault, "Projets/C1-Boite/taches/bo-epingle.md",
                   univers.tache("Boite Epingle", statut="retour-humain") + BLOC.format(res="", essai="", pas=pas))
    page.goto(f"{serveur.url}/#t=bo-epingle")
    page.evaluate("localStorage.setItem('gb.detail-ouvert', '1')")  # « Détails » épinglé, comme le choix mémorisé de l'utilisateur
    page.reload()
    try:
        expect(page.locator("[data-id=details]")).to_be_visible()
        boite = page.locator("[data-id=boite-decision]")
        expect(boite.locator(".boite-extrait")).to_be_visible()
        expect(boite.locator(".boite-corps")).to_be_hidden()
        b, saisie, champ = boite.bounding_box(), page.locator("form.composer").bounding_box(), page.locator("form.composer textarea").bounding_box()
        fil, vue = page.locator(".d-defile").bounding_box(), page.locator(".detail").bounding_box()
        assert b["height"] <= 40  # une ligne
        assert fil["height"] >= 0.4 * vue["height"], (fil, vue)  # le fil garde sa place
        assert saisie["y"] + saisie["height"] <= 768 + 1  # la saisie reste à l'écran
        boite.locator("[data-id=boite-voir]").click()
        corps = boite.locator(".boite-corps")
        expect(corps).to_be_visible()
        assert abs(page.locator("form.composer textarea").bounding_box()["y"] - champ["y"]) < 1  # superposition : la saisie ne bouge pas
        assert corps.bounding_box()["y"] + corps.bounding_box()["height"] <= b["y"] + 3  # au-dessus de la boîte, sur le fil
        expect(corps.locator(".boite-choix button")).to_have_count(2)
        assert not page.erreurs
    finally:
        page.evaluate("localStorage.setItem('gb.detail-ouvert', '0')")


def test_details_epingle_sans_boite_le_fil_garde_40_pourcent(page, serveur):
    """Symptôme (05/12) : « Détails » épinglé à 1366×768 laissait au fil une vingtaine de pixels, boîte ou non."""
    univers.ecrire(serveur.vault, "Projets/C1-Boite/taches/bo-sans.md",
                   univers.tache("Boite Sans", statut="a-faire") + BLOC.format(res="x", essai="y", pas="z"))
    page.goto(f"{serveur.url}/#t=bo-sans")
    page.evaluate("localStorage.setItem('gb.detail-ouvert', '1')")
    page.reload()
    try:
        details = page.locator("[data-id=details]")
        expect(details).to_be_visible()
        expect(details.locator("select[aria-label]").first).to_be_attached()  # fiche remplie : avant, la zone n'est qu'un cadre vide
        expect(page.locator("[data-id=boite-decision]")).to_have_count(0)
        fil, vue = page.locator(".d-defile").bounding_box(), page.locator(".detail").bounding_box()
        assert fil["height"] >= 0.4 * vue["height"], (fil, vue)
        assert details.evaluate("d => d.scrollHeight > d.clientHeight && getComputedStyle(d).overflowY === 'auto'")  # défile dans sa zone
        assert page.locator("form.composer").bounding_box()["y"] + page.locator("form.composer").bounding_box()["height"] <= 768 + 1
        assert not page.erreurs
    finally:
        page.evaluate("localStorage.setItem('gb.detail-ouvert', '0')")
