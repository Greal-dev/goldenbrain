"""Rapport d'avancement du manager (INV-SUPERVISION-3) : encart des Réglages (groupe Connexions), fréquence choisie et
écrite dans `config.toml`, jour proposé en hebdomadaire, seconde heure ajoutée, « Rapport maintenant » accepté ; retour à « Désactivé »
(serveur partagé : les autres scénarios retrouvent le défaut)."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

from goldenbrain import config_cles


def test_reglage_du_rapport_et_rapport_maintenant(page, serveur):
    page.goto(page.url_serveur + "/#reglages/supervision")
    page.wait_for_selector("[data-id=supervision-desactive]")
    expect(page.locator("[data-id=supervision-desactive]")).to_have_attribute("aria-pressed", "true")
    expect(page.locator("[data-id=supervision-etat]")).to_be_visible()
    try:
        with page.expect_response(lambda r: r.url.endswith("/api/manager/supervision") and r.request.method == "PUT") as rep:
            page.click("[data-id=supervision-hebdo]")
        assert rep.value.json()["frequence"] == "hebdo" and rep.value.json()["prochaine"]
        assert config_cles.lire(serveur.vault.parent / "config.toml")["supervision"]["frequence"] == "hebdo"
        expect(page.locator("[data-id=supervision-hebdo]")).to_have_attribute("aria-pressed", "true")
        expect(page.locator("[data-id=supervision-jour]")).to_be_visible()
        expect(page.locator("[data-id=supervision-etat]")).to_contain_text("Prochain rapport")
        with page.expect_response(lambda r: r.url.endswith("/api/manager/supervision") and r.request.method == "PUT") as rep:
            page.click("[data-id=supervision-ajouter-heure]")
        assert rep.value.json()["heures"] == ["08:30", "20:00"], rep.value.json()
        expect(page.locator("[data-id=supervision-heure-1]")).to_have_value("20:00")
        with page.expect_response(lambda r: r.url.endswith("/api/manager/supervision/maintenant")) as rep:
            page.click("[data-id=supervision-maintenant]")
        assert rep.value.status == 202, rep.value.text()
    finally:
        if page.locator("[data-id=supervision-retirer-1]").count():
            with page.expect_response(lambda r: r.url.endswith("/api/manager/supervision") and r.request.method == "PUT"):
                page.click("[data-id=supervision-retirer-1]")
        page.click("[data-id=supervision-desactive]")
        expect(page.locator("[data-id=supervision-desactive]")).to_have_attribute("aria-pressed", "true")
    assert not page.erreurs, page.erreurs
