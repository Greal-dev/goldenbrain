"""INV-CONN-1, INV-CONN-2, INV-CONN-3, INV-CONN-5 : écran « Connecteurs » et choix par tâche — inventaire sans secret, essai, repère de poids, case cochée
écrite dans la fiche puis retirée, avertissement quand l'assistant ne fournit pas un connecteur choisi ; connecteur déclaré dans
GoldenBrain (aperçu relu, secret au coffre jamais réaffiché, choix par tâche, retrait) ; « Lister les outils » d'un serveur
stdio (noms seuls, en texte, jamais en HTML) ; alerte de combinaison (contenu externe, prudence libre, envoi possible) lue et
confirmée avant d'activer, refus sans rien écrire.
Vault temporaire, poste factice (`ORCH_ACCUEIL_HOME`) ; les « assistants » désignent l'interpréteur Python : rien
d'autre n'est jamais lancé."""

import json
import shutil
import sys
from pathlib import Path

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
        univers.ecrire(s.vault, f"{FICHE}/cx-alerte.md", univers.tache("Combinaison à confirmer", extra="harnais: claude\n"))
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
    # INV-CONN-4 : Codex n'a pas de demande d'accord ; ce qu'il déclare lui-même part sans feu vert
    expect(codex.locator('[data-id="cx-sans-accord"]')).to_contain_text("alpha")
    expect(codex.locator('[data-id="cx-ecriture-non-proposee"]')).to_be_visible()
    expect(claude.locator('[data-id="cx-ecriture-non-proposee"]')).to_have_count(0)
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
    page.once("dialog", lambda d: d.accept())  # « navigateur » lit le web et n'est pas gardé : l'alerte est confirmée (INV-CONN-5)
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


def test_combinaison_a_risque_confirmee_avant_d_activer(poste, srv):
    page = poste
    fiche = srv.vault / FICHE / "cx-alerte.md"
    charger(page)
    ligne(page, "Combinaison à confirmer").click()
    page.click('[data-id="cx-resume"]')
    page.wait_for_load_state("networkidle")  # l'ouverture relit les réglages et repeint : ne pas cliquer pendant
    case = page.locator('[data-id="cx-case"][data-nom="navigateur"]')
    messages = []
    page.once("dialog", lambda d: (messages.append(d.message), d.dismiss()))
    with page.expect_event("dialog"):
        case.click()  # refusée : rien n'est écrit, la case revient
    expect(case).not_to_be_checked()
    assert len(messages) == 1
    assert "Combinaison à risque" in messages[0] and "navigateur" in messages[0] and "Activer quand même ?" in messages[0]
    assert "pas couverte par la demande d'accord" in messages[0]  # un connecteur de l'assistant n'a pas de garde
    assert not [x for x in SECRETS if x in messages[0]]
    assert "connecteurs:" not in fiche.read_text(encoding="utf-8")
    expect(page.locator('[data-id="cx-combinaison"]')).to_have_count(0)
    page.once("dialog", lambda d: d.accept())
    case.click()  # confirmée : écrite, et la fiche le redit tant que le choix tient
    expect(page.locator('[data-id="cx-combinaison"]')).to_contain_text("Combinaison à risque")  # signal posté après l'écriture
    expect(case).to_be_checked()
    assert "navigateur" in fiche.read_text(encoding="utf-8")
    case.click()  # retirer ne demande rien
    expect(page.locator('[data-id="cx-combinaison"]')).to_have_count(0)  # repeint après l'écriture
    expect(case).not_to_be_checked()
    assert "connecteurs:" not in fiche.read_text(encoding="utf-8")
    sans_secret(page)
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


# INV-CONN-2 : connecteur déclaré dans GoldenBrain, secret saisi une fois, jamais réaffiché.
JETON = "jeton-FACTICE-ui-9137"
JETON_NEUF = "jeton-FACTICE-lot2b-ui-4410"


def ouvrir_ecran(page) -> None:
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne")
    if page.locator("#btn-menu").is_visible():
        page.click("#btn-menu")
    page.click("#btn-connecteurs")


def sans_jeton(page, srv) -> None:
    """Ni la page, ni les réponses de l'API, ni le registre ne portent la valeur saisie."""
    assert JETON not in page.content()
    for route in ("/api/connecteurs", "/api/connecteurs/declares"):
        assert JETON not in page.request.get(srv.url + route).text()
    assert JETON not in (srv.dossier / "etat" / "connecteurs.toml").read_text(encoding="utf-8")


def test_declarer_un_connecteur_secret_au_coffre(poste, srv):
    page = poste
    registre = srv.dossier / "etat" / "connecteurs.toml"
    ouvrir_ecran(page)
    apercus = []  # ce qui part vers l'aperçu : jamais la valeur du secret, qu'il n'utilise pas
    page.on("request", lambda r: apercus.append(r.post_data or "") if r.url.endswith("/api/connecteurs/apercu") else None)
    expect(page.locator('[data-id="cx-aucun"]')).to_be_visible()
    expect(page.locator('[data-id="cx-sans-filtre"]')).to_contain_text("Aucun filtrage des outils d'écriture ou d'envoi")
    page.click('[data-id="cx-ajouter"]')
    page.fill('[data-id="cx-f-nom"]', "mon-outil")
    page.fill('[data-id="cx-f-commande"]', sys.executable)
    page.fill('[data-id="cx-f-arguments"]', "-V")
    page.click('[data-id="cx-f-ajouter-cle"]')  # un nouveau connecteur n'a aucune ligne de clé d'accès tant qu'on n'en ajoute pas
    page.fill('[data-id="cx-f-cle"]', "API_TOKEN")
    page.fill('[data-id="cx-f-valeur"]', JETON)
    expect(page.locator('[data-id="cx-f-enregistrer"]')).to_have_count(0)  # pas d'enregistrement avant l'aperçu
    page.click('[data-id="cx-f-voir"]')
    expect(page.locator('[data-id="cx-apercu"]')).to_contain_text("API_TOKEN")
    expect(page.locator('[data-id="cx-f-enregistrer"]')).to_be_disabled()
    page.fill('[data-id="cx-f-arguments"]', "-V\n-I")  # toute retouche annule l'aperçu relu
    expect(page.locator('[data-id="cx-apercu"]')).to_have_count(0)
    page.click('[data-id="cx-f-voir"]')
    expect(page.locator('[data-id="cx-apercu"]')).to_contain_text("-V -I")
    page.check('[data-id="cx-f-confirmer"]')
    expect(page.locator('[data-id="cx-f-enregistrer"]')).to_be_enabled()
    page.click('[data-id="cx-f-enregistrer"]')
    fiche = page.locator('[data-id="cx-declare"][data-nom="mon-outil"]')
    expect(fiche).to_be_visible()
    expect(fiche.locator('[data-id="cx-secret"]')).to_contain_text("API_TOKEN : au coffre")
    expect(fiche.locator('[data-id="cx-pret"]')).to_have_text("prêt")
    expect(page.locator('[data-id="cx-assistant"][data-nom="claude"] [data-id="cx-ligne"][data-nom="mon-outil"]')).to_contain_text("déclaré dans GoldenBrain")
    assert (srv.dossier / "etat" / "connecteurs-secrets" / "mon-outil.API_TOKEN").is_file()
    assert len(apercus) == 2 and not any(JETON in c for c in apercus)
    sans_jeton(page, srv)

    fiche.locator('[data-id="cx-modifier"]').click()  # la valeur au coffre ne revient jamais dans le formulaire
    expect(page.locator('[data-id="cx-f-nom"]')).to_be_disabled()
    expect(page.locator('[data-id="cx-f-valeur"]')).to_have_attribute("placeholder", "Déjà au coffre : laisser vide pour la garder")
    assert page.input_value('[data-id="cx-f-valeur"]') == ""
    expect(page.locator('[data-id="cx-f-ressaisir"]')).to_be_visible()  # lot 2b : la règle est dite avant l'erreur
    coffre = srv.dossier / "etat" / "connecteurs-secrets" / "mon-outil.API_TOKEN"
    page.fill('[data-id="cx-f-arguments"]', "-V\n-I\n-S")  # destination changée, clé laissée vide : refusé, lu dans le formulaire
    page.click('[data-id="cx-f-voir"]')
    page.check('[data-id="cx-f-confirmer"]')
    page.click('[data-id="cx-f-enregistrer"]')
    expect(page.locator('[data-id="cx-f-erreur"]')).to_contain_text("ressaisissez")
    page.erreurs[:] = [e for e in page.erreurs if "400" not in e]
    assert "-S" not in registre.read_text(encoding="utf-8") and coffre.read_text(encoding="utf-8") == JETON
    page.fill('[data-id="cx-f-valeur"]', JETON_NEUF)  # la clé ressaisie : l'enregistrement passe
    page.click('[data-id="cx-f-voir"]')
    page.check('[data-id="cx-f-confirmer"]')
    page.click('[data-id="cx-f-enregistrer"]')
    expect(page.locator('[data-id="cx-f-nom"]')).to_have_count(0)
    assert "-S" in registre.read_text(encoding="utf-8") and coffre.read_text(encoding="utf-8") == JETON_NEUF
    assert JETON_NEUF not in page.content() and JETON_NEUF not in registre.read_text(encoding="utf-8")
    assert not list(coffre.parent.glob("*.neuf")) and not list(coffre.parent.glob("*.tmp"))
    page.click('[data-id="cx-declare"][data-nom="mon-outil"] [data-id="cx-modifier"]')  # re-sauvegarde à destination inchangée : vide = gardé
    page.click('[data-id="cx-f-voir"]')
    page.check('[data-id="cx-f-confirmer"]')
    page.click('[data-id="cx-f-enregistrer"]')
    expect(page.locator('[data-id="cx-f-nom"]')).to_have_count(0)
    assert coffre.read_text(encoding="utf-8") == JETON_NEUF
    page.click('[data-id="cx-declare"][data-nom="mon-outil"] [data-id="cx-modifier"]')
    page.click('[data-id="cx-f-annuler"]')

    page.click('[data-id="cx-ajouter"]')  # une saisie refusée se lit dans le formulaire, rien ne s'enregistre
    page.fill('[data-id="cx-f-nom"]', "Mauvais Nom")
    page.fill('[data-id="cx-f-commande"]', sys.executable)
    page.click('[data-id="cx-f-voir"]')
    expect(page.locator('[data-id="cx-f-erreur"]')).to_contain_text("Nom de connecteur non valable")
    page.erreurs[:] = [e for e in page.erreurs if "400" not in e]  # le refus 400 attendu se lit aussi dans la console du navigateur
    expect(page.locator('[data-id="cx-f-enregistrer"]')).to_have_count(0)
    page.click('[data-id="cx-f-annuler"]')
    assert "Mauvais" not in registre.read_text(encoding="utf-8")
    assert not page.erreurs, page.erreurs


def test_connecteur_declare_choisi_par_tache_puis_retire(poste, srv):
    page = poste
    fiche_tache = srv.vault / FICHE / "cx-choisir.md"
    secret = srv.dossier / "etat" / "connecteurs-secrets" / "mon-outil.API_TOKEN"
    charger(page)
    ligne(page, "Choisir des connecteurs").click()
    page.click('[data-id="cx-resume"]')
    page.check('[data-id="cx-case"][data-nom="mon-outil"]')
    expect(page.locator('[data-id="cx-nombre"]')).to_have_text("1 connecteur")
    assert "mon-outil" in fiche_tache.read_text(encoding="utf-8")
    sans_jeton(page, srv)
    page.uncheck('[data-id="cx-case"][data-nom="mon-outil"]')
    expect(page.locator('[data-id="cx-nombre"]')).to_have_text("0 connecteur")
    assert "connecteurs:" not in fiche_tache.read_text(encoding="utf-8")

    secret.unlink()  # secret disparu du coffre : le connecteur n'est plus fourni, et l'écran le dit
    ouvrir_ecran(page)
    expect(page.locator('[data-id="cx-declare"][data-nom="mon-outil"] [data-id="cx-pret"]')).to_have_text("clé d'accès manquante")
    expect(page.locator('[data-id="cx-declare"][data-nom="mon-outil"] [data-id="cx-secret"]')).to_contain_text("à saisir")

    page.once("dialog", lambda d: d.accept())  # retirer demande confirmation
    page.click('[data-id="cx-declare"][data-nom="mon-outil"] [data-id="cx-retirer"]')
    expect(page.locator('[data-id="cx-aucun"]')).to_be_visible()
    assert "mon-outil" not in (srv.dossier / "etat" / "connecteurs.toml").read_text(encoding="utf-8")
    assert not secret.exists()
    assert not page.erreurs, page.erreurs


SERVEUR_FAUX = Path(__file__).resolve().parents[1] / "faux_serveur_mcp.py"
EN_TETE = {"X-Orchestrateur": "1"}


def declarer_par_api(page, srv, corps: dict) -> None:
    """Déclare un connecteur comme le fait l'écran : aperçu relu, puis enregistrement confirmé."""
    apercu = page.request.post(srv.url + "/api/connecteurs/apercu", data=corps, headers=EN_TETE).json()["apercu"]
    r = page.request.post(srv.url + "/api/connecteurs/declares", data={**corps, "confirmation": apercu}, headers=EN_TETE)
    assert r.ok, r.text()


def test_lister_les_outils_noms_en_texte_seulement(poste, srv):
    page = poste
    trace = srv.dossier / "trace-sonde"
    trace.mkdir(exist_ok=True)
    noms = ("sonde-hostile", "sonde-erreur", "sonde-en-ligne")
    for nom, mode in (("sonde-hostile", "hostiles"), ("sonde-erreur", "erreur")):
        declarer_par_api(page, srv, {"nom": nom, "transport": "stdio", "commande": sys.executable,
                                     "arguments": [str(SERVEUR_FAUX), mode, str(trace)], "secrets": []})
    declarer_par_api(page, srv, {"nom": "sonde-en-ligne", "transport": "http", "url": "https://exemple.invalid/mcp", "secrets": []})
    try:
        ouvrir_ecran(page)
        hostile = page.locator('[data-id="cx-declare"][data-nom="sonde-hostile"]')
        hostile.locator('[data-id="cx-outils-lister"]').click()
        expect(hostile.locator('[data-id="cx-outil-nom"]')).to_have_text(["ok_outil", "b.c:d-e"])
        expect(hostile.locator('[data-id="cx-outil-classe"]')).to_have_count(2)  # classement posé à l'écran
        expect(hostile.locator('[data-id="cx-outils-ecartes"]')).to_contain_text("7 nom(s) écarté(s)")
        assert page.locator("img[src='x']").count() == 0 and "onerror" not in page.content()  # un nom piégé n'est jamais rendu
        assert "SENTINELLE" not in page.content()
        erreur = page.locator('[data-id="cx-declare"][data-nom="sonde-erreur"]')
        erreur.locator('[data-id="cx-outils-lister"]').click()
        expect(erreur.locator('[data-id="cx-outils-erreur"]')).to_contain_text("Réponse invalide")
        assert "SENTINELLE" not in page.content() and "token=abc" not in page.content()
        expect(page.locator('[data-id="cx-declare"][data-nom="sonde-en-ligne"] [data-id="cx-outils-lister"]')).to_have_count(0)  # http : pas de sonde
        assert not page.erreurs, page.erreurs
    finally:
        for nom in noms:
            page.request.delete(srv.url + f"/api/connecteurs/declares/{nom}", headers=EN_TETE)
