"""Étiquette « Récent » (INV-RECENT-1) : la tâche créée entre dans la pastille et la vue, « Non prioritaire » l'en sort."""

from playwright.sync_api import expect

from aides_arbre import _ECRITS, nettoyer_vault  # noqa: F401  (fixture autouse)
from tests.ui import univers

CREER = ("fetch('/api/taches',{method:'POST',headers:{'X-Orchestrateur':'1','Content-Type':'application/json'},"
         "body:JSON.stringify({titre:'Suivi récent interface',conteneur:'Projets/C2-Beta'})}).then(r => r.json())")


def test_vue_en_liste_ordonnee_avec_statuts_sans_routine(page, serveur):
    """INV-RECENT-2 à 1366×690 : lignes comme un projet, plus récent en haut, état en clair, aucune routine, clic = ouvrir la tâche."""
    marque = "etiquettes: [recent]\ncreated: 2027-01-{}\n"
    _ECRITS.append(serveur.vault / "Projets" / "C2-Rl")  # projet à part : rien ne reste pour les autres scénarios
    univers.ecrire(serveur.vault, "Projets/C2-Rl/contexte.md", "---\ntype: contexte\ncasquette: C2-Patrimoine\nnom: Rl\n---\n")
    univers.ecrire(serveur.vault, "Projets/C2-Rl/taches/rl-vieille.md", univers.tache("Liste vieille", extra=marque.format("01")))
    univers.ecrire(serveur.vault, "Projets/C2-Rl/taches/rl-attente.md", univers.tache("Liste attente", statut="retour-humain", extra=marque.format("20")))
    univers.ecrire(serveur.vault, "Projets/C2-Rl/taches/rl-routine.md", univers.tache("Liste routine", extra=marque.format("28") + "nature: routine\n"))
    univers.ecrire(serveur.vault, "Projets/C2-Rl/taches/rl-close.md", univers.tache("Liste close", statut="fait", extra=marque.format("29")))
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/")
    expect(page.locator("#n-recent")).not_to_have_text("0")  # le bandeau est branché : le clic ne se perd pas
    page.click("#btn-recent")
    page.wait_for_selector('[data-id="etiq-ligne"][data-tache="rl-attente"]')
    ids = page.locator('[data-id="etiq-ligne"]').evaluate_all("els => els.map(e => e.dataset.tache)")
    assert [i for i in ids if i.startswith("rl-")] == ["rl-attente", "rl-vieille"]  # récent en haut ; routine et close (sans message humain récent) absentes
    ligne = page.locator('[data-id="etiq-ligne"][data-tache="rl-attente"]')
    expect(ligne).to_contain_text("Attend votre réponse")
    expect(page.locator('[data-id="etiq-ligne"][data-tache="rl-vieille"]')).to_contain_text("Non commencée")
    assert page.locator('[data-id="etiq-routine"]').count() == 0
    ligne.locator('[data-id="etiq-titre"]').click()
    page.wait_for_url("**/#t=rl-attente*")
    assert not page.erreurs, page.erreurs


def test_pastille_vue_et_non_prioritaire(page, serveur):
    univers.ecrire(serveur.vault, "Projets/C2-Beta/taches/rec-ancienne.md", univers.tache("Ancienne sans étiquette"))
    page.goto(page.url_serveur + "/")
    ident = page.evaluate(CREER)["id"]
    page.reload()
    expect(page.locator("#n-recent")).not_to_have_text("0")  # pastille du bandeau
    page.click("#btn-recent")
    ligne = f'[data-id="etiq-ligne"][data-tache="{ident}"]'
    page.wait_for_selector(ligne)
    assert page.locator('[data-id="etiq-ligne"]', has_text="Ancienne sans étiquette").count() == 0
    page.goto(page.url_serveur + f"/#t={ident}")
    page.reload()
    page.wait_for_selector('[data-id="details-bascule"]')
    if not page.locator('[data-id="details"]').is_visible():
        page.click('[data-id="details-bascule"]')
    with page.expect_response(lambda r: r.url.endswith("/etiquettes") and r.request.method == "POST") as rep:
        page.click('[data-id="non-prioritaire"]')
    assert rep.value.status == 200
    page.wait_for_selector('[data-id="non-prioritaire"]', state="detached")
    page.click("#btn-recent")
    page.wait_for_selector('[data-id="etiq-ligne"], .vide')
    assert page.locator(ligne).count() == 0
    assert not page.erreurs, page.erreurs


def test_recent_masque_les_closes_et_la_bascule_les_montre(page, serveur):
    """INV-RECENT-2 à 1366×690 : closes absentes par défaut, « Afficher les terminées » les réintègre en bas, choix mémorisé."""
    import datetime as dt
    import json
    _ECRITS.append(serveur.vault / "Projets" / "C2-Bs")
    univers.ecrire(serveur.vault, "Projets/C2-Bs/contexte.md", "---\ntype: contexte\ncasquette: C2-Patrimoine\nnom: Bs\n---\n")
    univers.ecrire(serveur.vault, "Projets/C2-Bs/taches/bs-ouverte.md", univers.tache("Bascule ouverte", extra="etiquettes: [recent]\ncreated: 2027-01-05\n"))
    univers.ecrire(serveur.vault, "Projets/C2-Bs/taches/bs-close.md", univers.tache("Bascule close", statut="cloture"))
    (serveur.dossier / "etat").mkdir(exist_ok=True)
    hier = (dt.datetime.now() - dt.timedelta(days=1)).isoformat(timespec="seconds")
    (serveur.dossier / "etat" / "humain.json").write_text(json.dumps({"humain": {"bs-close": hier}}), encoding="utf-8")
    page.set_viewport_size({"width": 1366, "height": 690})
    page.goto(page.url_serveur + "/")
    expect(page.locator("#n-recent")).not_to_have_text("0")  # le bandeau est branché : le clic ne se perd pas
    page.click("#btn-recent")
    page.wait_for_selector('[data-id="etiq-ligne"][data-tache="bs-ouverte"]')
    assert page.locator('[data-id="etiq-ligne"][data-tache="bs-close"]').count() == 0
    page.check('[data-id="recent-terminees"]')
    page.wait_for_selector('[data-id="etiq-ligne"][data-tache="bs-close"]')
    expect(page.locator('[data-id="etiq-ligne"][data-tache="bs-close"]')).to_contain_text("Terminée")
    page.reload()
    page.wait_for_selector('[data-id="etiq-ligne"][data-tache="bs-close"]')  # mémorisé par poste
    page.uncheck('[data-id="recent-terminees"]')
    page.wait_for_selector('[data-id="etiq-ligne"][data-tache="bs-close"]', state="detached")
    assert not page.erreurs, page.erreurs
