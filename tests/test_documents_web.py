"""Documents liés, liens internet (INV-DOCS-1) : règle des espaces de travail (`documents_web`), liens cités dans la fiche,
les traces et les messages, outil web de l'agent, lien ajouté à la main, ouverture dans le navigateur du poste."""

import pytest

from goldenbrain import documents_web, fiches, resultat
from conftest import ecrire, tache_md
from test_documents import ALPHA, H, claude, client, jouer, moteur, par_nom, releve, releve_direct  # noqa: F401 (fixtures)

SHAREPOINT = "https://contoso.sharepoint.com/sites/Projet/Documents%20partages/Plan%20de%20charge.xlsx"


# --- règle pure ---------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("brut, attendu", [
    (SHAREPOINT + "?web=1&sig=SECRET", "https://contoso.sharepoint.com/sites/Projet/Documents%20partages/Plan%20de%20charge.xlsx"),
    ("https://docs.google.com/spreadsheets/d/abc/edit?usp=sharing&access_token=T", "https://docs.google.com/spreadsheets/d/abc/edit"),
    ("https://drive.google.com/open?id=F1&authuser=0", "https://drive.google.com/open?id=F1"),
    ("https://u:mdp\x40www.notion.so/Page-123#ancre", "https://www.notion.so/Page-123"),
    ("https://contoso.sharepoint.com/_layouts/15/login.aspx", None),          # page de connexion
    ("https://contoso.sharepoint.com/search?q=budget", None),                # recherche
    ("https://github.com/x/y/blob/main/README.md", "https://github.com/x/y/blob/main/README.md"),
    ("https://notion.so/cdn/bundle.css", None),                              # ressource statique
    ("https://exemple.org/page", None),                                      # hors espaces de travail
    ("ftp://docs.google.com/x", None),
])
def test_normaliser_retient_les_espaces_de_travail_et_retire_jetons(brut, attendu):
    assert documents_web.normaliser(brut) == attendu


def test_titre_domaine_et_extraction_sans_doublon():
    assert documents_web.title(SHAREPOINT) == "Plan de charge.xlsx"
    assert documents_web.title("https://www.notion.so/Page-123") == "Page-123"
    assert documents_web.domaine(SHAREPOINT) == "contoso.sharepoint.com"
    texte = f"Voir [le plan]({SHAREPOINT}) puis {SHAREPOINT}?sig=2, et https://exemple.org/x."
    assert documents_web.extract(texte) == [documents_web.normaliser(SHAREPOINT)]


# --- liens dans la fiche (Résultat) et la fiche entière ---------------------------------------------------------
def test_lien_cite_dans_la_fiche_entre_au_releve(client, racine):
    fiche = racine / ALPHA / "taches" / "mere.md"
    corps = f"\n{fiches.DEBUT}\n- **Résultat** : plan rédigé dans {SHAREPOINT}?sig=abc\n{fiches.FIN}\n"
    fiche.write_text(fiche.read_text("utf-8") + corps, encoding="utf-8")
    x = par_nom(releve(client))["Plan de charge.xlsx"]
    assert x["chemin"] == documents_web.normaliser(SHAREPOINT)
    assert x["web"] is True and x["domaine"] == "contoso.sharepoint.com" and x["existe"] is None
    assert x["nature"] == "cite"


# --- traces et outil web de l'agent -----------------------------------------------------------------------------
def test_trace_avec_lien_web_entre_au_registre(client, racine):
    fiche = racine / ALPHA / "taches" / "mere.md"
    fiche.write_text(fiche.read_text("utf-8") + f"\n## Traces\n- 2026-12-11 10:00 — partagé — `{SHAREPOINT}`\n", encoding="utf-8")
    assert "Plan de charge.xlsx" in par_nom(releve(client))


def test_outil_web_de_l_agent_consigne_le_lien(moteur, faux):
    jouer(moteur, faux, [claude(("WebFetch", {"url": SHAREPOINT + "?sig=TOKEN"}))])
    entrees = releve_direct(moteur, "mere")["documents"]
    assert any(x["chemin"] == documents_web.normaliser(SHAREPOINT) and x["web"] for x in entrees)


# --- lien ajouté à la main : accepté, refusé s'il n'est pas un espace de travail ----------------------------------
def test_lier_un_lien_a_la_main(client):
    r = client.post("/api/documents/lier", json={"tache": "mere", "chemin": SHAREPOINT + "?sig=X"}, headers=H)
    assert r.status_code == 200, r.text
    assert par_nom(r.json())["Plan de charge.xlsx"]["nature"] == "manuel"
    r = client.post("/api/documents/lier", json={"tache": "mere", "chemin": "https://exemple.org/page"}, headers=H)
    assert r.status_code == 400


# --- ouverture : navigateur du poste, jamais lecture du fichier ---------------------------------------------------
def test_ouvrir_un_lien_passe_par_le_navigateur(client, moteur, monkeypatch):
    ouverts = []
    monkeypatch.setattr(resultat, "ouvrir_systeme", lambda c, url=False: ouverts.append((c, url)))
    client.post("/api/documents/lier", json={"tache": "mere", "chemin": SHAREPOINT}, headers=H)
    url = documents_web.normaliser(SHAREPOINT)
    r = client.post("/api/documents/ouvrir", json={"de": "mere", "chemin": url}, headers=H)
    assert r.status_code == 200, r.text
    assert ouverts == [(url, True)]
