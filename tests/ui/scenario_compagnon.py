"""Scénario « Accueil » du compagnon mobile (INV-COMPAGNON-1, INV-PWA-2), profil Pixel 7 : à décider, en cours, arbre
allégé ; stockage local absent par défaut, garde seulement une fois la case cochée (titres sans corps de fiche), perte du
poste montrée avec la date des données, puis effacement. Serveur dédié : `[distant] hors_ligne = true`."""

import re

import pytest
import univers
from aides_arbre import _ECRITS, nettoyer_vault  # noqa: F401  (fixture autouse)
from conftest import demarrer
from playwright.sync_api import expect

SECRET = "CORPS-SECRET-COMPAGNON"
IDB = ("indexedDB.databases().then(ds => ds.some(d => d.name === 'gb-compagnon') ? new Promise(ok => {"
       " const q = indexedDB.open('gb-compagnon'); q.onsuccess = () => { const g = q.result.transaction('i').objectStore('i').get('dernier');"
       " g.onsuccess = () => { q.result.close(); ok(g.result ? JSON.stringify(g.result) : null); }; }; }) : null)")


@pytest.fixture(scope="module")
def poste(tmp_path_factory):
    yield from demarrer(tmp_path_factory.mktemp("ui-compagnon"), "\n[distant]\nhors_ligne = true\n")


def _monde(poste):
    univers.ecrire(poste.vault, "Projets/C1-Co/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Co\n---\n")
    univers.ecrire(poste.vault, "Projets/C1-Co/taches/co-q.md",
                   univers.tache("Question Compagnon", statut="retour-humain", extra="commentaire: Faut-il publier ?\n").replace("Corps", SECRET))
    univers.ecrire(poste.vault, "Projets/C1-Co/taches/co-a.md", univers.tache("Tâche Compagnon"))
    univers.ecrire(poste.vault, "Projets/C1-Co/taches/co-v.md", univers.tache("Tâche à valider Compagnon", statut="fait", extra="session: s-co-v\n"))


def test_accueil_compagnon_et_stockage_optionnel(navigateur, poste):
    _monde(poste)
    ctx = navigateur.new_context(viewport={"width": 412, "height": 839}, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    erreurs = []
    page.on("pageerror", lambda e: erreurs.append(str(e)))
    try:
        page.goto(poste.url + "/#compagnon")
        barre = page.locator("#barre-basse")
        expect(barre.locator("[data-tel=accueil]")).to_have_attribute("aria-current", "page")
        carte = page.locator(".co-carte", has_text="Question Compagnon")
        expect(carte).to_contain_text("Faut-il publier ?")
        expect(page.locator(".co-etat")).to_contain_text("Connecté")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        for b in page.locator(".compagnon button:visible").all():
            assert b.bounding_box()["height"] >= 40

        # Par défaut, rien n'est garde sur l'appareil (INV-PWA-2).
        assert page.evaluate(IDB) is None

        # Case cochée : l'instantané léger est garde, sans corps de fiche.
        page.locator(".co-reglage input[type=checkbox]").check()
        garde = None
        for _ in range(50):
            garde = page.evaluate(IDB)
            if garde:
                break
            page.wait_for_timeout(100)
        assert garde and "Question Compagnon" in garde and SECRET not in garde

        # Poste injoignable : l'aperçu reste, daté ; les gestes sont désactivés.
        ctx.set_offline(True)
        page.locator(".co-etat .btn-discret").tap()
        expect(page.locator(".co-etat")).to_contain_text("Hors connexion")
        expect(page.locator(".co-carte", has_text="Question Compagnon")).to_be_disabled()
        ctx.set_offline(False)

        # Effacement à la demande.
        page.locator(".co-reglage .btn").tap()
        for _ in range(50):
            if page.evaluate(IDB) is None:
                break
            page.wait_for_timeout(100)
        assert page.evaluate(IDB) is None
        assert not erreurs, erreurs
    finally:
        ctx.close()


def test_valider_depuis_l_accueil(navigateur, poste):
    """Jalon 2 : une tâche à valider se valide depuis l'accueil, après confirmation ; seulement en ligne."""
    _monde(poste)
    ctx = navigateur.new_context(viewport={"width": 412, "height": 839}, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    try:
        page.goto(poste.url + "/#compagnon")
        carte = page.locator(".compagnon li", has_text="Tâche à valider Compagnon")
        expect(carte.locator(".co-actions .btn")).to_have_count(2)
        expect(page.locator(".compagnon li", has_text="Question Compagnon").locator(".co-actions")).to_have_count(0)
        carte.locator(".co-actions .primaire").tap()
        page.locator("dialog .dlg-actions .primaire").tap()
        expect(page.locator(".co-retour-geste.ok")).to_contain_text("Validée : Tâche à valider Compagnon")
        expect(page.locator(".compagnon li", has_text="Tâche à valider Compagnon")).to_have_count(0, timeout=8000)

        # Échec visible : le serveur refuse, la décision reste et un bandeau d'erreur le dit.
        _monde(poste)
        univers.ecrire(poste.vault, "Projets/C1-Co/taches/co-w.md", univers.tache("Autre à valider", statut="fait", extra="session: s-co-w\n"))
        page.reload()
        page.route("**/api/taches/*/valider", lambda r: r.fulfill(status=500, content_type="application/json", body='{"detail":"panne"}'))
        carte = page.locator(".compagnon li", has_text="Autre à valider")
        carte.locator(".co-actions .primaire").tap()
        page.locator("dialog .dlg-actions .primaire").tap()
        expect(page.locator(".co-retour-geste.ko")).to_contain_text("panne")
        expect(page.locator(".compagnon li", has_text="Autre à valider")).to_have_count(1)
    finally:
        ctx.close()


def test_travail_epingle_et_chat(navigateur, poste):
    """Jalon 3 : seules les tâches épinglées sur l'appareil paraissent dans « Travail en cours » ; chacune ouvre son chat."""
    _monde(poste)
    ctx = navigateur.new_context(viewport={"width": 412, "height": 839}, is_mobile=True, has_touch=True)
    page = ctx.new_page()
    try:
        page.goto(poste.url + "/#travail")
        expect(page.locator(".compagnon.travail .vide")).to_contain_text("Aucune tâche épinglée")
        expect(page.locator("#barre-basse [data-tel=accueil]")).to_have_attribute("aria-current", "page")

        page.goto(poste.url + "/#compagnon")
        page.locator(".compagnon .co-ligne:has(.co-dossier)", has_text="C1").tap()   # casquette, puis projet
        page.locator(".compagnon .co-ligne:has(.co-dossier) .co-titre", has_text=re.compile(r"^Co$")).tap()
        page.locator(".compagnon .tr-ligne", has_text="Tâche Compagnon").locator(".tr-pin").tap()
        page.locator(".co-travail").tap()
        expect(page.locator(".compagnon.travail .co-liste li")).to_have_count(1)
        expect(page.locator(".compagnon.travail .co-liste")).to_contain_text("Tâche Compagnon")
        expect(page.locator(".compagnon.travail .co-liste")).not_to_contain_text("Question Compagnon")

        page.locator(".compagnon.travail .co-ligne").tap()
        expect(page.locator(".tr-tete .co-titre")).to_have_text("Tâche Compagnon")
        page.locator(".tr-saisie textarea").fill("Bonjour depuis le téléphone")
        page.locator(".tr-saisie button[type=submit]").tap()
        expect(page.locator(".tr-conv")).to_contain_text("Bonjour depuis le téléphone", timeout=8000)
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")

        # Retrait : l'étoile du chat retire la tâche de la liste.
        page.locator(".tr-tete .tr-pin").tap()
        page.locator(".tr-tete .co-retour").tap()
        expect(page.locator(".compagnon.travail .vide")).to_be_visible()
    finally:
        ctx.close()


def test_recentes_du_compagnon_sans_routine_avec_statut_en_clair(navigateur, poste):
    """INV-RECENT-2 à 390×844 : même sélection que la vue (routine exclue), statut lisible sur chaque ligne."""
    _ECRITS.append(poste.vault / "Projets" / "C1-Cs")  # projet à part : rien ne reste pour les autres scénarios
    univers.ecrire(poste.vault, "Projets/C1-Cs/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Cs\n---\n")
    marque = "etiquettes: [recent]\ncreated: 2027-01-1{}\n"
    univers.ecrire(poste.vault, "Projets/C1-Cs/taches/cs-vieille.md", univers.tache("Suivi ancien", extra=marque.format(1)))
    univers.ecrire(poste.vault, "Projets/C1-Cs/taches/cs-attente.md", univers.tache("Suivi attend", statut="retour-humain", extra=marque.format(5)))
    univers.ecrire(poste.vault, "Projets/C1-Cs/taches/cs-routine.md", univers.tache("Suivi routine", extra=marque.format(9) + "nature: routine\n"))
    ctx = navigateur.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, locale="fr-FR")
    page = ctx.new_page()
    try:
        page.goto(poste.url + "/#compagnon")
        lignes = page.locator("[data-id=co-recentes] [data-id=co-recente]")
        expect(lignes.filter(has_text="Suivi routine")).to_have_count(0)
        expect(lignes.filter(has_text="Suivi attend")).to_have_count(1)
        suivis = lignes.locator(".co-titre").all_text_contents()
        assert [x for x in suivis if x.startswith("Suivi")] == ["Suivi attend", "Suivi ancien"]
        expect(lignes.filter(has_text="Suivi attend")).to_contain_text("Attend votre réponse")
        expect(lignes.filter(has_text="Suivi ancien")).to_contain_text("À faire")
    finally:
        ctx.close()


def test_accueil_liste_les_taches_recentes_entre_en_cours_et_arbre(navigateur, poste):
    univers.ecrire(poste.vault, "Projets/C1-Co/contexte.md", "---\ntype: contexte\ncasquette: C1-Pro\nnom: Co\n---\n")
    for i in range(9):
        univers.ecrire(poste.vault, f"Projets/C1-Co/taches/co-r{i}.md", univers.tache(f"Récente {i}", extra="etiquettes: [recent]\nupdated: 2026-11-0{i + 1}\n"))
    ctx = navigateur.new_context(viewport={"width": 412, "height": 839}, is_mobile=True, has_touch=True, locale="fr-FR")
    page = ctx.new_page()
    try:
        page.goto(poste.url + "/#compagnon")
        section = page.locator("[data-id=co-recentes]")
        expect(section.locator("h3")).to_contain_text("Récentes")
        expect(section.locator("[data-id=co-recente]")).to_have_count(8)  # 9 récentes : les 8 premières
        expect(section.locator("[data-id=co-recente]").first).to_contain_text("Récente 8")  # la plus récente d'abord
        titres = page.locator(".compagnon h3").all_text_contents()
        ordre = [next(i for i, x in enumerate(titres) if m in x) for m in ("En cours", "Récentes", "Projets et tâches")]
        assert ordre == sorted(ordre)
        section.locator("[data-id=co-recentes-tout]").tap()
        expect(page).to_have_url(re.compile(r"#etiquette=recent"))
    finally:
        ctx.close()


def test_epingle_affiche_statut_et_suit_la_fin_sans_recharger(navigateur, poste):
    """Une tâche épinglée montre son statut (liste et chat), mis à jour en direct quand l'arbre change — bureau et téléphone."""
    univers.ecrire(poste.vault, "Projets/C1-Co/taches/co-statut.md", univers.tache("Statut Épinglée", statut="en-cours"))
    for largeur, hauteur, mobile in ((1366, 768, False), (412, 839, True)):
        ctx = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, is_mobile=mobile, has_touch=True, locale="fr-FR")
        page = ctx.new_page()
        try:
            # Remise en cours (la passe précédente l'a terminée) : une tâche finie sort de l'arbre.
            page.request.post(poste.url + "/api/taches/co-statut/statut", headers={"X-Orchestrateur": "1"}, data={"statut": "en-cours"})
            page.goto(poste.url + "/#travail")
            # Épinglage par l'identifiant de l'instantané (même réglage que l'étoile du compagnon).
            page.evaluate("""async () => {
              const j = await (await fetch('/api/compagnon/instantane')).json();
              const n = j.arbre.find((x) => x.titre === 'Statut Épinglée');
              localStorage.setItem('orch.compagnon.epingles', JSON.stringify([n.id]));
            }""")
            page.reload()
            expect(page.locator(".compagnon.travail .co-liste .tr-statut")).to_contain_text("En cours", timeout=8000)
            page.locator(".compagnon.travail .co-ligne").tap()
            expect(page.locator(".tr-tete .tr-statut")).to_contain_text("En cours")
            # L'agent a fini (statut retour au vault) : l'en-tête suit sans rechargement de la page.
            # Le geste passe par le serveur (il publie « arbre », comme la fin d'un tour) ; un écrit direct du vault ne l'annonce pas.
            page.evaluate("""async () => {
              const id = JSON.parse(localStorage.getItem('orch.compagnon.epingles'))[0];
              await fetch('/api/taches/' + id + '/statut', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Orchestrateur': '1' }, body: JSON.stringify({ statut: 'fait' }) });
            }""")
            expect(page.locator(".tr-tete .tr-statut")).to_contain_text("Terminé", timeout=30000)
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.locator(".tr-tete .tr-pin").tap()   # nettoyage du réglage de l'appareil
        finally:
            ctx.close()


# 1093×560 et 911×467 : le même écran, zoom à 125 % et 150 % ; la barre y replie ses pastilles dans « Menu », qui s'allonge.
@pytest.mark.parametrize("largeur,hauteur", [(1366, 700), (1093, 560), (911, 467)])
def test_menu_reglages_visible_avec_huit_epingles(navigateur, poste, largeur, hauteur):
    """Régression : avec 8 épingles, le menu tient dans la fenêtre ; Réglages reste visible et cliquable."""
    ids = [f"co-menu-{i}" for i in range(8)]
    for i, identifiant in enumerate(ids):
        univers.ecrire(poste.vault, f"Projets/C1-Co/taches/{identifiant}.md", univers.tache(f"Menu Épinglée {i}", statut="en-cours"))
    ctx = navigateur.new_context(viewport={"width": largeur, "height": hauteur}, locale="fr-FR")
    page = ctx.new_page()
    try:
        page.goto(poste.url + "/#travail")
        page.evaluate("(ids) => localStorage.setItem('orch.compagnon.epingles', JSON.stringify(ids))", ids)
        page.reload()
        expect(page.locator(".compagnon.travail .tr-ligne")).to_have_count(8)
        page.locator("#btn-menu").click()
        reglages = page.locator("#btn-reglages")
        expect(reglages).to_be_visible()
        box = reglages.bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= hauteur, box
        menu = page.locator("#b-menu").bounding_box()
        assert menu["x"] >= 0 and menu["y"] + menu["height"] <= hauteur, menu
        reglages.click()
        expect(page.locator("body")).to_have_class(re.compile(r"vue-reglages"))
    finally:
        ctx.close()
