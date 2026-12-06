"""Scénario Playwright des 3 paliers de complexité (INV-PALIER-1, INV-PALIER-2) :
bascule 1 (Chat) <-> 2 (Kanban) <-> 3 (Complet), chat plein écran, Kanban 4 colonnes,
déplacement au clavier, journal chronologique et envoi au manager depuis une carte.
Captures écrites dans `GB_CAPTURES` si posé, sinon dans le dossier temporaire du test."""

import os
import shutil
from pathlib import Path

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}


def _dossier(tmp_path) -> Path:
    d = Path(os.environ.get("GB_CAPTURES") or tmp_path)
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_paliers_chat_kanban_complet_et_captures(page, serveur, tmp_path):
    univers.ecrire(serveur.vault, "Projets/C1-Paliers/contexte.md",
                   "---\ntype: contexte\ncasquette: C1-Pro\nnom: Paliers\n---\n")
    univers.ecrire(serveur.vault, "Projets/C1-Paliers/taches/p-afaire.md",
                   "---\ntype: tache\ntitre: Préparer la démo client\nstatut: a-faire\nupdated: 2026-12-05\n---\n\n"
                   "# Préparer la démo client\n\n"
                   "<!-- orchestrateur:debut -->\n## Fiche\n"
                   "- **Situation** : plan de démonstration validé\n"
                   "<!-- orchestrateur:fin -->\n")
    univers.ecrire(serveur.vault, "Projets/C1-Paliers/taches/p-encours.md",
                   "---\ntype: tache\ntitre: Rédiger la synthèse produit\nstatut: en-cours\nupdated: 2026-12-05\n---\n\n"
                   "# Rédiger la synthèse produit\n\n"
                   "## Traces\n"
                   "- 2026-12-04 10:00 — Collecte des retours utilisateurs\n"
                   "- 2026-12-05 09:30 — Première version rédigée\n\n"
                   "<!-- orchestrateur:notes -->\n## Notes\n"
                   "<!-- note 2026-12-05 10:15 -->\nAjouter un exemple concret pour le palier Kanban.\n"
                   "<!-- orchestrateur:notes-fin -->\n\n"
                   "<!-- orchestrateur:debut -->\n## Fiche\n"
                   "- **Fait** : structure et deux premiers chapitres\n"
                   "- **Situation** : relecture finale en cours\n"
                   "- **Prochain pas** : partager au comité\n"
                   "<!-- orchestrateur:fin -->\n")
    univers.ecrire(serveur.vault, "Projets/C1-Paliers/taches/p-bloquee.md",
                   "---\ntype: tache\ntitre: Arbitrer le budget hébergement\nstatut: retour-humain\nupdated: 2026-12-05\n---\n\n"
                   "# Arbitrer le budget hébergement\n\n"
                   "<!-- orchestrateur:debut -->\n## Fiche\n"
                   "- **Situation** : deux devis en attente de choix\n"
                   "<!-- orchestrateur:fin -->\n")
    univers.ecrire(serveur.vault, "Projets/C1-Paliers/taches/p-terminee.md",
                   "---\ntype: tache\ntitre: Mettre à jour le guide utilisateur\nstatut: fait\nupdated: 2026-12-05\n---\n\n"
                   "# Mettre à jour le guide utilisateur\n\n"
                   "<!-- orchestrateur:debut -->\n## Fiche\n"
                   "- **Fait** : quatre langues synchronisées\n"
                   "<!-- orchestrateur:fin -->\n")

    captures = _dossier(tmp_path)
    try:
        page.set_viewport_size({"width": 1366, "height": 840})
        page.goto(page.url_serveur + "/")
        page.wait_for_selector("#arbre .ligne")
        expect(page.locator("#selecteur-palier")).to_be_visible()
        page.wait_for_selector("body.palier-complet")
        page.screenshot(path=str(captures / "palier-3-complet.png"))

        # --- Palier 1 : Chat plein écran ---
        page.locator('#selecteur-palier [data-palier="chat"]').click()
        page.wait_for_selector("body.palier-chat")
        expect(page.locator("#volet-gauche")).to_be_hidden()
        expect(page.locator("#volet-manager")).to_be_visible()
        expect(page.locator("#btn-reglages")).to_be_visible()
        saisie = page.locator("#mgr-saisie")
        expect(saisie).to_be_visible()
        saisie.fill("Où en est la synthèse produit ?")
        saisie.press("Enter")
        expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Où en est la synthèse produit ?")
        page.screenshot(path=str(captures / "palier-1-chat.png"))

        # --- Palier 2 : Kanban 4 colonnes + journal + message au manager ---
        page.locator('#selecteur-palier [data-palier="kanban"]').click()
        page.wait_for_selector("body.palier-kanban")
        expect(page.locator("#volet-gauche")).to_be_hidden()
        expect(page.locator('[data-id="kanban-tableau"]')).to_be_visible()
        for col in ("a_faire", "en_cours", "bloquee", "terminee"):
            expect(page.locator(f'.kb-col[data-col="{col}"]')).to_be_visible()
        expect(page.locator('.kb-col[data-col="en_cours"] .kb-carte[data-tache="p-encours"]')).to_be_visible()
        expect(page.locator('.kb-col[data-col="bloquee"] .kb-carte[data-tache="p-bloquee"] .kb-badge-attente')).to_be_visible()
        page.screenshot(path=str(captures / "palier-2-kanban.png"))

        # Déplacement accessible au clavier via le sélecteur de colonne.
        sel = page.locator('[data-id="kb-deplacer-p-afaire"]')
        sel.select_option("en_cours")
        expect(page.locator('.kb-col[data-col="en_cours"] .kb-carte[data-tache="p-afaire"]')).to_be_visible()

        # Ouverture de la modale de carte : journal chronologique + envoi au manager.
        page.locator('.kb-carte[data-tache="p-encours"] .kb-carte-titre').click()
        modale = page.locator('[data-id="kb-modale"]')
        expect(modale).to_be_visible()
        journal = modale.locator('[data-id="kb-journal"]')
        expect(journal).to_contain_text("Collecte des retours utilisateurs")
        expect(journal).to_contain_text("Ajouter un exemple concret pour le palier Kanban.")
        page.screenshot(path=str(captures / "palier-2-kanban-modale.png"))

        modale.locator("#kb-mgr-saisie").fill("Relance la relecture dès que possible")
        modale.locator('[data-id="kb-mgr-envoyer"]').click()
        expect(modale.locator(".kb-manager-ok")).to_be_visible()
        expect(page.locator("#volet-manager")).to_be_visible()
        expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Relance la relecture dès que possible")
        expect(page.locator("#volet-manager .mgr-tache-visee").last).to_contain_text("Rédiger la synthèse produit")

        # Fermer la modale au clavier (Escape) et revenir en Palier 3 (Complet).
        page.keyboard.press("Escape")
        expect(modale).to_have_count(0)
        page.locator('#selecteur-palier [data-palier="complet"]').click()
        page.wait_for_selector("body.palier-complet")
        expect(page.locator("#volet-gauche")).to_be_visible()
        expect(page.locator("#arbre")).to_be_visible()
        assert not page.erreurs, page.erreurs
    finally:
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance"})
        shutil.rmtree(serveur.vault / "Projets/C1-Paliers", ignore_errors=True)  # serveur partagé par toute la session
