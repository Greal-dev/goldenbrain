"""INV-CONSIGNES-2 : arborescence des skills (famille → skill → fichiers) — dépliage, fil d'Ariane, filtre, clavier ARIA `tree`,
lien profond (#consignes=<skill>/<fichier>) après rechargement, état de dépliage mémorisé, largeur mobile. Poste factice
(`ORCH_ACCUEIL_HOME`) ; le serveur est partagé : le dossier `.claude` est retiré à la fin."""

import shutil

import pytest
from playwright.sync_api import expect

A, B = "sk-arbre-a", "sk-arbre-b"
RANG = "> .sk-rang"


@pytest.fixture
def poste(serveur, tmp_path):
    claude = serveur.home / ".claude"
    clone = tmp_path / "clone" / "skills"
    for fam, nom, role in [("general", A, "Premier skill"), ("autre", B, "Second skill beta")]:
        d = clone / fam / nom
        (d / "references").mkdir(parents=True)
        (d / "scripts").mkdir()
        (d / "SKILL.md").write_text(f"---\nname: {nom}\ndescription: {role}\n---\n# Titre de {nom}\n", encoding="utf-8")
        (d / "references" / "guide.md").write_text(f"# Guide detaille de {nom}\n", encoding="utf-8")
        (d / "scripts" / "run.sh").write_text("echo ok\n", encoding="utf-8")
        (d / "notes.md").write_text("# Notes\n", encoding="utf-8")
        (claude / "skills").mkdir(parents=True, exist_ok=True)
        (claude / "skills" / nom).symlink_to(d, target_is_directory=True)
    yield claude
    shutil.rmtree(claude, ignore_errors=True)


def noeud(page, ident, **attrs):
    sel = "".join(f'[data-{k}="{v}"]' for k, v in attrs.items())
    return page.locator(f'[data-id="{ident}"]{sel}')


def ouvrir_ecran(page, hash_=""):
    page.set_viewport_size({"width": 1366, "height": 768})
    page.goto(page.url_serveur + "/#consignes" + hash_)
    expect(page.locator('[data-id="cs-skills"]')).to_be_visible()


def test_deplier_famille_skill_fichier_et_fil_ariane(page, serveur, poste):
    ouvrir_ecran(page)
    famille, skill = noeud(page, "cs-famille", famille="general"), noeud(page, "cs-skill", nom=A)
    expect(famille).to_have_attribute("aria-expanded", "false")
    expect(skill).to_be_hidden()
    famille.locator(RANG).click()
    expect(famille).to_have_attribute("aria-expanded", "true")
    expect(famille.locator('[data-id="cs-famille-nb"]')).to_have_text("(1)")
    expect(skill.locator(".sk-role")).to_have_text("Premier skill")
    skill.locator(RANG).click()
    contenu = page.locator('[data-id="sk-contenu"]')
    expect(contenu.locator('[data-id="md-rendu"]')).to_contain_text(f"Titre de {A}")  # INV-MDVUE-1 : mis en forme d'abord
    expect(skill).to_have_attribute("aria-selected", "true")
    fichiers = skill.locator('[data-id="cs-fichier"]')
    assert fichiers.first.get_attribute("data-rel") == "SKILL.md"  # SKILL.md en tête, puis sous-dossiers, puis le reste
    expect(skill.locator('[role="treeitem"][data-noeud$="/references"]')).to_have_attribute("aria-expanded", "false")
    skill.locator('[data-noeud$="/references"] > .sk-rang').click()
    noeud(page, "cs-skill", nom=A).locator('[data-rel="references/guide.md"]').click()
    expect(contenu.locator('[data-id="md-rendu"]')).to_contain_text(f"Guide detaille de {A}")
    segments = contenu.locator('[data-id="sk-ariane-seg"]')
    expect(segments).to_have_text(["general", A, "references", "guide.md"])
    segments.nth(1).click()  # le skill : son SKILL.md
    expect(contenu.locator('[data-id="md-rendu"]')).to_contain_text(f"Titre de {A}")
    segments = contenu.locator('[data-id="sk-ariane-seg"]')
    segments.first.click()  # la famille : le focus revient sur son nœud
    expect(famille).to_be_focused()
    page.locator('[data-id="cs-tout_replier"]').click()
    expect(famille).to_have_attribute("aria-expanded", "false")
    page.locator('[data-id="cs-tout_deplier"]').click()
    expect(skill.locator('[data-noeud$="/scripts"]')).to_have_attribute("aria-expanded", "true")
    expect(noeud(page, "cs-skill", nom=A).locator('[data-rel="scripts/run.sh"]')).to_be_visible()
    assert not page.erreurs, page.erreurs


def test_filtre_deplie_surligne_et_echap_vide(page, serveur, poste):
    ouvrir_ecran(page)
    champ = page.locator('[data-id="cs-recherche"]')
    champ.fill("beta")
    expect(noeud(page, "cs-famille", famille="general")).to_be_hidden()
    autre = noeud(page, "cs-famille", famille="autre")
    expect(autre).to_have_attribute("aria-expanded", "true")  # famille d'un résultat : dépliée d'office
    expect(autre.locator("mark")).to_have_text("beta")
    expect(autre.locator('[data-id="cs-famille-nb"]')).to_have_text("(1/1)")
    champ.fill("zzz")
    expect(page.locator('[data-id="cs-aucun"]')).to_be_visible()
    champ.press("Escape")
    expect(champ).to_have_value("")
    expect(noeud(page, "cs-famille", famille="general")).to_be_visible()
    expect(autre).to_have_attribute("aria-expanded", "false")  # le dépliage d'office n'est pas retenu
    assert not page.erreurs, page.erreurs


def test_clavier_fleches_entree_et_roles_aria(page, serveur, poste):
    ouvrir_ecran(page)
    expect(page.locator('[data-id="cs-arbre-ul"][role="tree"]')).to_have_count(1)
    famille = noeud(page, "cs-famille", famille="autre")  # « autre » précède « general »
    page.locator('[data-id="cs-famille"]').first.focus()
    expect(famille).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(famille).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("ArrowDown")
    skill = noeud(page, "cs-skill", nom=B)
    expect(skill).to_be_focused()
    page.keyboard.press("ArrowRight")  # déplie le skill
    expect(skill).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("ArrowDown")
    expect(skill.locator('[data-rel="SKILL.md"]')).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator('[data-id="sk-contenu"] [data-id="md-rendu"]')).to_contain_text(f"Titre de {B}")
    expect(skill.locator('[data-rel="SKILL.md"]')).to_have_attribute("aria-selected", "true")
    page.keyboard.press("ArrowLeft")  # feuille : retour au skill
    expect(skill).to_be_focused()
    page.keyboard.press("ArrowLeft")  # skill déplié : se replie
    expect(skill).to_have_attribute("aria-expanded", "false")
    page.keyboard.press("ArrowUp")
    expect(famille).to_be_focused()
    assert not page.erreurs, page.erreurs


def test_lien_profond_et_depliage_memorise_apres_rechargement(page, serveur, poste):
    ouvrir_ecran(page)
    noeud(page, "cs-famille", famille="general").locator(RANG).click()
    noeud(page, "cs-skill", nom=A).locator(RANG).click()
    noeud(page, "cs-skill", nom=A).locator('[data-noeud$="/references"] > .sk-rang').click()
    noeud(page, "cs-skill", nom=A).locator('[data-rel="references/guide.md"]').click()
    expect(page.locator('[data-id="sk-contenu"] [data-id="md-rendu"]')).to_contain_text(f"Guide detaille de {A}")
    assert page.evaluate("() => decodeURIComponent(location.hash)") == f"#consignes={A}/references/guide.md"
    page.reload()
    expect(page.locator('[data-id="sk-contenu"] [data-id="md-rendu"]')).to_contain_text(f"Guide detaille de {A}")
    fichier = noeud(page, "cs-skill", nom=A).locator('[data-rel="references/guide.md"]')
    expect(fichier).to_be_visible()  # arbre déplié jusqu'au nœud
    expect(fichier).to_have_attribute("aria-selected", "true")
    expect(noeud(page, "cs-famille", famille="autre")).to_have_attribute("aria-expanded", "false")  # état mémorisé, le reste reste replié
    page.goto(page.url_serveur + f"/#consignes={B}%2FSKILL.md")  # lien partagé : autre famille, autre skill
    page.reload()
    expect(page.locator('[data-id="sk-contenu"] [data-id="md-rendu"]')).to_contain_text(f"Titre de {B}")
    expect(noeud(page, "cs-skill", nom=B)).to_have_attribute("aria-expanded", "true")
    assert not page.erreurs, page.erreurs


def test_disposition_etroite_arbre_au_dessus(page, serveur, poste):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(page.url_serveur + f"/#consignes={A}%2FSKILL.md")
    expect(page.locator('[data-id="sk-contenu"] [data-id="md-rendu"]')).to_contain_text(f"Titre de {A}")
    arbre = page.locator('[data-id="cs-skills"]').bounding_box()
    contenu = page.locator('[data-id="sk-contenu"]').bounding_box()
    assert arbre["y"] + arbre["height"] <= contenu["y"] + 1, (arbre, contenu)
    assert page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1")
    assert not page.erreurs, page.erreurs
