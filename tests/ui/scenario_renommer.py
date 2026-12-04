"""Renommer une tâche (INV-RENOMMER-1) : clic sur le titre, Échap annule, Entrée enregistre sans changer
le fichier ; proposition « renommer » acceptée depuis la page « Décisions » (INV-RENOMMER-2)."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet, rang
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}


def test_renommer_depuis_la_fiche(page, serveur):
    projet(serveur, "C1-Renom", {"rn-un": ("Ventes du club RN", "")})
    fichier = serveur.vault / "Projets" / "C1-Renom" / "taches" / "rn-un.md"
    charger(page)
    ligne(page, "Ventes du club RN").click()
    titre = page.locator(".d-titre")
    expect(titre).to_have_text("Ventes du club RN")

    titre.click()  # Échap annule : rien n'est écrit
    champ = page.locator("[data-id=titre-champ]")
    expect(champ).to_be_focused()
    champ.fill("Abandonné")
    champ.press("Escape")
    expect(page.locator(".d-titre")).to_have_text("Ventes du club RN")
    assert "# Ventes du club RN" in fichier.read_text(encoding="utf-8")

    page.locator(".d-titre").click()  # Entrée enregistre
    page.locator("[data-id=titre-champ]").fill("API/MCP ventes du club RN")
    page.locator("[data-id=titre-champ]").press("Enter")
    expect(page.locator(".d-titre")).to_have_text("API/MCP ventes du club RN")
    texte = fichier.read_text(encoding="utf-8")
    assert "# API/MCP ventes du club RN" in texte and "Ventes du club RN\n" not in texte.replace("API/MCP ventes du club RN", "")
    assert fichier.exists() and page.locator("[data-id=titre-champ]").count() == 0
    expect(ligne(page, "API/MCP ventes du club RN")).to_be_visible()  # le volet de gauche suit
    assert not page.erreurs, page.erreurs


def test_proposition_renommer_appliquee_d_office_et_annulable_depuis_decisions(page, serveur):
    projet(serveur, "C1-RenomProp", {"rp-un": ("Ventes du club RP", "")})
    p = page.request.post(serveur.url + "/api/propositions", headers=H, data={
        "type": "renommer", "tache": "rp-un", "valeur": "API/MCP ventes du club RP", "de": "revue-rp",
        "motif": "Le contenu est un accès MCP/API, pas les ventes."}).json()
    assert p["etat"] == "acceptee" and p["auto"]  # INV-PROP-1 : geste de routine, appliqué d'office
    fiche = serveur.vault.joinpath("Projets/C1-RenomProp/taches/rp-un.md")
    assert "# API/MCP ventes du club RP" in fiche.read_text(encoding="utf-8")
    page.goto(page.url_serveur + "/#decisions")
    office = page.locator(".dc-office")
    office.locator(":scope > summary").click()
    geste = office.locator(f"li.dc-office-geste[data-n='{p['n']}']")
    expect(geste).to_contain_text("API/MCP ventes du club RP")
    expect(geste).to_have_attribute("title", "Le contenu est un accès MCP/API, pas les ventes.")
    geste.locator("[data-annuler]").click()
    expect(geste).to_have_count(0, timeout=5000)
    assert fiche.read_text(encoding="utf-8").count("# Ventes du club RP") == 1
    assert not page.erreurs, page.erreurs


def test_renommer_enregistre_aussi_en_quittant_le_champ(page, serveur):
    """Téléphone : « OK » du clavier ou toucher ailleurs ferme le champ sans Entrée ; le titre tapé doit être gardé."""
    projet(serveur, "C1-RenomTel", {"rt-un": ("Ventes du club RT", "")})
    fichier = serveur.vault / "Projets" / "C1-RenomTel" / "taches" / "rt-un.md"
    charger(page)
    ligne(page, "Ventes du club RT").click()
    page.locator(".d-titre").click()
    page.locator("[data-id=titre-champ]").fill("Titre modifié au pouce")
    page.locator("[data-id=titre-champ]").blur()
    expect(page.locator(".d-titre")).to_have_text("Titre modifié au pouce")
    assert "# Titre modifié au pouce" in fichier.read_text(encoding="utf-8")
    assert not page.erreurs, page.erreurs


def test_renommer_un_projet_dossier_depuis_sa_vue(page, serveur):
    """INV-RENOMMER-3 : le titre de la vue d'un projet se renomme ; le dossier, l'identifiant et ses tâches ne bougent pas."""
    projet(serveur, "C1-RenomPrj", {"pr-un": ("Tâche du projet PR", "")})
    dossier = serveur.vault / "Projets" / "C1-RenomPrj"
    charger(page)
    ligne(page, "RenomPrj").locator(".titre").click(position={"x": 4, "y": 4})
    titre = page.locator(".casc-titre")
    expect(titre).to_have_text("RenomPrj")
    titre.click()
    champ = page.locator("[data-id=titre-champ]")
    champ.fill("Abandonné")
    champ.press("Escape")  # Échap annule : rien n'est écrit
    expect(page.locator(".casc-titre")).to_have_text("RenomPrj")
    assert "# Abandonné" not in (dossier / "contexte.md").read_text(encoding="utf-8")

    page.locator(".casc-titre").click()
    page.locator("[data-id=titre-champ]").fill("Projet rebaptisé PR")
    page.locator("[data-id=titre-champ]").press("Enter")
    expect(page.locator(".casc-titre")).to_have_text("Projet rebaptisé PR")
    expect(ligne(page, "Projet rebaptisé PR")).to_be_visible()  # l'arbre suit
    expect(page.locator(".fil [aria-current=location]")).to_have_text("Projet rebaptisé PR")  # fil d'Ariane
    texte = (dossier / "contexte.md").read_text(encoding="utf-8")
    assert "nom: RenomPrj" in texte and "# Projet rebaptisé PR" in texte  # frontmatter intact, titre posé
    assert (dossier / "taches" / "pr-un.md").is_file() and not (serveur.vault / "Projets" / "C1-Projet rebaptisé PR").exists()
    rang(page, "Tâche du projet PR").click()  # la tâche du projet reste ouvrable
    expect(page.locator(".d-titre")).to_have_text("Tâche du projet PR")
    assert not page.erreurs, page.erreurs
