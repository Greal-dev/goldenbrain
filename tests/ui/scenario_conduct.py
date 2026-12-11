"""Scénario « Agent de conduite » (INV-CONDUCT-1, INV-CONDUCT-2) : on active le développeur, on l'affecte à une tâche
depuis son en-tête (bouton « Agent »), on recharge la page : le choix reste (la fiche porte `agent:`)."""

from aides_arbre import projet


def test_affecter_un_agent_de_conduite_et_le_retrouver_apres_rechargement(page, serveur):
    projet(serveur, "C6-Conduite", {"cd-tache": ("Tâche conduite", "")})
    base = page.url_serveur
    # Activer le développeur (agent de conduite amorcé, inactif par défaut) par l'API de l'écran Équipe.
    page.request.get(base + "/api/equipe")
    corps = {"nom": "Développeur", "actif": True, "conduct": True, "subagents": True,
             "mandat": "Implémenter sous contrat.", "focus": "code"}
    reponse = page.request.put(base + "/api/equipe/developpeur", data=corps, headers={"X-Orchestrateur": "1"})
    assert reponse.ok, reponse.text()

    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(base + "/")
    page.wait_for_selector(".ligne")
    fermes = page.locator(".ligne .chev:not(.ouvert):not(.vide)")
    for _ in range(10):  # l'arbre se redessine à chaque dépliage : on relit le premier chevron fermé
        if not fermes.count():
            break
        fermes.first.click()
    page.click(".ligne.t-tache >> text=Tâche conduite")
    page.wait_for_selector(".d-titre")

    selecteur = page.locator("[data-id=cd-tache]")
    selecteur.wait_for()
    selecteur.select_option("developpeur")
    page.wait_for_function(
        "() => { const s = document.querySelector('[data-id=cd-tache]'); return s && s.value === 'developpeur'; }")

    # Rechargement : le choix reste, lu depuis la fiche de la tâche (aucun état en mémoire).
    page.reload()
    page.wait_for_selector(".ligne")
    fermes = page.locator(".ligne .chev:not(.ouvert):not(.vide)")
    for _ in range(10):
        if not fermes.count():
            break
        fermes.first.click()
    page.click(".ligne.t-tache >> text=Tâche conduite")
    page.wait_for_selector(".d-titre")
    page.wait_for_function(
        "() => { const s = document.querySelector('[data-id=cd-tache]'); return s && s.value === 'developpeur'; }")
    assert not page.erreurs, page.erreurs
