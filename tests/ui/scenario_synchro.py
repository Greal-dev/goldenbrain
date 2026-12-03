"""INV-SYNCCFG-1, INV-SYNCCFG-2 : synchronisation de la configuration à 1366×690 — étape facultative de l'accueil
(adresse, « Vérifier l'accès »), puis écran « Consignes et skills » : brancher ce poste sur un dépôt nu local,
état, conflit créé par un autre poste, « Voir les deux », « Garder l'autre ». Poste factice (`ORCH_ACCUEIL_HOME`)."""

import shutil
import subprocess
import urllib.request

import pytest
from playwright.sync_api import expect

NOM = "skill-scenario-synchro"


def git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def depot(serveur, tmp_path):
    """Dépôt nu local et poste factice ; à la fin, le poste est débranché et son `.claude` retiré (serveur partagé)."""
    nu = tmp_path / "config.git"
    git("init", "--quiet", "--bare", "-b", "main", str(nu))
    claude = serveur.home / ".claude"
    (claude / "skills" / NOM).mkdir(parents=True)
    (claude / "CLAUDE.md").write_text("# Consignes du poste\n", encoding="utf-8")
    (claude / "skills" / NOM / "SKILL.md").write_text("Ici\n", encoding="utf-8")
    yield nu
    requete = urllib.request.Request(f"http://127.0.0.1:{serveur.port}/api/consignes/synchro/debrancher", data=b"{}",
                                     method="POST", headers={"X-Orchestrateur": "1", "Content-Type": "application/json"})
    urllib.request.urlopen(requete, timeout=60).read()
    shutil.rmtree(claude, ignore_errors=True)


def test_accueil_propose_la_synchro(page, serveur, depot):
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/#reglages/accueil")
    page.click('[data-id="relancer-accueil"]')
    etape = page.locator('[data-id="accueil-synchro"]')
    etape.locator("summary").click()
    etape.locator('[data-id="sy-depot"]').fill(str(depot))
    etape.locator('[data-id="sy-verifier"]').click()
    expect(etape.locator('[data-id="sy-acces"]')).to_have_attribute("data-acces", "vide")
    expect(etape.locator('[data-id="sy-brancher"]')).to_be_visible()
    assert not page.erreurs, page.erreurs


def test_brancher_conflit_et_choix(page, serveur, depot, tmp_path):
    page.set_viewport_size({"width": 1366, "height": 690})
    page.on("dialog", lambda d: d.accept())
    page.goto(page.url_serveur + "/#consignes")
    bloc = page.locator('[data-id="cs-synchro"]')
    bloc.locator("summary").click()
    bloc.locator('[data-id="sy-depot"]').fill(str(depot))
    bloc.locator('[data-id="sy-verifier"]').click()
    bloc.locator('[data-id="sy-brancher"]').click()
    expect(bloc.locator('[data-id="sy-etat"]')).to_have_attribute("data-etat", "a_jour")
    assert (serveur.home / ".claude" / "skills" / NOM).is_symlink()
    # Un autre poste modifie le même skill et l'envoie ; ce poste le modifie aussi : conflit, rien d'écrasé.
    autre = tmp_path / "autre"
    git("clone", "--quiet", str(depot), str(autre))
    (autre / "skills" / NOM / "SKILL.md").write_text("Autre\n", encoding="utf-8")
    git("-c", "user.name=Autre", "-c", "user.email=autre@example.org", "commit", "--quiet", "-am", "autre", cwd=autre)
    git("push", "--quiet", "origin", "HEAD:main", cwd=autre)
    (serveur.home / ".claude" / "skills" / NOM / "SKILL.md").write_text("Ici modifié\n", encoding="utf-8")
    bloc.locator('[data-id="sy-synchroniser"]').click()
    expect(bloc.locator('[data-id="sy-etat"]')).to_have_attribute("data-etat", "conflit")
    conflit = bloc.locator(f'[data-id="sy-conflit"][data-chemin="skills/{NOM}/SKILL.md"]')
    conflit.locator('[data-id="sy-voir"]').click()
    expect(conflit.locator('[data-id="sy-version-poste"]')).to_have_text("Ici modifié\n")
    expect(conflit.locator('[data-id="sy-version-autre"]')).to_have_text("Autre\n")
    assert (serveur.home / ".claude" / "skills" / NOM / "SKILL.md").read_text(encoding="utf-8") == "Ici modifié\n"
    conflit.locator('[data-id="sy-garder-autre"]').click()
    expect(bloc.locator('[data-id="sy-etat"]')).to_have_attribute("data-etat", "a_jour")
    assert (serveur.home / ".claude" / "skills" / NOM / "SKILL.md").read_text(encoding="utf-8") == "Autre\n"
    assert not page.erreurs, page.erreurs
