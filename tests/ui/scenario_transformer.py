"""INV-CONVERSION-1 : « Transformer en projet » (clic droit d'une tâche) et « Transformer en tâche » (menu « ＋ » et
en-tête d'un projet vide), à la fenêtre 1366×690 ; non offert à un projet qui a des enfants."""

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import _ECRITS, charger, ligne
from playwright.sync_api import expect

CAS = "Casquettes/C8-Conv"
ATELIER = f"{CAS}/Atelier-conv"


def _preparer(page, serveur):
    _ECRITS.append(serveur.vault / CAS)
    univers.ecrire(serveur.vault, f"{ATELIER}/contexte.md", "---\ntype: contexte\ncasquette: C8\nnom: Atelier conv\n---\n")
    univers.ecrire(serveur.vault, f"{ATELIER}/taches/conv-mere.md", univers.tache("Mère conv"))
    univers.ecrire(serveur.vault, f"{ATELIER}/taches/conv-fille.md", univers.tache("Fille conv", extra="parent: conv-mere\n"))
    univers.ecrire(serveur.vault, f"{ATELIER}/Vide-conv/contexte.md",
                   "---\ntype: contexte\ncasquette: C8\nnom: Vide conv\n---\n\n# Vide conv\n\nPérimètre vide.\n")
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})


def _confirmer(page, fin):
    with page.expect_response(lambda r: r.url.endswith(fin) and r.request.method == "POST") as rep:
        page.click("dialog[open] .primaire")
    assert rep.value.status == 200, rep.value.text()
    return rep.value.json()


def test_tache_en_projet_par_clic_droit(page, serveur):
    _preparer(page, serveur)
    ligne(page, "Mère conv").locator(".titre").click(button="right", position={"x": 4, "y": 4})
    page.locator(".menu-depot [data-ajout=en_projet]").click()
    res = _confirmer(page, "/en-projet")
    assert res["conteneur"] == f"{ATELIER}/Mere-conv"
    expect(page.locator("#arbre .ligne.t-conteneur .titre", has_text="Mère conv")).to_be_visible(timeout=10000)
    expect(page.locator(".casc-titre")).to_have_text("Mère conv")
    expect(page.locator(".casc-corps .c-t", has_text="Fille conv")).to_be_visible()
    assert (serveur.vault / ATELIER / "Mere-conv/taches/conv-mere.md").is_file()
    assert not page.erreurs, page.erreurs


def test_projet_vide_en_tache_par_l_entete(page, serveur):
    _preparer(page, serveur)
    ligne(page, "Vide conv").hover()
    ligne(page, "Vide conv").locator("[data-act=ajout]").click()
    expect(page.locator(".menu-depot [data-ajout=en_tache]")).to_be_visible()
    page.keyboard.press("Escape")
    ligne(page, "Vide conv").locator(".titre").click(position={"x": 4, "y": 4})
    page.locator(".casc-outils [data-id=en-tache]").click()
    res = _confirmer(page, "/conteneurs/en-tache")
    assert res["tache"]["titre"] == "Vide conv" and res["tache"]["conteneur"] == ATELIER
    expect(page.locator("#arbre .ligne.t-conteneur .titre", has_text="Vide conv")).to_have_count(0, timeout=10000)
    assert not (serveur.vault / ATELIER / "Vide-conv").exists()
    assert not page.erreurs, page.erreurs


def test_non_offert_a_un_projet_qui_a_des_enfants(page, serveur):
    _preparer(page, serveur)
    ligne(page, "Atelier conv").locator(".titre").click(position={"x": 4, "y": 4})
    expect(page.locator(".casc-outils [data-ajout=tache]")).to_be_visible()
    expect(page.locator(".casc-outils [data-id=en-tache]")).to_be_hidden()
    ligne(page, "Atelier conv").locator(".titre").click(button="right", position={"x": 4, "y": 4})
    expect(page.locator(".menu-depot [data-ajout=projet]")).to_be_visible()
    assert page.locator(".menu-depot [data-ajout=en_tache]").count() == 0
    assert not page.erreurs, page.erreurs
