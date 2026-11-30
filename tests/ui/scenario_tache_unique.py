"""Scénario du développement en tâche unique (INV-UNIQUE-1, INV-UNIQUE-2) : activer sur un projet de test depuis
l'en-tête de la cascade, aperçu, mutualiser ; l'arbre ne garde que la tâche unique et les exclusions, le journal se
lit, « Nouvelle tâche » ajoute une ligne au lieu d’une tâche."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, exact, ligne, projet
from playwright.sync_api import expect

NOM = "C1-UniqueUI"
PROJET = f"Projets/{NOM}"


def test_activer_mutualiser_puis_nouvelle_demande_en_ligne(page, serveur):
    projet(serveur, NOM, {
        "uq-close": ("Ancienne close UQ", "statut: cloture\n"),
        "uq-faire": ("Travail à faire UQ", ""),
        "uq-question": ("Question posée UQ", "statut: retour-humain\ncommentaire: Choisir A ou B ?\n"),
        "uq-moi": ("Menée par moi UQ", "executant: humain\n")})
    messages = []
    page.on("dialog", lambda d: (messages.append(d.message), d.accept()))
    charger(page)
    ligne(page, "UniqueUI").locator(".titre").click(position={"x": 4, "y": 4})
    choix = page.locator(".casc-outils select[data-developpement]")
    expect(choix).to_be_visible()

    # Activation : confirmation, puis tâche unique et journal créés.
    choix.select_option("tache-unique")
    expect(page.locator(".casc-outils [data-id=mutualiser]")).to_be_visible(timeout=10000)
    assert messages and "tâche unique" in messages[0]
    assert "developpement: tache-unique" in (serveur.vault / PROJET / "contexte.md").read_text("utf-8")

    # Aperçu : comptes et classement, puis mutualisation.
    page.locator(".casc-outils [data-id=mutualiser]").click()
    apercu = page.locator("dialog[open] [data-id=mutualisation-apercu]")
    expect(apercu).to_be_visible()
    expect(apercu.locator("[data-genre=archiver] summary")).to_contain_text("1 closes")
    expect(apercu.locator("[data-genre=laisser] summary")).to_contain_text("1 laissées")
    with page.expect_response(lambda r: r.url.endswith("/api/developpement/mutualisation") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 200 and rep.value.json()["total"] == 3, rep.value.text()
    assert (serveur.vault / PROJET / "archives/taches/uq-close.md").is_file()

    # Arbre : la tâche unique et l'exclusion restent, les fiches rangées n'y sont plus.
    expect(page.locator("#arbre .ligne .titre", has_text=exact("Ancienne close UQ"))).to_have_count(0, timeout=10000)
    expect(page.locator("#arbre .ligne .titre", has_text=exact("Travail à faire UQ"))).to_have_count(0)
    expect(page.locator("#arbre .ligne .titre", has_text=exact("Développement — UniqueUI"))).to_have_count(1)
    expect(page.locator("#arbre .ligne .titre", has_text=exact("Menée par moi UQ"))).to_have_count(1)

    # Journal lisible depuis l'en-tête.
    page.locator(".casc-outils [data-id=journal-dev]").click()
    expect(page.locator(".vue-note")).to_contain_text("Ancienne close UQ", timeout=10000)

    # « Nouvelle tâche » dans le projet : une ligne de la tâche unique, aucune tâche créée.
    page.click("#btn-nouvelle")
    page.select_option("dialog[open] select[name=conteneur]", PROJET)
    page.fill("dialog[open] input[name=titre]", "Ajouter un export UQ")
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 201 and rep.value.json()["tache_unique"], rep.value.text()
    unique = rep.value.json()["id"]
    textes = [x["texte"] for x in page.request.get(f"{serveur.url}/api/taches/{unique}").json()["fiche"]["lignes"]]
    assert "Ajouter un export UQ" in textes and "Travail à faire UQ" in textes
    expect(page.locator("#arbre .ligne .titre", has_text=exact("Ajouter un export UQ"))).to_have_count(0)
    assert not page.erreurs, page.erreurs
