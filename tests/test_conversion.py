"""INV-CONVERSION-1 : « Transformer en projet » / « Transformer en tâche » — sur place, conversation gardée,
tout ou rien, projet non vide et tâche occupée refusés, frontmatter de l'utilisateur intact (INV-VAULT-1)."""

import pathlib

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, conversion, fiches, pilotage
from goldenbrain.moteur import Moteur
from conftest import ecrire
from test_demi_verrou import occuper_moteur

H = {"X-Orchestrateur": "1"}
ALPHA = "Projets/C1-Alpha"
TOUCHEES = ("parent", "projet", "casquette", "updated", "nature", "pilote")
MERE = ("---\r\n# note de l'utilisateur\r\ntype: tache\r\nstatut: a-faire\r\ninconnue:   valeur  libre\r\n"
        "alimente:\r\n  - \"[[autre]]\"\r\nvoir_aussi: \"[[enfant]]\"\r\nsession: s-42\r\n---\r\n\r\n"
        "# Mère\r\n\r\nLa description de la mère.\r\n")


@pytest.fixture(autouse=True)
def sous_projets(config):
    config.vault.taches.append("Projets/*/*/taches/*.md")


@pytest.fixture
def client(config, vault, faux):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url="http://127.0.0.1:8399") as c:
        yield c


def tete_hors(texte: str, cles=TOUCHEES) -> list[str]:
    tete = fiches.decouper(texte)[0]
    return [x for x in tete if not x.startswith(tuple(f"{k}:" for k in cles))]


def trouver(noeuds, ident):
    for n in noeuds:
        if n["id"] == ident:
            return n
        if x := trouver(n["enfants"], ident):
            return x
    return None


def test_aller_sous_taches_rattachees_conversation_liens_et_titre_gardes(client, vault, racine):
    p = ecrire(racine, f"{ALPHA}/taches/mere.md", MERE)
    avant = fiches.lire(p)
    r = client.post("/api/taches/mere/en-projet", headers=H)
    assert r.status_code == 200, r.text
    rel = r.json()["conteneur"]
    assert rel == f"{ALPHA}/Mere"
    t = vault.tache("mere")
    assert t.chemin == racine / rel / "taches" / "mere.md"  # même fichier : session, journal, documents
    assert t.fm["session"] == "s-42" and t.fm["alimente"] == ["[[autre]]"] and t.fm["voir_aussi"] == "[[enfant]]"
    assert t.fm["nature"] == "pilotage" and t.fm["pilote"] == rel
    assert pilotage.trouver(vault, rel) == "mere"  # la conversation du projet est celle de la tâche
    assert tete_hors(fiches.lire(t.chemin)) == tete_hors(avant)  # octet pour octet hors clés touchées
    # Le bloc N1 s'intercale entre le H1 et la description (ontologie v3, format unique).
    corps_mere = fiches.lire(t.chemin)
    assert f"# Mère\r\n\r\n{fiches.SYNTHESIS_START}\r\n" in corps_mere
    assert corps_mere.endswith(f"{fiches.SYNTHESIS_END}\r\n\r\nLa description de la mère.\r\n")
    ctx = fiches.lire(racine / rel / "contexte.md")
    assert "nom: Mère" in ctx and "La description de la mère." in ctx and "Issu de la tâche [[mere]]" in ctx
    projet = trouver(client.get("/api/arbre?toutes=1").json()["noeuds"], rel)
    assert projet["titre"] == "Mère" and [n["id"] for n in projet["enfants"]] == ["enfant"]
    assert vault.tache("enfant").conteneur == rel and "parent" not in vault.tache("enfant").fm
    assert vault.tache("petit").conteneur == rel and vault.tache("petit").fm["parent"] == "enfant"
    assert trouver(client.get("/api/arbre?toutes=1").json()["noeuds"], ALPHA)["enfants"][0]["id"] == rel


def test_retour_projet_vide_devient_tache_de_son_parent(client, vault, racine):
    ecrire(racine, "Projets/C1-Alpha/Lot/contexte.md", "---\ntype: contexte\nnom: Lot\n---\n\n# Lot\n\nPérimètre du lot.\n")
    assert trouver(client.get("/api/arbre?toutes=1").json()["noeuds"], f"{ALPHA}/Lot")["vide"] is True
    r = client.post("/api/conteneurs/en-tache", headers=H, json={"conteneur": f"{ALPHA}/Lot"})
    assert r.status_code == 200, r.text
    t = vault.tache(r.json()["tache"]["id"])
    assert t.titre == "Lot" and t.conteneur == ALPHA and "Périmètre du lot." in fiches.lire(t.chemin)
    assert not (racine / ALPHA / "Lot").exists()


def test_aller_retour_rend_la_meme_tache(client, vault, racine):
    p = ecrire(racine, f"{ALPHA}/taches/seule.md", MERE.replace("# Mère", "# Seule"))
    avant = fiches.lire(p)
    rel = client.post("/api/taches/seule/en-projet", headers=H).json()["conteneur"]
    r = client.post("/api/conteneurs/en-tache", headers=H, json={"conteneur": rel})
    assert r.status_code == 200 and r.json()["tache"]["id"] == "seule"
    apres = fiches.lire(p)  # revenue à sa place d'origine, sans `nature` ni `pilote`
    assert tete_hors(apres) == tete_hors(avant) and "nature:" not in apres and "pilote:" not in apres
    assert apres.count("La description de la mère.") == 1 and vault.tache("seule").titre == "Seule"
    assert not (racine / rel).exists()


def test_retour_refuse_si_enfants_ou_autres_fichiers(client, vault, racine):
    rel = client.post("/api/taches/mere/en-projet", headers=H).json()["conteneur"]
    r = client.post("/api/conteneurs/en-tache", headers=H, json={"conteneur": rel})
    assert r.status_code == 409 and "Mère" in r.json()["detail"]
    assert (racine / rel / "contexte.md").is_file() and vault.tache("enfant").conteneur == rel
    ecrire(racine, "Projets/Vide/contrat.pdf", "x")
    r = client.post("/api/conteneurs/en-tache", headers=H, json={"conteneur": "Projets/Vide"})
    assert r.status_code == 409 and (racine / "Projets/Vide/contexte.md").is_file()


def test_refus_si_agent_au_travail(client, vault, racine):
    occuper_moteur(client.app.state.moteur, "enfant")  # une descendante occupée suffit (INV-VERROU-2 : boucle vivante)
    avant = sorted(x.as_posix() for x in racine.rglob("*"))
    r = client.post("/api/taches/mere/en-projet", headers=H)
    assert r.status_code == 409 and "« Enfant »" in r.json()["detail"] and "occupee" not in r.json()
    assert sorted(x.as_posix() for x in racine.rglob("*")) == avant
    client.app.state.moteur.etats.pop("enfant"); client.app.state.moteur.boucles.pop("enfant")
    ecrire(racine, f"{ALPHA}/taches/seule.md", MERE)
    rel = client.post("/api/taches/seule/en-projet", headers=H).json()["conteneur"]
    occuper_moteur(client.app.state.moteur, "seule", "en_file")
    r = client.post("/api/conteneurs/en-tache", headers=H, json={"conteneur": rel})
    assert r.status_code == 409 and "« Mère »" in r.json()["detail"] and "occupee" not in r.json()
    assert vault.tache("seule").fm["nature"] == "pilotage"


def test_doublon_de_nom_refuse_sans_rien_ecrire(client, racine):
    ecrire(racine, f"{ALPHA}/MERE/contexte.md", "---\nnom: MERE\n---\n")
    avant = fiches.lire(racine / ALPHA / "taches/mere.md")
    r = client.post("/api/taches/mere/en-projet", headers=H)
    assert r.status_code == 409 and r.json()["existant"] == f"{ALPHA}/MERE"
    assert fiches.lire(racine / ALPHA / "taches/mere.md") == avant


def test_retour_echec_tardif_restaure_tout(client, vault, racine, monkeypatch):
    p = ecrire(racine, f"{ALPHA}/taches/seule.md", MERE)
    rel = client.post("/api/taches/seule/en-projet", headers=H).json()["conteneur"]
    ctx, octets = racine / rel / "contexte.md", (racine / rel / "taches/seule.md").read_bytes()
    avant = ctx.read_bytes()
    def refus(self):
        raise OSError("occupé")
    monkeypatch.setattr(pathlib.Path, "rmdir", refus)
    with pytest.raises(OSError):
        conversion.en_tache(client.app.state.moteur, rel)
    assert ctx.read_bytes() == avant and (racine / rel / "taches/seule.md").read_bytes() == octets
    assert not p.exists() and vault.tache("seule").conteneur == rel
