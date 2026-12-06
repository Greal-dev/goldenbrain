"""INV-CONN-1 : écran « Connecteurs » et choix par tâche — inventaire sans secret, essai, repère de poids, case cochée
écrite dans la fiche puis retirée, avertissement quand l'assistant ne fournit pas un connecteur choisi.
Vault temporaire, poste factice (`ORCH_ACCUEIL_HOME`) ; les « assistants » désignent l'interpréteur Python : rien
d'autre n'est jamais lancé."""

import json
import shutil
import sys

import pytest
from playwright.sync_api import expect

import univers
from aides_arbre import charger, ligne
from conftest import demarrer

SECRETS = ("sk-faux-argument-0001", "faux-secret-env-0002")
REGLAGES = "".join(f'\n[harnais.{nom}]\ncommande = "{sys.executable.replace(chr(92), "/")}"\n' for nom in ("claude", "codex"))
FICHE = "Projets/C1-Connect/taches"


@pytest.fixture(scope="module")
def srv(tmp_path_factory):
    for s in demarrer(tmp_path_factory.mktemp("connecteurs"), REGLAGES):
        (s.home / ".claude.json").write_text(json.dumps({"mcpServers": {
            "navigateur": {"command": sys.executable, "args": ["@playwright/mcp", "--api-key", SECRETS[0]],
                           "env": {"CLE": SECRETS[1]}},
            "agenda": {"command": "/introuvable/agenda"}}}), encoding="utf-8")
        (s.home / ".codex").mkdir()
        (s.home / ".codex" / "config.toml").write_text('[mcp_servers.alpha]\ncommand = "true"\n', encoding="utf-8")
        univers.ecrire(s.vault, "Projets/C1-Connect/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Connect\n---\n")
        univers.ecrire(s.vault, f"{FICHE}/cx-choisir.md", univers.tache("Choisir des connecteurs", extra="harnais: claude\n"))
        univers.ecrire(s.vault, f"{FICHE}/cx-manque.md",
                       univers.tache("Connecteur non fourni", extra="harnais: codex\nconnecteurs: [navigateur]\n"))
        yield s
        shutil.rmtree(s.home, ignore_errors=True)


@pytest.fixture
def poste(navigateur, srv):
    ctx = navigateur.new_context(viewport={"width": 1366, "height": 768}, locale="fr-FR")
    ctx.add_init_script("try{localStorage.setItem('gb.detail-ouvert','1');localStorage.setItem('gb.disposition','{\"tout\":true}')}catch(e){}")
    p = ctx.new_page()
    p.erreurs = []
    p.on("console", lambda m: p.erreurs.append(m.text) if m.type in ("error", "warning") else None)
    p.on("pageerror", lambda e: p.erreurs.append(str(e)))
    p.url_serveur = srv.url
    yield p
    ctx.close()


def sans_secret(page) -> None:
    contenu = page.content()
    assert not [s for s in SECRETS if s in contenu]


def test_ecran_inventaire_et_essai(poste):
    page = poste
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne")
    if page.locator("#btn-menu").is_visible():  # barre repliée : l'entrée vit dans « Menu »
        page.click("#btn-menu")
    page.click("#btn-connecteurs")
    claude = page.locator('[data-id="cx-assistant"][data-nom="claude"]')
    expect(claude.locator('[data-id="cx-installe"]')).to_have_text("installé")
    expect(claude.locator('[data-id="cx-defaut"]')).to_contain_text("aucun connecteur réglable n'est accordé")
    navigateur = claude.locator('[data-id="cx-ligne"][data-nom="navigateur"]')
    expect(navigateur.locator('[data-id="cx-lourd"]')).to_have_text("≈ 200 Mo")
    expect(navigateur).to_contain_text("Réglages privés : 1, jamais affichés")
    navigateur.locator('[data-id="cx-tester"]').click()
    expect(navigateur.locator('[data-id="cx-essai"]')).to_contain_text("✓")
    agenda = claude.locator('[data-id="cx-ligne"][data-nom="agenda"]')
    agenda.locator('[data-id="cx-tester"]').click()
    expect(agenda.locator('[data-id="cx-essai"]')).to_contain_text("✗")
    codex = page.locator('[data-id="cx-assistant"][data-nom="codex"]')
    expect(codex.locator('[data-id="cx-ligne"][data-nom="alpha"]')).to_be_visible()
    expect(codex.locator('[data-id="cx-defaut"]')).to_contain_text("tous les connecteurs ci-dessous")
    sans_secret(page)
    page.reload()  # l'adresse #connecteurs ramène à l'écran
    expect(page.locator('[data-id="cx-assistant"][data-nom="claude"]')).to_be_visible()
    assert not page.erreurs, page.erreurs


def test_choix_par_tache_ecrit_dans_la_fiche_puis_retire(poste, srv):
    page = poste
    fiche = srv.vault / FICHE / "cx-choisir.md"
    charger(page)
    ligne(page, "Choisir des connecteurs").click()
    expect(page.locator('[data-id="cx-nombre"]')).to_have_text("0 connecteur")
    page.click('[data-id="cx-resume"]')
    expect(page.locator('[data-id="cx-explication"]')).to_contain_text("Aucun connecteur accordé")
    page.check('[data-id="cx-case"][data-nom="navigateur"]')
    expect(page.locator('[data-id="cx-nombre"]')).to_have_text("1 connecteur")
    expect(page.locator('[data-id="cx-resume"] [data-id="cx-lourd"]')).to_be_visible()
    expect(page.locator('[data-id="cx-case"][data-nom="navigateur"]')).to_be_checked()  # le repli est resté ouvert
    assert "- navigateur" in fiche.read_text(encoding="utf-8") or "[navigateur]" in fiche.read_text(encoding="utf-8")
    sans_secret(page)
    page.uncheck('[data-id="cx-case"][data-nom="navigateur"]')
    expect(page.locator('[data-id="cx-nombre"]')).to_have_text("0 connecteur")
    assert "connecteurs:" not in fiche.read_text(encoding="utf-8")
    page.click('[data-id="cx-voir"]')
    expect(page.locator('[data-id="connecteurs"]')).to_be_visible()
    assert not page.erreurs, page.erreurs


def test_connecteur_non_fourni_signale(poste):
    page = poste
    charger(page)
    ligne(page, "Connecteur non fourni").click()
    expect(page.locator('[data-id="cx-manque"]')).to_be_visible()
    page.click('[data-id="cx-resume"]')
    expect(page.locator('[data-id="cx-avertissement"]')).to_contain_text("Codex ne fournira pas : navigateur")
    expect(page.locator('[data-id="cx-case"][data-nom="navigateur"]')).to_be_checked()
    assert not page.erreurs, page.erreurs
