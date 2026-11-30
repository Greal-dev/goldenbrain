"""Bases modifiables (INV-BASES-2) : éditer texte, nombre, date, case → relu après rechargement ;
Échap annule ; nouvelle ligne ; nouvelle propriété écrite à la première saisie seulement ; fiche de
tâche en lecture seule ; 409 si la note a changé ailleurs, puis « Relire » ; tri et filtre intacts."""

import re

import univers
from aides_arbre import _ECRITS, nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

DOSSIER = "BasesEdition/Depenses"


def _monde(serveur):
    _ECRITS.append(serveur.vault / "BasesEdition")
    v = serveur.vault
    univers.ecrire(v, f"{DOSSIER}/courses.md",
                   "---\n# relevé de mars\nlibelle: 'Courses'\nmontant: 80  # euros\ndate: 2026-03-02\npaye: false\n---\n# Courses\n")
    univers.ecrire(v, f"{DOSSIER}/loyer.md", "---\nlibelle: Loyer\nmontant: 700\ndate: 2026-03-01\npaye: true\n---\n")
    univers.ecrire(v, f"{DOSSIER}/suivi.md", "---\ntype: tache\nlibelle: Suivi\nmontant: 5\n---\n")


def _texte(serveur, nom):
    return (serveur.vault / DOSSIER / f"{nom}.md").read_text(encoding="utf-8")


def _cellule(page, nom, col):
    return page.locator(f"tr.base-ligne[data-chemin='{DOSSIER}/{nom}.md'] td[data-col='{col}']")


def _saisir(page, nom, col, valeur):
    _cellule(page, nom, col).dblclick()
    champ = _cellule(page, nom, col).locator(".base-editeur")
    champ.fill(valeur)
    champ.press("Enter")
    expect(champ).to_have_count(0)


def test_base_edition_cellules_lignes_proprietes(page, serveur):
    _monde(serveur)
    page.goto(page.url_serveur + f"/#base={DOSSIER}")
    lignes = page.locator("tr.base-ligne")
    expect(lignes).to_have_count(3)

    # Texte, nombre, date : seule la ligne de la propriété change, commentaires et guillemets intacts.
    _saisir(page, "courses", "libelle", "Courses d'avril")
    expect(_cellule(page, "courses", "libelle")).to_have_text("Courses d'avril")
    _saisir(page, "courses", "montant", "95")
    expect(_cellule(page, "courses", "montant")).to_have_text("95")
    _saisir(page, "courses", "date", "2026-04-02")
    expect(_cellule(page, "courses", "date")).to_have_text("2026-04-02")
    # Case : Entrée sur la cellule ouvre l'éditeur, Espace coche, Entrée enregistre.
    _cellule(page, "courses", "paye").click()
    page.keyboard.press("Enter")
    page.keyboard.press("Space")
    page.keyboard.press("Enter")
    expect(_cellule(page, "courses", "paye").locator(".base-case.coche")).to_have_count(1)
    assert _texte(serveur, "courses") == ("---\n# relevé de mars\nlibelle: 'Courses d''avril'\nmontant: 95  # euros\n"
                                          "date: 2026-04-02\npaye: true\n---\n# Courses\n")

    # Échap annule : ni l'affichage ni la note ne changent.
    avant = _texte(serveur, "loyer")
    _cellule(page, "loyer", "libelle").dblclick()
    _cellule(page, "loyer", "libelle").locator(".base-editeur").fill("Rien")
    page.keyboard.press("Escape")
    expect(_cellule(page, "loyer", "libelle")).to_have_text("Loyer")
    assert _texte(serveur, "loyer") == avant

    # Relu après rechargement.
    page.reload()
    expect(_cellule(page, "courses", "montant")).to_have_text("95")
    expect(_cellule(page, "courses", "libelle")).to_have_text("Courses d'avril")

    # Fiche de tâche : lecture seule, avec l'explication.
    tache = _cellule(page, "suivi", "montant")
    expect(tache).to_have_attribute("title", re.compile("se modifie depuis la fiche"))
    tache.dblclick()
    expect(tache.locator(".base-editeur")).to_have_count(0)

    # Nouvelle propriété : aucune écriture avant la première saisie.
    page.fill("[data-id=base-propriete] input[name=nom]", "categorie")
    page.select_option("[data-id=base-propriete] select[name=type]", "texte")
    page.click("[data-id=base-propriete] button[type=submit]")
    expect(page.locator("button.base-tri[data-col=categorie]")).to_have_count(1)
    assert "categorie" not in _texte(serveur, "loyer")
    _saisir(page, "loyer", "categorie", "logement")
    expect(_cellule(page, "loyer", "categorie")).to_have_text("logement")
    assert _texte(serveur, "loyer") == avant.replace("paye: true\n", "paye: true\ncategorie: logement\n")
    assert "categorie" not in _texte(serveur, "courses")

    # Nouvelle ligne : nom en kebab-case, colonnes de la vue vides ; elle apparaît aussitôt.
    page.fill("[data-id=base-nouvelle-ligne] input[name=nom]", "Frais Bancaires")
    page.click("[data-id=base-nouvelle-ligne] button[type=submit]")
    expect(lignes).to_have_count(4)
    neuve = _texte(serveur, "frais-bancaires")
    assert neuve.startswith("---\n") and "montant:\n" in neuve and "categorie:\n" in neuve
    _saisir(page, "frais-bancaires", "montant", "12")
    expect(_cellule(page, "frais-bancaires", "montant")).to_have_text("12")

    # Tri et filtre intacts après les éditions.
    page.locator("button.base-tri[data-col=montant]").click()
    expect(lignes.first.locator("th")).to_have_text("suivi")
    page.fill("input[data-f='libelle:contient']", "avril")
    expect(lignes).to_have_count(1)
    page.click("text=Effacer les filtres")
    expect(lignes).to_have_count(4)

    # Changée ailleurs depuis l'affichage : 409, rien d'écrasé, « Relire » montre la version courante.
    univers.ecrire(serveur.vault, f"{DOSSIER}/loyer.md", _texte(serveur, "loyer").replace("montant: 700", "montant: 710"))
    _saisir(page, "loyer", "montant", "999")
    expect(page.locator("#banniere")).to_contain_text("changé ailleurs")
    assert "montant: 710\n" in _texte(serveur, "loyer")
    page.click("[data-id=banniere-action]")
    expect(_cellule(page, "loyer", "montant")).to_have_text("710")

    # Le clic sur le nom de la note l'ouvre toujours.
    page.locator(f"tr.base-ligne[data-chemin='{DOSSIER}/courses.md'] th").click()
    expect(page.locator(".vue-note .d-titre")).to_have_text("Courses")
    # Le navigateur consigne le 409 attendu : seule erreur admise.
    assert all("409" in e for e in page.erreurs), page.erreurs
