"""Premiers pas et modèles de tâches (INV-PREMIERS-PAS-1, INV-MODELES-1) : la liste des assistants IA dit
comment installer celui qui manque, la démonstration crée une tâche qui aboutit, un modèle pré-remplit
« Nouvelle tâche » sans rien créer.
Captures dans `GB_CAPTURES` si posé (fiche de la tâche), sinon dans le dossier temporaire du test.
"""

import os
import time
from pathlib import Path

import pytest
from playwright.sync_api import expect


def fichiers(racine):
    return {p.relative_to(racine).as_posix() for p in racine.rglob("*") if p.is_file()}


@pytest.fixture(autouse=True)
def rendre_le_serveur(serveur):
    """Le serveur est partagé : le scénario retire la tâche de démonstration et l'état des premiers pas."""
    avant = fichiers(serveur.vault)
    yield
    for f in fichiers(serveur.vault) - avant:
        (serveur.vault / f).unlink()
    (serveur.dossier / "donnees" / "etat" / "premiers-pas.json").unlink(missing_ok=True)


@pytest.fixture
def captures(tmp_path):
    return Path(os.environ.get("GB_CAPTURES") or tmp_path)


def test_premiers_pas_puis_demonstration(page, serveur, captures):
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(page.url_serveur + "/#reglages/premiers-pas")
    page.click('[data-id="revoir-premiers-pas"]')
    page.wait_for_selector('[data-id="pp-liste"]')
    # Claude Code absent du poste factice : commande à copier et page officielle ; « faux » est prêt.
    claude = page.locator('[data-id="pp-claude"]')
    expect(claude).to_have_attribute("data-etat", "absent")
    claude.locator("summary").click()
    assert page.locator('[data-id="pp-commande-claude"]').inner_text().strip()
    assert page.locator('[data-id="pp-lien-claude"]').get_attribute("href").startswith("https://")
    expect(page.locator('[data-id="pp-faux"]')).to_have_attribute("data-etat", "pret")
    page.screenshot(path=str(captures / "premiers-pas-1-assistants.png"))
    page.click('[data-id="pp-continuer"]')
    expect(page.locator('[data-id="pp-choix"]')).to_have_value("faux")
    page.screenshot(path=str(captures / "premiers-pas-2-demonstration.png"))
    with page.expect_response(lambda r: r.url.endswith("/api/taches") and r.request.method == "POST") as rep:
        page.click('[data-id="pp-lancer"]')
    assert rep.value.status == 201
    ident = rep.value.json()["id"]
    expect(page.locator('[data-id="premiers-pas"]')).to_have_count(0)
    expect(page.locator(".d-titre")).to_have_text("Faire connaissance avec mon assistant IA")
    fin = time.time() + 20
    while time.time() < fin:  # la démonstration aboutit : fiche rendue, tâche terminée
        t = page.evaluate(f"fetch('/api/taches/{ident}').then(r => r.json())")
        if t.get("statut") in ("fait", "terminee"):
            break
        time.sleep(0.3)
    assert t.get("statut") in ("fait", "terminee"), t
    page.screenshot(path=str(captures / "premiers-pas-3-tache.png"))
    etat = page.evaluate("fetch('/api/accueil/premiers-pas').then(r => r.json())")
    assert etat == {"propose": False, "etat": "fait"}
    assert not page.erreurs, page.erreurs


def test_modele_pre_remplit_nouvelle_tache(page, serveur, captures):
    page.set_viewport_size({"width": 1280, "height": 900})
    page.goto(page.url_serveur + "/")
    avant = fichiers(serveur.vault)
    page.wait_for_selector(".ligne")  # interface prête (dictionnaire chargé, boutons branchés)
    page.click("#btn-nouvelle")
    page.wait_for_selector('[data-id="modeles"]')
    page.click('[data-id="modele-creer-un-petit-site"]')
    expect(page.locator("input[name=titre]")).to_have_value("Créer un petit site")
    assert "[à compléter" in page.locator("[name=description]").input_value()
    expect(page.locator('[data-id="modele-creer-un-petit-site"]')).to_have_class("modele choisi")
    page.screenshot(path=str(captures / "modeles-nouvelle-tache.png"))
    assert fichiers(serveur.vault) == avant  # un modèle ne crée rien : la création reste le geste de l'utilisateur
    assert not page.erreurs, page.erreurs


def test_reflexes_de_l_agent_accepter_puis_retirer(page, serveur, captures):
    # INV-REFLEXES-1 : aperçu, puis écriture au seul clic ; le reste du fichier est rendu tel quel.
    (serveur.home / ".claude").mkdir()
    consignes = serveur.home / ".claude" / "CLAUDE.md"
    consignes.write_text("# Mes consignes\n", encoding="utf-8")
    page.on("dialog", lambda d: d.accept())
    page.goto(page.url_serveur + "/#reglages/reflexes")
    ligne = page.locator('[data-id="rf-claude"]')
    expect(ligne).to_have_attribute("data-etat", "absent")
    ligne.locator("summary").click()
    expect(page.locator('[data-id="rf-apercu-claude"]')).to_contain_text("+<!-- goldenbrain:reflexes debut")
    assert "goldenbrain" not in consignes.read_text(encoding="utf-8")
    page.screenshot(path=str(captures / "reflexes-apercu.png"))
    page.click('[data-id="rf-accepter-claude"]')
    expect(page.locator('[data-id="rf-claude"]')).to_have_attribute("data-etat", "a_jour")
    assert consignes.read_text(encoding="utf-8").startswith("# Mes consignes\n\n<!-- goldenbrain:reflexes debut")
    page.click('[data-id="rf-retirer-claude"]')
    expect(page.locator('[data-id="rf-claude"]')).to_have_attribute("data-etat", "absent")
    assert consignes.read_text(encoding="utf-8") == "# Mes consignes\n"


def test_sans_assistant_opencode_propose_sans_modele_preselectionne(page, serveur, captures):
    """INV-OPENCODE-1 : télécharger puis choisir ; réponses du serveur simulées (ni réseau ni binaire)."""
    etat = {"disponible": True, "version": "2.4.5", "systeme": "", "gere": "", "modele": "", "connexion": "opencode auth login",
            "telechargement": {"etat": "repos", "recu": 0, "total": 0, "motif": ""}, "releve": "2026-12-05",
            "liens": {k: f"https://opencode.ai/{k}" for k in ("modeles", "cgu", "confidentialite")}}
    envois = []

    def repondre(route):
        chemin = route.request.url.split("/premiers-pas/", 1)[1]
        if chemin == "assistants":
            absent = {"id": "opencode", "libelle": "OpenCode", "installe": False, "pilotable": False, "attend": [],
                      "commande": "", "instructions": "", "lien": "", "connexion": "", "aide_connexion": ""}
            return route.fulfill(json={"assistants": [absent], "defaut": "claude"})
        if chemin == "opencode/telecharger":
            etat.update(gere="/gb/opencode")
        elif chemin == "opencode/modeles":
            return route.fulfill(json={"modeles": [{"id": "opencode/big-pickle", "mention": "entrainement"},
                                                   {"id": "opencode/hy4-flash-free", "mention": "sans_conservation"}]})
        elif chemin == "opencode/choisir":
            envois.append(route.request.post_data_json)
            etat.update(modele=envois[-1]["modele"])
        return route.fulfill(json=etat)

    page.route("**/api/accueil/premiers-pas/assistants", repondre)
    page.route("**/api/accueil/premiers-pas/opencode**", repondre)
    page.set_viewport_size({"width": 1280, "height": 1000})
    page.goto(page.url_serveur + "/#reglages/premiers-pas")
    page.click('[data-id="revoir-premiers-pas"]')
    expect(page.locator('[data-id="pp-oc"]')).to_be_visible()
    expect(page.locator('[data-id="pp-opencode"]')).to_have_count(1)  # la ligne de la liste, pas le bloc d'offre
    page.click('[data-id="pp-oc-telecharger"]')
    expect(page.locator('[data-id="pp-oc-donnees"]')).to_be_visible()
    expect(page.locator('[data-id="pp-oc-modeles"] input')).to_have_count(2)
    expect(page.locator('[data-id="pp-oc-modeles"] input:checked')).to_have_count(0)
    choisir = page.locator('[data-id="pp-oc-choisir"]')
    expect(choisir).to_be_disabled()
    page.check('[data-id="pp-oc-accepte"]')
    expect(choisir).to_be_disabled()  # accepter ne choisit pas le modèle
    page.check('input[value="opencode/hy4-flash-free"]')
    page.screenshot(path=str(captures / "premiers-pas-4-opencode.png"))
    choisir.click()
    expect(page.locator('[data-id="pp-oc-choisi"]')).to_contain_text("opencode/hy4-flash-free")
    assert envois == [{"modele": "opencode/hy4-flash-free", "accepte": True}]
    assert not page.erreurs, page.erreurs
