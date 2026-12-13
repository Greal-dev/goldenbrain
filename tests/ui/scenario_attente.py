"""Dépendances visibles (INV-ATTENTE-1) : badge « attend » dans l'arbre et ligne « Attend : » sur la fiche à
1366×690, filtre « Attend un prérequis », badge disparu et ligne de déblocage après passage du prérequis à fait."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

TACHES = {
    "at-a": ("Fondation Attend", ""),
    "at-b": ("Façade Attend", "prerequis: [at-a]\n"),
    "at-c": ("Toiture Attend", "prerequis: [at-fantome]\n"),
    "at-d": ("Libre Attend", ""),
}


def test_badge_fiche_filtre_et_deblocage(page, serveur):
    projet(serveur, "C1-Attend", TACHES)
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    facade = ligne(page, "Façade Attend")
    badge = facade.locator(".badge-attend")
    expect(badge).to_be_visible()
    expect(badge).to_have_text("⏳ 1")
    expect(badge).to_have_attribute("title", "Attend : Fondation Attend")
    expect(ligne(page, "Libre Attend").locator(".badge-attend")).to_have_count(0)
    expect(ligne(page, "Toiture Attend").locator(".badge-attend.casse")).to_have_count(1)  # lien cassé, pas attente
    expect(ligne(page, "Toiture Attend").locator(".badge-attend:not(.casse)")).to_have_count(0)

    facade.click()
    attend = page.locator("[data-id=liens-attend]")
    expect(attend).to_be_visible()
    expect(attend).to_contain_text("Attend :")
    expect(attend.locator("button.lien-titre")).to_have_text("Fondation Attend")
    expect(attend.locator(".pastille")).to_have_attribute("aria-label", "À faire")

    page.click("#btn-filtres")
    page.check("#f-attend")
    visibles = page.locator("#arbre .ligne.t-tache .titre").all_inner_texts()
    assert "Façade Attend" in visibles and "Libre Attend" not in visibles and "Fondation Attend" not in visibles
    page.uncheck("#f-attend")
    page.keyboard.press("Escape")

    r = page.request.post(page.url_serveur + "/api/taches/at-a/statut", headers={"X-Orchestrateur": "1"}, data={"statut": "fait"})  # en-tête anti-CSRF
    assert r.status == 200
    page.reload()
    page.wait_for_selector("#arbre .ligne")
    expect(ligne(page, "Façade Attend").locator(".badge-attend")).to_have_count(0)
    ligne(page, "Façade Attend").click()
    expect(page.locator(".d-titre")).to_have_text("Façade Attend")
    expect(page.locator("[data-id=liens-attend]")).to_have_count(0)
    # INV-NIVEAUX-1 : la trace du déblocage va au journal de la tâche, une seule fois, et non dans sa fiche.
    trace = "Prérequis terminé : Fondation Attend — plus rien n'attend"
    assert (serveur.vault / "Projets/C1-Attend/journal/at-b.md").read_text(encoding="utf-8").count(trace) == 1
    assert trace not in page.request.get(page.url_serveur + "/api/taches/at-b").json()["corps"]
    assert not page.erreurs, page.erreurs
