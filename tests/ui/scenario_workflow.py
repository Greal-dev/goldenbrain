"""Workflow « push » (INV-WORKFLOW-1, INV-WORKFLOW-4) : relais posé depuis la carte « Liens » de la fiche (« Passer le
relais à… »), consigne enregistrée, « Reçoit de : … (0/1 livrées) » sur la tâche suivante."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect


def test_poser_un_relais_depuis_la_fiche(page, serveur):
    projet(serveur, "C1-Flux", {
        "wf-a": ("Rédaction Flux", ""),
        "wf-b": ("Relecture Flux", ""),
    })
    charger(page)
    ligne(page, "Rédaction Flux").locator(".titre").click(position={"x": 4, "y": 4})
    expect(page.locator(".d-titre")).to_have_text("Rédaction Flux")
    page.locator(".liens-carte [data-id=passer-relais]").click()
    expect(page.locator("dialog.dlg input[value=relais]")).to_be_checked()
    page.fill("#lier-q", "Relecture Flux")
    page.locator("#lier-liste li", has_text="Relecture Flux").first.dispatch_event("mousedown")
    page.locator("dialog.dlg button[type=submit]").click()
    expect(page.locator(".liens-carte .lien-groupe", has_text="Ensuite (relais)")).to_contain_text("Relecture Flux")

    page.fill(".liens-carte [data-id=workflow-consigne]", "Relis le chapitre deux")
    page.locator(".liens-workflow button", has_text="Enregistrer").click()
    expect(page.locator(".liens-carte [data-id=workflow-consigne]")).to_have_value("Relis le chapitre deux")
    fm = page.request.get(serveur.url + "/api/taches/wf-a").json()["frontmatter"]
    assert fm["relais"] == ["wf-b"] and fm["consigne_relais"] == "Relis le chapitre deux"

    ligne(page, "Relecture Flux").locator(".titre").click(position={"x": 4, "y": 4})
    expect(page.locator(".d-titre")).to_have_text("Relecture Flux")
    expect(page.locator("[data-id=workflow-recoit]")).to_have_text("Reçoit de : Rédaction Flux (0/1 livrées)")
    assert not page.erreurs, page.erreurs
