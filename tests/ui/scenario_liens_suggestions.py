"""Lier plutôt que recopier (INV-LIEN-3) : deux suggestions cochées dans « Nouvelle tâche » deviennent des liens
visibles sur la fiche ; « Proches non liées » d'une fiche lie d'un clic, avec le type choisi."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

from tests.ui import univers


def _attendre_index(page, titre, chemin):
    """L'index des notes suit le disque avec quelques secondes de retard : attendre qu'il propose la note écrite."""
    for _ in range(60):
        r = page.request.get(f"{page.url_serveur}/api/rapprochement/proches", params={"titre": titre, "notes": "1"})
        if any(n["chemin"] == chemin for n in r.json().get("notes", [])):
            return
        page.wait_for_timeout(500)
    raise AssertionError(f"l'index ne voit pas {chemin}")


def test_nouvelle_tache_deux_suggestions_cochees_deviennent_des_liens(page, serveur):
    projet(serveur, "C1-Lsug", {"ls-a": ("Barème des loyers Lsug", ""), "ls-b": ("Quittances des loyers Lsug", "")})
    univers.ecrire(serveur.vault, "Projets/C1-Lsug/Lsug barème loyers.md", "# Lsug barème loyers\n\nIndexation annuelle.\n")
    _attendre_index(page, "Indexation annuelle Lsug loyers", "Projets/C1-Lsug/Lsug barème loyers.md")
    charger(page)
    page.click("#btn-nouvelle")
    page.fill("input[name=titre]", "Indexation annuelle Lsug loyers")
    tache_a = page.locator("[data-id=proches] .proche[data-id=ls-a] input.lier-case")
    note = page.locator("[data-id=notes-proches] input.lier-case[data-lier='Projets/C1-Lsug/Lsug barème loyers.md']")
    expect(tache_a).to_be_visible()
    expect(note).to_be_visible()
    expect(page.locator("[data-id=proches] input.lier-case:checked")).to_have_count(0)  # rien de coché d'office
    tache_a.check()
    note.check()
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click(".dlg-actions .primaire")
    assert rep.value.status == 201
    ident = rep.value.json()["id"]
    expect(page.locator(".liens-carte .lien-groupe", has_text="Voir aussi")).to_contain_text("Barème des loyers Lsug")
    expect(page.locator(".liens-carte")).not_to_contain_text("Quittances des loyers Lsug")  # non cochée : non liée
    corps = page.request.get(serveur.url + f"/api/taches/{ident}").json()["corps"]
    assert "## Notes liées\n- [[Projets/C1-Lsug/Lsug barème loyers]]" in corps
    assert not page.erreurs, page.erreurs


def test_proches_non_liees_lier_d_un_clic(page, serveur):
    projet(serveur, "C1-Lsug2", {"ls-c": ("Réviser le contrat assurance Lsug2", ""),
                                 "ls-d": ("Renouveler assurance habitation Lsug2", "")})
    charger(page)
    ligne(page, "Réviser le contrat assurance Lsug2").click()
    expect(page.locator(".d-titre")).to_have_text("Réviser le contrat assurance Lsug2")
    bloc = page.locator("[data-id=proches-non-liees]")
    expect(bloc).not_to_have_attribute("open", "")  # replié : rien n'est calculé avant l'ouverture
    with page.expect_response(lambda r: "/rapprochement/taches/ls-c/proches" in r.url):
        bloc.locator("summary").click()
    li = bloc.locator("li[data-proche=ls-d]")
    li.locator("select.type-lien").select_option("prerequis")
    li.locator("button.btn").click()
    expect(page.locator(".liens-carte .lien-groupe", has_text="Prérequis (à terminer avant)")).to_contain_text(
        "Renouveler assurance habitation Lsug2")
    expect(bloc.locator("li[data-proche=ls-d]")).to_have_count(0)
    assert not page.erreurs, page.erreurs
