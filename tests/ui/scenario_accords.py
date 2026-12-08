"""Scénario « accord d'un outil » (INV-CONN-4) : la demande d'un hook de garde s'affiche dans Décisions, l'outil et ses
arguments sont montrés en texte brut, « Autoriser cette fois » écrit `oui`, « Refuser » écrit `non`, une seule fois."""

import json
import time
import uuid

from aides_arbre import _ECRITS, nettoyer_vault  # noqa: F401  (fixture autouse)
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}


def _demande(serveur, outil, arguments):
    """Dépose une demande comme le fait le hook de garde ; rend son identifiant."""
    identifiant = uuid.uuid4().hex
    dossier = serveur.dossier / "etat" / "accords"
    dossier.mkdir(parents=True, exist_ok=True)
    (dossier / f"{identifiant}.demande.json").write_text(json.dumps({
        "outil": outil, "arguments": arguments, "tache": "",
        "demande_le": time.time(), "delai": 600}), encoding="utf-8")
    return identifiant


def _reponse(serveur, identifiant):
    return serveur.dossier / "etat" / "accords" / f"{identifiant}.reponse"


def carte(page, identifiant):
    return page.locator(f'.dc-accord[data-accord="{identifiant}"]')


def test_accord_autoriser_une_fois_et_refuser(page, serveur):
    a = _demande(serveur, "mcp__demo__publier", '{"texte": "<img src=x onerror=alert(1)>"}')
    b = _demande(serveur, "mcp__demo__supprimer", '{"id": 7}')
    page.goto(page.url_serveur + "/#decisions")
    ca, cb = carte(page, a), carte(page, b)
    expect(ca).to_be_visible()
    expect(ca).to_contain_text("mcp__demo__publier")
    expect(ca.locator(".accord-arguments")).to_contain_text("<img src=x onerror=alert(1)>")  # texte brut, jamais interprété
    assert ca.locator(".accord-arguments img").count() == 0
    ca.locator("[data-accord-oui]").click()
    expect(ca).to_have_count(0)
    assert _reponse(serveur, a).read_text(encoding="utf-8").strip() == "oui"
    expect(cb).to_be_visible()
    cb.locator("[data-accord-non]").click()
    expect(cb).to_have_count(0)
    assert _reponse(serveur, b).read_text(encoding="utf-8").strip() == "non"
    assert not page.erreurs


def test_accord_une_seule_reponse_par_demande(page, serveur):
    a = _demande(serveur, "mcp__demo__envoyer", "{}")
    page.goto(page.url_serveur + "/#decisions")
    carte(page, a).locator("[data-accord-non]").click()
    expect(carte(page, a)).to_have_count(0)
    seconde = page.request.post(serveur.url + "/api/decisions/accords", headers=H, data={"id": a, "accord": True})
    assert seconde.status in (404, 409)
    assert _reponse(serveur, a).read_text(encoding="utf-8").strip() == "non"
