"""En-tête d'un projet (vue en cascade) : « ＋ Tâche » et « ＋ Sous-projet » créent en enfant, par le chemin du pied de
l'arbre, conteneur verrouillé sur ce projet ; l'en-tête tient sur la fenêtre 1366×690."""

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import _ECRITS, charger, ligne
from playwright.sync_api import expect

CAS = "Casquettes/C7-Enfant"
PROJET = f"{CAS}/Ecrits-en"


def _ouvrir_projet(page, serveur):
    _ECRITS.append(serveur.vault / CAS)
    univers.ecrire(serveur.vault, f"{PROJET}/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Écrits EN\n---\n")
    univers.ecrire(serveur.vault, f"{PROJET}/taches/en-mere.md", univers.tache("Mère EN"))
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    ligne(page, "Écrits EN").locator(".titre").click(position={"x": 4, "y": 4})
    expect(page.locator(".casc-outils [data-ajout=tache]")).to_be_visible()


def test_entete_tient_sans_debordement(page, serveur):
    _ouvrir_projet(page, serveur)
    boites = page.evaluate("""() => { const e = document.querySelector('.casc-tete').getBoundingClientRect();
      return [innerWidth, document.documentElement.scrollWidth, e.right,
        ...[...document.querySelectorAll('.casc-outils [data-ajout]')].map((b) => b.getBoundingClientRect().right)]; }""")
    assert boites[1] <= boites[0] and all(r <= boites[0] for r in boites[2:]), boites
    assert not page.erreurs, page.erreurs


def test_tache_dans_ce_projet_conteneur_verrouille(page, serveur):
    _ouvrir_projet(page, serveur)
    page.locator(".casc-outils [data-ajout=tache]").click()
    assert page.locator("dialog[open] select[name=conteneur]").count() == 0
    assert page.locator("dialog[open] input[name=lieu]").get_attribute("readonly") is not None
    page.fill("dialog[open] input[name=titre]", "Écrire la dédicace EN")
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 201, rep.value.text()
    assert rep.value.request.post_data_json["conteneur"] == PROJET
    expect(page.locator("#arbre .ligne .titre", has_text="Écrire la dédicace EN")).to_be_visible(timeout=10000)
    assert not page.erreurs, page.erreurs


def test_sous_projet_sous_ce_projet(page, serveur):
    _ouvrir_projet(page, serveur)
    page.locator(".casc-outils [data-ajout=projet]").click()
    page.fill("dialog[open] input[name=nom]", "Sous EN")
    with page.expect_response(lambda r: r.url.endswith("/api/conteneurs") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status in (200, 201), rep.value.text()
    assert rep.value.request.post_data_json["dans"] == PROJET
    page.wait_for_selector("#arbre .ligne.t-conteneur .titre:text-is('Sous EN')")
    assert not page.erreurs, page.erreurs
