"""But de la séance sur la fiche (INV-BUT-1) : une ligne discrète sous l'en-tête, éditable en place (Entrée,
Échap, vide = retirer) ; sans but, « Fixer un but » dans « Détails ». Bureau et téléphone."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import projet
from playwright.sync_api import expect
from scenario_telephone import _telephone

BUT = "Accueil publié — atteint quand /accueil répond 200"


def _fichier(serveur, nom, fichier):
    return serveur.vault / "Projets" / nom / "taches" / f"{fichier}.md"


def test_fiche_but_visible_et_editable_bureau(page, serveur):
    projet(serveur, "C1-ButBureau", {"but-bureau": ("Tâche au but", f'but: "{BUT}"\n'), "sans-but": ("Tâche sans but", "")})
    page.goto(page.url_serveur + "/#t=but-bureau")
    ligne = page.locator(".d-but-ligne [data-id=but]")
    expect(ligne).to_contain_text(BUT)
    expect(ligne).to_be_visible()

    ligne.click()  # Échap annule : rien n'est écrit
    champ = page.locator("[data-id=but-champ]")
    expect(champ).to_be_focused()
    champ.fill("Autre chose")
    champ.press("Escape")
    expect(page.locator(".d-but-ligne [data-id=but]")).to_contain_text(BUT)

    page.locator(".d-but-ligne [data-id=but]").click()  # Entrée enregistre
    page.locator("[data-id=but-champ]").fill("Page servie — atteint quand le test passe")
    page.locator("[data-id=but-champ]").press("Enter")
    expect(page.locator(".d-but-ligne [data-id=but]")).to_contain_text("Page servie — atteint quand le test passe")
    texte = _fichier(serveur, "C1-ButBureau", "but-bureau").read_text(encoding="utf-8")
    assert 'but: "Page servie — atteint quand le test passe"' in texte and "# Tâche au but" in texte

    page.locator(".d-but-ligne [data-id=but]").click()  # vide = retirer ; « Fixer un but » passe dans « Détails »
    page.locator("[data-id=but-champ]").fill("")
    page.locator("[data-id=but-champ]").press("Enter")
    expect(page.locator(".d-but-ligne [data-id=but]")).to_have_count(0)
    expect(page.locator("#details [data-id=but]")).to_be_attached()  # la fiche redessinée : l'écriture est faite
    assert "but:" not in _fichier(serveur, "C1-ButBureau", "but-bureau").read_text(encoding="utf-8")
    assert not page.erreurs, page.erreurs


def test_fiche_sans_but_fixer_depuis_details(page, serveur):
    projet(serveur, "C1-ButDet", {"but-det": ("Tâche à cadrer", "")})
    page.goto(page.url_serveur + "/#t=but-det")
    expect(page.locator(".d-titre")).to_have_text("Tâche à cadrer")
    expect(page.locator(".d-but-ligne [data-id=but]")).to_have_count(0)  # sans but : rien sous l'en-tête
    page.locator("[data-id=details-bascule]").click()
    page.locator("#details [data-id=but]").click()
    page.locator("[data-id=but-champ]").fill(BUT)
    page.locator("[data-id=but-champ]").press("Enter")
    expect(page.locator(".d-but-ligne [data-id=but]")).to_contain_text(BUT)
    assert f'but: "{BUT}"' in _fichier(serveur, "C1-ButDet", "but-det").read_text(encoding="utf-8")
    assert not page.erreurs, page.erreurs


def test_fiche_but_au_telephone(navigateur, serveur):
    projet(serveur, "C1-ButTel", {"but-tel": ("Tâche au pouce", f'but: "{BUT}"\n')})
    ctx, page = _telephone(navigateur)
    try:
        page.goto(serveur.url + "/#t=but-tel")
        ligne = page.locator(".d-but-ligne [data-id=but]")
        expect(ligne).to_be_visible()
        expect(ligne).to_contain_text(BUT)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        ligne.tap()
        page.locator("[data-id=but-champ]").fill("Modifié au pouce")
        page.locator("[data-id=but-champ]").blur()  # « OK » du clavier : le but tapé est gardé
        expect(page.locator(".d-but-ligne [data-id=but]")).to_contain_text("Modifié au pouce")
        assert 'but: Modifié au pouce\n' in _fichier(serveur, "C1-ButTel", "but-tel").read_text(encoding="utf-8")
        assert not page.erreurs, page.erreurs
    finally:
        ctx.close()
