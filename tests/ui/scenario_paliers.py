"""Scénario Playwright des 3 paliers (INV-PALIER-1, INV-PALIER-2) et du tableau des sujets (INV-SUJETS-1, INV-SUJETS-2) :
bascule 1 (Chat) <-> 2 (Kanban) <-> 4 (Complet), chat plein écran ; 3 (Arbre) couvert par scenario_arbre_epure ; au bureau et au téléphone (390×844) : 4 colonnes,
nouvelle demande, carte glissée à la souris et au doigt (poignée) → message au Manager, menu « Déplacer vers… »,
réponse du Manager sur la carte qui change de colonne, carte de synthèse « proposé par le Manager » rangée par l'agrégat
de ses tâches avec son avancement (INV-SUJETS-4), contraste AA en clair et en sombre, texte échappé, aucun débordement
horizontal. Captures écrites dans `GB_CAPTURES` si posé, sinon dans le dossier temporaire du test."""

import os
import shutil
from pathlib import Path

import univers
from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import _ECRITS
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}

# Rapport de contraste WCAG du texte de chaque sélecteur sur son fond effectif (premier ancêtre opaque).
CONTRASTE = """(sels) => {
  const rgb = (s) => { const n = (s.match(/[\\d.]+/g) || []).map(Number); return s.startsWith('color(') ? n.map((x, i) => (i < 3 ? x * 255 : x)) : n; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const fond = (el) => { for (let e = el; e; e = e.parentElement) { const c = rgb(getComputedStyle(e).backgroundColor); if (c.length === 3 || c[3] > 0.5) return c; } return [255, 255, 255]; };
  return sels.map((s) => { const el = document.querySelector(s); if (!el) return [s, 0];
    const a = lum(rgb(getComputedStyle(el).color)), b = lum(fond(el)); return [s, (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)]; });
}"""
TEXTES = [".sj-barre h1", ".sj-carte-titre", ".sj-dernier", ".sj-pied", ".sj-deplacer", "#sj-saisie", ".sj-origine"]
CAS = "Casquettes/C7-Synthese"

# Glisser au doigt : événements de pointeur « touch » sur la poignée, relâchés sur l'onglet visé.
TOUCHER = """([id, col]) => {
  const p = document.querySelector(`.sj-carte[data-sujet="${id}"] .sj-poignee`), c = document.querySelector(`.sj-onglet[data-col="${col}"]`);
  const a = p.getBoundingClientRect(), b = c.getBoundingClientRect();
  const ev = (type, el, x, y) => el.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, pointerType: 'touch', pointerId: 7, isPrimary: true, clientX: x, clientY: y, button: 0 }));
  const x0 = a.x + a.width / 2, y0 = a.y + a.height / 2, x1 = b.x + b.width / 2, y1 = b.y + b.height / 2;
  ev('pointerdown', p, x0, y0);
  for (let i = 1; i <= 8; i++) ev('pointermove', document, x0 + (x1 - x0) * i / 8, y0 + (y1 - y0) * i / 8);
  ev('pointerup', document, x1, y1);
}"""


def _dossier(tmp_path) -> Path:
    d = Path(os.environ.get("GB_CAPTURES") or tmp_path)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _carte(page, col: str, ident: str):
    return page.locator(f'.sj-col[data-col="{col}"] .sj-carte[data-sujet="{ident}"]')


def _boite(loc) -> dict:
    """Le tableau se redessine à chaque événement (tour du Manager, synthèse initiale) : une carte relue entre la résolution
    et la mesure rend `None` ; on relit jusqu'à une mesure stable."""
    for _ in range(20):
        loc.wait_for(state="visible")
        if boite := loc.bounding_box():
            return boite
    raise AssertionError(f"élément jamais mesurable : {loc}")


def _creer(page, texte: str) -> str:
    page.locator("#sj-saisie").fill(texte)
    page.locator("#sj-saisie").press("Enter")
    carte = page.locator('.sj-col[data-col="a_faire"] .sj-carte').filter(has_text=texte.split("<")[0].strip())
    expect(carte).to_have_count(1)
    return carte.get_attribute("data-sujet")


def _contrastes(page) -> None:
    for theme in ("clair", "sombre"):
        page.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
        for sel, ratio in page.evaluate(CONTRASTE, TEXTES):
            assert ratio >= 4.5, f"{theme} : {sel} contraste {ratio:.2f} < 4.5 (AA)"
    page.evaluate("delete document.documentElement.dataset.theme")


def _repondre(page, ident: str, texte: str, colonne: str) -> None:
    tri = page.request.get(page.url_serveur + "/api/manager").json()["tache"]
    r = page.request.post(page.url_serveur + f"/api/sujets/{ident}/reponse", headers={**H, "X-Orch-Tache": tri},
                          data={"texte": texte, "colonne": colonne})
    assert r.ok, r.text()


def _proposer(page, serveur) -> str:
    """INV-SUJETS-4 : le Manager propose une carte de synthèse liée à deux tâches (une faite, une en cours)."""
    _ECRITS.append(serveur.vault / CAS)
    univers.ecrire(serveur.vault, f"{CAS}/Tresorerie-sy/contexte.md", "---\ntype: contexte\ncasquette: C7\nnom: Trésorerie SY\n---\n")
    univers.ecrire(serveur.vault, f"{CAS}/Tresorerie-sy/taches/sy-relance.md", univers.tache("Relancer le syndic", statut="fait"))
    univers.ecrire(serveur.vault, f"{CAS}/Tresorerie-sy/taches/sy-loyers.md", univers.tache("Encaisser les loyers", statut="en-cours"))
    tri = page.request.get(page.url_serveur + "/api/manager").json()["tache"]
    r = page.request.post(page.url_serveur + "/api/sujets/proposer", headers={**H, "X-Orch-Tache": tri},
                          data={"titre": "Sécuriser la <i>trésorerie</i> des SCI", "liens": ["sy-relance", "sy-loyers"]})
    assert r.ok, r.text()
    return r.json()["id"]


def test_paliers_et_tableau_des_sujets_bureau_et_telephone(page, navigateur, serveur, tmp_path):
    captures = _dossier(tmp_path)
    try:
        page.set_viewport_size({"width": 1366, "height": 840})
        page.goto(page.url_serveur + "/")
        page.wait_for_selector("#arbre .ligne")
        expect(page.locator("#selecteur-palier")).to_be_visible()
        page.wait_for_selector("body.palier-complet")

        # --- Palier 1 : Chat plein écran ---
        page.locator('#selecteur-palier [data-palier="chat"]').click()
        page.wait_for_selector("body.palier-chat")
        expect(page.locator("#volet-gauche")).to_be_hidden()
        expect(page.locator("#volet-manager")).to_be_visible()
        saisie = page.locator("#mgr-saisie")
        saisie.fill("Où en est la synthèse produit ?")
        saisie.press("Enter")
        expect(page.locator("#volet-manager .msg.user").last).to_contain_text("Où en est la synthèse produit ?")

        # --- Palier 2 : tableau des sujets, quatre colonnes fixes ---
        page.locator('#selecteur-palier [data-palier="kanban"]').click()
        page.wait_for_selector("body.palier-kanban")
        expect(page.locator("#volet-gauche")).to_be_hidden()
        expect(page.locator('[data-id="sujets-tableau"]')).to_be_visible()
        noms = {"a_faire": "À faire", "en_cours": "En cours", "attente": "Attend votre réponse", "fait": "Fait"}
        for col, nom in noms.items():
            expect(page.locator(f'.sj-col[data-col="{col}"] .sj-col-tete h2')).to_have_text(nom)
        expect(page.locator(".sj-onglets")).to_be_hidden()

        # Nouvelle demande : une carte, et un message au Manager. Le texte est échappé (INV-WEB-1).
        ident = _creer(page, "Ranger mes factures <b>gras</b>")
        titre = _carte(page, "a_faire", ident).locator(".sj-carte-titre")
        expect(titre).to_have_text("Ranger mes factures <b>gras</b>")
        expect(titre.locator("b")).to_have_count(0)
        page.locator("#btn-manager-secours").click()
        fil = page.locator("#volet-manager .msg.user")
        expect(fil.last).to_contain_text("Nouvelle demande : Ranger mes factures <b>gras</b>")

        # Glisser à la souris vers « En cours » : un message, la carte attend le Manager dans la colonne visée.
        source = _boite(_carte(page, "a_faire", ident).locator(".sj-carte-titre"))
        cible = _boite(page.locator('.sj-col[data-col="en_cours"] .sj-liste'))
        page.mouse.move(source["x"] + 20, source["y"] + 8)
        page.mouse.down()
        page.mouse.move(cible["x"] + cible["width"] / 2, cible["y"] + 60, steps=12)
        page.mouse.up()
        expect(_carte(page, "en_cours", ident)).to_have_class("sj-carte sj-en-demande")
        expect(fil.last).to_contain_text("Je place ce sujet dans « En cours ».")

        # Au clavier : « Déplacer vers… ».
        menu = page.locator(f'[data-id="sj-deplacer-{ident}"]')
        menu.focus()
        menu.select_option("fait")
        expect(_carte(page, "fait", ident)).to_be_visible()
        expect(fil.last).to_contain_text("Je place ce sujet dans « Fait ».")

        # Le Manager répond sur la carte et la place : elle change de colonne, sa réponse y paraît.
        _repondre(page, ident, "Rattaché à « Mère » ; quelle échéance ?", "attente")
        carte = _carte(page, "attente", ident)
        expect(carte).to_have_class("sj-carte")
        expect(carte.locator(".sj-dernier")).to_contain_text("Rattaché à « Mère » ; quelle échéance ?")
        expect(page.locator("#volet-manager .msg.agent").last).to_contain_text("Rattaché à « Mère »")

        # Carte de synthèse du Manager : marque grise, colonne calculée (une tâche en cours), avancement agrégé, texte échappé.
        synthese = _proposer(page, serveur)
        proposee = _carte(page, "en_cours", synthese)
        expect(proposee.locator(".sj-origine")).to_have_text("proposé par le Manager")
        expect(proposee.locator(".sj-avancement")).to_have_text("1/2 faites")
        expect(proposee.locator(".sj-carte-titre")).to_have_text("Sécuriser la <i>trésorerie</i> des SCI")
        expect(proposee.locator(".sj-carte-titre i")).to_have_count(0)
        _contrastes(page)
        page.screenshot(path=str(captures / "palier-2-sujets-bureau.png"))

        # Ouvrir la carte : son fil court et la saisie (un message de plus au Manager).
        carte.locator(".sj-carte-titre").click()
        dialogue = page.locator('[data-id="sj-dialogue"]')
        expect(dialogue).to_be_visible()
        expect(dialogue.locator('[data-id="sj-d-fil"] li')).to_have_count(4)
        dialogue.locator("#sj-d-saisie").fill("Avant le 31 décembre")
        dialogue.locator('[data-id="sj-d-envoyer"]').click()
        expect(dialogue.locator('[data-id="sj-d-fil"] li').last).to_contain_text("Avant le 31 décembre")
        page.screenshot(path=str(captures / "palier-2-sujet-ouvert.png"))
        page.keyboard.press("Escape")
        expect(dialogue).to_be_hidden()
        assert not page.erreurs, page.erreurs

        # --- Téléphone : une colonne visible, onglets, saisie en bas, glisser au doigt ---
        ctx = navigateur.new_context(viewport={"width": 390, "height": 844}, locale="fr-FR", has_touch=True, is_mobile=True)
        tel = ctx.new_page()
        tel.erreurs = []
        tel.on("pageerror", lambda e: tel.erreurs.append(str(e)))
        try:
            tel.goto(serveur.url + "/")
            expect(tel.locator('[data-id="sujets-tableau"]')).to_be_visible()
            expect(tel.locator('.sj-onglet[data-col="a_faire"]')).to_have_attribute("aria-selected", "true")
            assert tel.evaluate("document.documentElement.scrollWidth <= innerWidth"), "débordement horizontal"
            assert tel.locator('.sj-col[data-col="en_cours"]').bounding_box()["x"] >= 390  # une seule colonne à l'écran
            bas = tel.locator('[data-id="sj-nouvelle"]').bounding_box()
            assert bas["y"] + bas["height"] >= 844 - 4, bas
            autre = _creer(tel, "Appeler le plombier")
            tel.evaluate(TOUCHER, [autre, "en_cours"])
            tel.locator('.sj-onglet[data-col="en_cours"]').click()
            tel.wait_for_function("() => { const g = document.querySelector('.sj-grille'); return Math.abs(g.scrollLeft - g.clientWidth) < 2; }")
            expect(_carte(tel, "en_cours", autre)).to_be_in_viewport(ratio=1)
            expect(_carte(tel, "en_cours", synthese).locator(".sj-origine")).to_have_text("proposé par le Manager")
            expect(_carte(tel, "en_cours", synthese).locator(".sj-avancement")).to_have_text("1/2 faites")
            expect(tel.locator('.sj-onglet[data-col="en_cours"]')).to_have_attribute("aria-selected", "true")
            assert tel.evaluate("document.documentElement.scrollWidth <= innerWidth"), "débordement horizontal"
            _contrastes(tel)
            tel.screenshot(path=str(captures / "palier-2-sujets-telephone.png"))
            tel.locator("#btn-manager-secours").click()
            expect(tel.locator("#volet-manager .msg.user").last).to_contain_text("[Appeler le plombier] Je place ce sujet dans « En cours ».")
            assert not tel.erreurs, tel.erreurs
        finally:
            ctx.close()

        # --- Retour au palier 4 (Complet) ---
        page.locator('#selecteur-palier [data-palier="complet"]').click()
        page.wait_for_selector("body.palier-complet")
        expect(page.locator("#volet-gauche")).to_be_visible()
        expect(page.locator("#arbre")).to_be_visible()
        assert not page.erreurs, page.erreurs
    finally:
        page.request.put(page.url_serveur + "/api/interface", headers=H, data={"mode": "avance", "palier": "complet"})
        for d in serveur.vault.glob("**/sujets"):  # serveur partagé par toute la session
            shutil.rmtree(d, ignore_errors=True)
