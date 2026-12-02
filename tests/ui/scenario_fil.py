"""Fil d'une tâche à 1366×690 (INV-FIL-1) : avec échos d'`orch dire`, compactage en plein tour et narration
intermédiaire, « Échanges » ne montre que l'instruction et le résultat ; « Étapes » révèle le reste. Le compagnon
du téléphone suit la même règle.
"""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

VISIBLES = ["Trie les créneaux par jour", "Les créneaux sont triés par jour.", "Et les heures ?", "Les heures aussi."]
MASQUES = ["Descendance :", "Je regarde la requête des créneaux.", "This session is being continued", "Créneaux triés (écho)",
           "Ce message est l'écho de mon propre envoi.", "Le contexte de cette conversation vient d'être compacté"]


def _visibles(page, zone):
    return page.evaluate(f"[...document.querySelectorAll('{zone} .msg')].filter((m) => m.offsetParent)"
                         ".map((m) => m.querySelector('.md')?.innerText.trim() ?? '')")


def test_fil_sans_echos_puis_etapes(page, serveur):
    projet(serveur, "C1-Fil", {"fl-un": ("Un FL", "session: s-echos\n")})
    charger(page)
    ligne(page, "Un FL").click()
    page.set_viewport_size({"width": 1366, "height": 690})
    expect(page.locator(".conv .msg.final .md")).to_have_text([VISIBLES[1], VISIBLES[3]])
    assert _visibles(page, ".conv") == VISIBLES
    # le préambule détaché rejoint le tour qui le précède : un groupe par tour de l'agent, jamais un groupe vide
    expect(page.locator(".conv .tour-c")).to_have_count(2)
    page.locator(".btn-etapes").click()
    vus = " ".join(_visibles(page, ".conv"))
    for x in VISIBLES + MASQUES:
        assert x in vus, x
    page.locator(".btn-etapes").click()  # retour à la vue par défaut (mémorisée)
    assert _visibles(page, ".conv") == VISIBLES
    assert not page.erreurs, page.erreurs


def test_compagnon_meme_regle(navigateur, serveur):
    projet(serveur, "C1-FilCo", {"fl-un": ("Un FL", "session: s-echos\n")})
    ctx = navigateur.new_context(viewport={"width": 412, "height": 839}, is_mobile=True, has_touch=True, locale="fr-FR")
    ctx.add_init_script("try{localStorage.setItem('orch.compagnon.epingles','[\"fl-un\"]')}catch(e){}")
    p = ctx.new_page()
    try:
        p.goto(serveur.url + "/#travail")
        p.locator(".compagnon.travail .co-ligne").first.tap()
        expect(p.locator(".tr-conv .msg.final")).to_have_count(2, timeout=8000)
        assert _visibles(p, ".tr-conv") == VISIBLES
        p.locator(".tr-conv .etapes-n").first.tap()
        assert "Je regarde la requête des créneaux." in " ".join(_visibles(p, ".tr-conv"))
    finally:
        ctx.close()
