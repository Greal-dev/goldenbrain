"""Volet « manager » (INV-MANAGER-1) : ouverture mémorisée, message envoyé à l'assistant, réponse à boutons
confirmée dans le volet (geste appliqué), fermeture ; plein écran avec retour sur téléphone.
Frontières : la réponse de l'assistant est simulée par `POST /api/telegram/question` (ce que fait `orch telegram`) ;
captures dans `GB_CAPTURES` si posé, sinon dans le dossier temporaire du test."""

import os
from pathlib import Path

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}


def _dossier(tmp_path) -> Path:
    return Path(os.environ.get("GB_CAPTURES") or tmp_path)


def test_volet_manager_message_geste_confirme_et_memoire(page, serveur, tmp_path):
    univers.ecrire(serveur.vault, "Projets/C1-Mgr/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Mgr\n---\n")
    univers.ecrire(serveur.vault, "Projets/C1-Mgr/taches/mgr-a.md", univers.tache("Tâche du manager"))
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")  # interface prête (dictionnaire chargé, volet branché)
    volet = page.locator("#volet-manager")
    expect(volet).to_be_hidden()  # fermé par défaut : rien n'est chargé
    page.locator("#onglet-manager").click()
    expect(volet).to_be_visible()
    expect(page.locator("#onglet-manager")).to_have_attribute("aria-pressed", "true")

    saisie = page.locator("#mgr-saisie")
    saisie.fill("Passe la tâche du manager en bloqué")
    saisie.press("Enter")
    expect(volet.locator(".msg.user")).to_contain_text("Passe la tâche du manager en bloqué")
    expect(saisie).to_have_value("")

    # L'assistant répond par `orch telegram --tache … --geste …` : la question à boutons paraît dans le volet.
    tri = page.request.get(serveur.url + "/api/manager").json()["tache"]
    r = page.request.post(serveur.url + "/api/telegram/question", headers=H,
                          data={"tache": tri, "texte": "Je la passe en bloqué ?", "vise": "mgr-a", "geste": "statut=bloque"})
    assert r.ok, r.text()
    reponse = volet.locator(".msg.agent", has_text="Je la passe en bloqué ?")
    expect(reponse.locator(".mgr-boutons button")).to_have_count(2)
    page.screenshot(path=str(_dossier(tmp_path) / "manager-bureau.png"))
    reponse.get_by_role("button", name="Confirmer").click()
    expect(reponse.locator(".mgr-issue")).to_have_text("Fait : statut = bloque")
    expect(reponse.locator(".mgr-boutons")).to_have_count(0)
    assert "statut: bloque" in (serveur.vault / "Projets/C1-Mgr/taches/mgr-a.md").read_text("utf-8")

    # Changer le moteur (assistant IA + modèle) puis revenir sur « Automatique » et vérifier la persistance.
    moteur_box = volet.locator("#mgr-moteur")
    btn_auto = moteur_box.locator("#mgr-auto")
    sel_h = moteur_box.get_by_label("Assistant IA", exact=True)
    sel_m = moteur_box.get_by_label("Modèle", exact=True)
    expect(btn_auto).to_have_attribute("aria-pressed", "true")
    expect(sel_h).to_be_enabled()
    # Moteur au repos : un tour en cours désactive le sélecteur (dessinerMoteur). Attendre cet état évite qu'un
    # re-rendu SSE (tour_fin) remette la saisie libre à « caché » pendant qu'on la remplit.
    expect(sel_m).to_be_enabled()
    sel_m.select_option("__autre")
    libre = moteur_box.get_by_label("Modèle (saisie libre)")
    expect(libre).to_be_visible()
    with page.expect_response(lambda r: r.url.endswith("/api/manager/moteur") and r.status == 200):
        libre.fill("modele-secours")
        libre.press("Enter")
    expect(btn_auto).to_have_attribute("aria-pressed", "false")
    assert page.request.get(serveur.url + "/api/manager").json()["modele"] == "modele-secours"
    with page.expect_response(lambda r: r.url.endswith("/api/manager/moteur") and r.status == 200):
        btn_auto.click()
    expect(btn_auto).to_have_attribute("aria-pressed", "true")

    # État mémorisé : rouvert au rechargement en mode automatique, puis fermé.
    page.reload()
    expect(volet).to_be_visible()
    expect(volet.locator("#mgr-auto")).to_have_attribute("aria-pressed", "true")
    expect(volet.locator(".mgr-issue")).to_have_text("Fait : statut = bloque")
    assert page.request.get(serveur.url + "/api/manager").json()["auto"] is True
    volet.locator(".mgr-fermer").click()
    expect(volet).to_be_hidden()
    page.reload()
    expect(volet).to_be_hidden()
    assert not page.erreurs


def test_texte_tape_pendant_le_chargement_du_fil_est_garde(page, serveur):
    """INV-MANAGER-1 : choisir le palier Chat redessine l'écran deux fois (au clic, puis à la réponse du serveur) ; si le fil
    se charge encore, la zone de saisie n'est pas refaite (texte effacé, message jamais parti)."""
    fils, choix = [], []
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")
    page.route("**/api/manager", lambda r: fils.append(r))  # le fil tarde, comme sous charge
    page.route("**/api/interface", lambda r: choix.append(r) if r.request.method == "PUT" else r.continue_())
    try:
        page.reload()
        page.wait_for_selector("#arbre .ligne", state="attached")
        page.locator('#selecteur-palier [data-palier="chat"]').click()
        saisie = page.locator("#mgr-saisie")
        saisie.fill("Message tapé trop tôt")
        assert fils and choix, "ni le fil ni le choix du palier n'ont été retenus : le scénario ne prouve rien"
        with page.expect_response(lambda r: r.url.endswith("/api/interface") and r.request.method == "PUT"):
            choix[0].continue_()
        page.wait_for_timeout(300)  # le second redessin suit la réponse
        expect(saisie).to_have_value("Message tapé trop tôt")
        page.unroute("**/api/manager")
        for r in fils:
            r.continue_()
        saisie.press("Enter")
        expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Message tapé trop tôt")
    finally:
        page.unroute("**/api/interface")
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})


def test_volet_manager_plein_ecran_sur_telephone(navigateur, serveur, tmp_path):
    ctx = navigateur.new_context(viewport={"width": 412, "height": 839}, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))
    try:
        page.goto(serveur.url + "/")
        page.wait_for_selector("#arbre .ligne", state="attached")
        bouton = page.locator("#onglet-manager")
        expect(bouton).to_be_visible()
        bouton.tap()
        volet = page.locator("#volet-manager")
        expect(volet.locator(".mgr-aide, .msg").first).to_be_visible()  # fil chargé avant la capture
        boite = volet.bounding_box()
        assert boite["width"] >= 410 and boite["height"] >= 800  # plein écran
        page.screenshot(path=str(_dossier(tmp_path) / "manager-telephone.png"))
        volet.locator(".mgr-retour").tap()
        expect(volet).to_be_hidden()
        assert not erreurs
    finally:
        ctx.close()


def test_message_parti_avant_l_ouverture_du_direct_s_affiche(page, serveur):
    """INV-MANAGER-1 : un message envoyé avant que le flux d'événements soit ouvert n'est annoncé à personne ; le fil se relit à l'ouverture."""
    retenus = []
    page.route("**/api/evenements", lambda r: retenus.append(r))  # le flux tarde à s'ouvrir, comme sous charge
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne", state="attached")
    page.locator("#onglet-manager").click()
    saisie = page.locator("#mgr-saisie")
    saisie.fill("Message parti avant le direct")
    with page.expect_response(lambda r: r.url.endswith("/api/manager/message") and r.ok):
        saisie.press("Enter")
    expect(saisie).to_have_value("")
    assert retenus, "le flux n'a pas été demandé : le scénario ne prouve rien"
    for r in retenus:
        r.continue_()
    expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Message parti avant le direct")
