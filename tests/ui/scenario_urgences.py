"""Tâche urgente (INV-URGENT-1) : bandeau permanent en haut de l'écran, à la zone utile 1366×690.
Il persiste au changement de vue et au rechargement, s'empile (3 lignes puis « +N »), réserve sa hauteur, et ne s'ôte que par
« Détacher » ou « Terminé » ; « Marquer urgente » s'offre dans l'en-tête, dans « Détails » et au clic droit d'une ligne ; une
tâche close par un autre écran quitte le bandeau sans rechargement."""

from aides_arbre import nettoyer_vault  # noqa: F401  (fixture autouse)
from aides_arbre import charger, ligne, projet
from playwright.sync_api import expect

H = {"X-Orchestrateur": "1"}
NOM = "C1-Urgence"
DOSSIER = f"Projets/{NOM}/taches/"


def _marque(jour):
    return f'urgent: "2026-12-0{jour}T10:00:00"\n'


def _lire(serveur, ident):
    return (serveur.vault / DOSSIER / f"{ident}.md").read_text(encoding="utf-8")


def _ouvrir(page, hauteur=690):
    page.set_viewport_size({"width": 1366, "height": hauteur})
    page.goto(page.url_serveur + "/")
    page.wait_for_selector("#arbre .ligne")


def _reserve_sa_hauteur(page):
    """Le bandeau est en flux : l'en-tête et le corps commencent sous lui, et rien ne déborde de la fenêtre."""
    g = page.evaluate("""() => { const r = (s) => document.querySelector(s).getBoundingClientRect();
      return { urg: r('#urgences').toJSON(), tete: r('#bandeau').toJSON(), corps: r('#corps').toJSON(),
               defil: document.documentElement.scrollHeight, h: innerHeight }; }""")
    assert g["urg"]["top"] == 0 and g["tete"]["top"] >= g["urg"]["bottom"] - 1, g
    assert g["corps"]["top"] >= g["tete"]["bottom"] - 1 and g["corps"]["bottom"] <= g["h"] + 1 and g["defil"] <= g["h"], g


def test_bandeau_persiste_empile_et_reserve_sa_hauteur(page, serveur):
    projet(serveur, NOM, {f"urg-{i}": (f"Urgente {i}", _marque(i)) for i in range(1, 5)} | {"urg-ord": ("Ordinaire", "")})
    _ouvrir(page)
    lignes = page.locator("#urgences .urgence")
    expect(lignes).to_have_count(3)
    expect(page.locator("[data-id=urgences-plus]")).to_have_text("+1 autres urgentes")
    _reserve_sa_hauteur(page)
    page.click("[data-id=urgences-plus]")
    expect(lignes).to_have_count(4)
    _reserve_sa_hauteur(page)
    # Ni la navigation ni un rechargement ne l'ôtent.
    page.click("#marque")
    page.click("#btn-decisions")
    expect(lignes).to_have_count(4)
    page.reload()
    page.wait_for_selector("#urgences .urgence")
    expect(lignes).to_have_count(3)
    _reserve_sa_hauteur(page)
    # Le titre ouvre la tâche.
    page.locator("#urgences [data-tache=urg-2] [data-id=urgence-ouvrir]").click()
    expect(page.locator(".d-titre")).to_have_text("Urgente 2")
    expect(lignes).to_have_count(3)
    assert not page.erreurs, page.erreurs


def test_detacher_laisse_la_tache_terminer_la_passe_a_fait(page, serveur):
    projet(serveur, NOM, {"urg-a": ("Urgente a", _marque(1)), "urg-b": ("Urgente b", _marque(2))})
    _ouvrir(page)
    expect(page.locator("#urgences .urgence")).to_have_count(2)
    page.locator("#urgences [data-tache=urg-a] [data-id=urgence-detacher]").click()
    expect(page.locator("#urgences .urgence")).to_have_count(1)
    assert "urgent" not in _lire(serveur, "urg-a") and "statut: a-faire" in _lire(serveur, "urg-a")
    page.locator("#urgences [data-tache=urg-b] [data-id=urgence-termine]").click()
    expect(page.locator("#urgences")).to_be_hidden()
    texte = _lire(serveur, "urg-b")
    assert "statut: fait" in texte and "urgent" not in texte
    page.reload()
    page.wait_for_selector("#arbre .ligne")
    expect(page.locator("#urgences")).to_be_hidden()
    assert not page.erreurs, page.erreurs


def test_marquer_urgente_par_l_entete_les_details_et_le_clic_droit(page, serveur):
    projet(serveur, NOM, {"urg-e": ("Par entete", ""), "urg-d": ("Par details", ""), "urg-c": ("Par clic droit", "")})
    page.goto(page.url_serveur + "/#t=urg-e")
    page.set_viewport_size({"width": 1366, "height": 690})
    page.locator("[data-id=urgente-entete]").click()
    expect(page.locator("#urgences [data-tache=urg-e]")).to_be_visible()
    expect(page.locator("[data-id=urgente-entete]")).to_have_count(0)
    expect(page.locator("[data-id=urgente-marque]")).to_be_visible()
    assert "urgent:" in _lire(serveur, "urg-e")
    page.goto(page.url_serveur + "/#t=urg-d")
    expect(page.locator(".d-titre")).to_have_text("Par details")
    if not page.locator("#details").is_visible():  # le choix ouvert/replié de « Détails » est mémorisé
        page.locator("[data-id=details-bascule]").click()
    page.locator("[data-id=urgente-details]").click()
    expect(page.locator("#urgences [data-tache=urg-d]")).to_be_visible()
    charger(page)
    page.set_viewport_size({"width": 1366, "height": 690})
    ligne(page, "Par clic droit").locator(".titre").click(button="right", position={"x": 4, "y": 4})
    page.locator(".menu-depot [data-ajout=urgente]").click()
    expect(page.locator("#urgences .urgence")).to_have_count(3)
    _reserve_sa_hauteur(page)
    ligne(page, "Par clic droit").locator(".titre").click(button="right", position={"x": 4, "y": 4})
    assert page.locator(".menu-depot [data-ajout=urgente]").count() == 0  # déjà urgente : la sortie est au bandeau
    assert not page.erreurs, page.erreurs


def test_tache_close_par_un_autre_ecran_quitte_le_bandeau(page, serveur):
    projet(serveur, NOM, {"urg-x": ("Urgente x", _marque(1)), "urg-y": ("Urgente y", _marque(2))})
    _ouvrir(page)
    expect(page.locator("#urgences .urgence")).to_have_count(2)
    r = page.request.post(f"{page.url_serveur}/api/taches/urg-x/statut", headers=H, data={"statut": "fait"})
    assert r.ok, r.text()
    expect(page.locator("#urgences .urgence")).to_have_count(1)
    expect(page.locator("#urgences [data-tache=urg-y]")).to_be_visible()
    assert not page.erreurs, page.erreurs


def test_bandeau_affiche_statut_et_etat_sans_grandir(page, serveur):
    """Chaque urgente porte sa pastille, son libellé de statut et son état ; la ligne reste à 28 px (1366×690 comme téléphone)."""
    projet(serveur, NOM, {"urg-s1": ("Statut un", _marque(1)), "urg-s2": ("Statut deux", _marque(2))})
    _ouvrir(page)
    ligne_s = page.locator("#urgences [data-tache=urg-s1]")
    expect(ligne_s.locator(".tr-statut .pastille")).to_have_count(1)
    expect(ligne_s.locator(".tr-statut-libelle")).not_to_be_empty()
    expect(ligne_s.locator(".tr-statut .co-meta")).not_to_be_empty()
    assert ligne_s.bounding_box()["height"] <= 30, ligne_s.bounding_box()
    assert page.locator("#urgences").bounding_box()["height"] <= 2 * 30 + 2
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    page.wait_for_selector("#urgences .urgence")
    ligne_s = page.locator("#urgences [data-tache=urg-s1]")
    boite, zone = ligne_s.bounding_box(), page.locator("#urgences").bounding_box()
    assert boite["height"] <= 30 and boite["x"] + boite["width"] <= 390 + 1, boite
    assert zone["height"] <= 2 * 30 + 2, zone
    assert not page.erreurs, page.erreurs
