"""Lecteur de fichiers : registre des formats, validation des chemins, isolement du HTML, refus distant et d'agent."""

import os
import sys

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, config_cles, lecteur, livrables, resultat
from goldenbrain.config import Config
from goldenbrain.config_distant import ConfigDistant, ConfigExecuteurs
from goldenbrain.config_lecteur import ConfigLecteur
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Invalide
from conftest import ecrire, tache_md

H = {"X-Orchestrateur": "1"}
LOCAL = "http://127.0.0.1:8399"


@pytest.fixture
def moteur(config, vault, faux, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/chantier.md", tache_md(titre="Chantier"))
    ecrire(racine, "Projets/C1-Alpha/notes/rapport.md", "---\ntype: note\n---\n\n# Rapport\n\n| a | b |\n|---|---|\n| 1 | 2 |\n")
    ecrire(racine, "Projets/C1-Alpha/notes/page.html", "<h1>Bonjour</h1><script>document.title='x'</script>")
    ecrire(racine, "Projets/C1-Alpha/notes/budget.docx", "PK\x03\x04binaire")
    ecrire(racine, "Projets/C1-Alpha/notes/script.sh", "#!/bin/sh\necho hop\n")
    lecteur.vider_cache()
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur):
    with TestClient(api.creer_app(config, moteur), base_url=LOCAL) as c:
        yield c


@pytest.fixture
def ouvertures(monkeypatch):
    vus = []
    monkeypatch.setattr(resultat, "ouvrir_systeme", lambda cible, url=False: vus.append(cible))
    monkeypatch.setattr(lecteur, "_application", lambda p: "Éditeur")
    return vus


def test_registre_formats(racine):
    r = ConfigLecteur()
    assert lecteur.mode_de(r, "md") == ("lecteur", "md")
    assert lecteur.mode_de(r, "html") == ("lecteur", "html")
    assert lecteur.mode_de(r, "png") == ("lecteur", "image")
    assert lecteur.mode_de(r, "docx")[0] == "application"
    assert lecteur.mode_de(r, "zip")[0] == "application"
    assert lecteur.mode_de(r, "")[0] == "lecteur"
    assert lecteur.mode_de(ConfigLecteur(application=["md"]), "md")[0] == "application"
    assert lecteur.mode_de(ConfigLecteur(lecteur=["docx"]), "docx") == ("lecteur", "texte")
    with pytest.raises(ValueError):
        ConfigLecteur(lecteur=["md"], application=["md"])


def test_md_html_docx_modes(client):
    base = "/api/lecteur/info"
    assert client.get(base, params={"chemin": "Projets/C1-Alpha/notes/rapport.md"}).json()["genre"] == "md"
    assert client.get(base, params={"chemin": "Projets/C1-Alpha/notes/page.html"}).json()["genre"] == "html"
    docx = client.get(base, params={"chemin": "Projets/C1-Alpha/notes/budget.docx"}).json()
    assert docx["mode"] == "application" and docx["application"] is True


def test_traversee_refusee(client):
    r = client.get("/api/lecteur/info", params={"chemin": "../../etc/passwd"})
    assert r.status_code == 400


def test_hors_racines_refuse_et_jamais_servi(client, tmp_path):
    dehors = tmp_path / "dehors.txt"
    dehors.write_text("secret", encoding="utf-8")
    for route in ("info", "page", "brut"):
        r = client.get(f"/api/lecteur/{route}", params={"chemin": str(dehors)})
        assert r.status_code == 403, route
        assert "secret" not in r.text


@pytest.mark.skipif(sys.platform == "win32", reason="lien symbolique : droits Windows")
def test_lien_symbolique_vers_l_exterieur_refuse(client, racine, tmp_path):
    dehors = tmp_path / "dehors.txt"
    dehors.write_text("secret", encoding="utf-8")
    os.symlink(dehors, racine / "Projets/C1-Alpha/notes/lien.txt")
    assert client.get("/api/lecteur/page", params={"chemin": "Projets/C1-Alpha/notes/lien.txt"}).status_code == 403


def test_dossier_ajoute_dans_reglages_devient_lisible(client, config, tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "a.txt").write_text("bonjour", encoding="utf-8")
    assert client.get("/api/lecteur/page", params={"chemin": str(d / "a.txt")}).status_code == 403
    config.lecteur = ConfigLecteur(dossiers=[str(d)])
    lecteur.vider_cache()
    assert client.get("/api/lecteur/page", params={"chemin": str(d / "a.txt")}).json()["texte"] == "bonjour"


def test_livrable_declare_hors_racines_est_lisible(client, tmp_path):
    f = tmp_path / "livre.txt"
    f.write_text("fait", encoding="utf-8")
    assert client.get("/api/lecteur/page", params={"chemin": str(f)}).status_code == 403
    client.post("/api/taches/chantier/livrables", json={"cible": str(f), "type": "fichier"}, headers=H)
    lecteur.vider_cache()
    assert client.get("/api/lecteur/page", params={"chemin": str(f)}).json()["texte"] == "fait"


def test_page_partielle_et_suite(client, racine):
    lignes = "".join(f"ligne {i}\n" for i in range(60000))
    ecrire(racine, "Projets/C1-Alpha/notes/gros.log", lignes)
    p = "Projets/C1-Alpha/notes/gros.log"
    a = client.get("/api/lecteur/page", params={"chemin": p}).json()
    assert a["suite"] and a["texte"].endswith("\n") and a["fin"] < a["taille"]
    b = client.get("/api/lecteur/page", params={"chemin": p, "debut": a["fin"]}).json()
    assert b["texte"].startswith("ligne ") and b["debut"] == a["fin"]
    assert (a["texte"] + b["texte"]).startswith(lignes[:len(a["texte"])])


def test_html_isole_sans_script_ni_origine(client):
    r = client.get("/api/lecteur/brut", params={"chemin": "Projets/C1-Alpha/notes/page.html"})
    csp = r.headers["content-security-policy"]
    assert r.status_code == 200 and "sandbox" in csp and "allow-scripts" not in csp and "allow-same-origin" not in csp
    assert "default-src 'none'" in csp and "script-src" not in csp and "img-src  data:" in csp
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["content-type"].startswith("text/html")
    externe = client.get("/api/lecteur/brut", params={"chemin": "Projets/C1-Alpha/notes/page.html", "externe": True})
    assert "img-src * data:" in externe.headers["content-security-policy"] and "script" not in externe.headers["content-security-policy"]


def test_brut_refuse_un_md(client):
    assert client.get("/api/lecteur/brut", params={"chemin": "Projets/C1-Alpha/notes/rapport.md"}).status_code == 400


def test_ouvrir_docx_au_poste(client, ouvertures):
    r = client.post("/api/lecteur/ouvrir", json={"chemin": "Projets/C1-Alpha/notes/budget.docx"}, headers=H)
    assert r.status_code == 200 and "Éditeur" in r.json()["message"]
    assert ouvertures[-1].endswith("budget.docx")


def test_un_script_ne_se_lance_jamais(client, ouvertures):
    r = client.post("/api/lecteur/ouvrir", json={"chemin": "Projets/C1-Alpha/notes/script.sh"}, headers=H)
    assert r.status_code == 200 and not ouvertures[-1].endswith("script.sh")
    assert ouvertures[-1].endswith("notes")


def test_lien_vers_un_dossier_l_ouvre_dans_l_explorateur(client, ouvertures):
    i = client.get("/api/lecteur/info", params={"chemin": "Projets/C1-Alpha/notes"}).json()
    assert i["mode"] == "dossier" and i["application"] is True
    assert client.get("/api/lecteur/page", params={"chemin": "Projets/C1-Alpha/notes"}).status_code == 400
    r = client.post("/api/lecteur/dossier", json={"chemin": "Projets/C1-Alpha/notes"}, headers=H)
    assert r.status_code == 200 and ouvertures[-1].endswith("notes")


def test_dossier_hors_racines_refuse(client, tmp_path, ouvertures):
    assert client.get("/api/lecteur/info", params={"chemin": str(tmp_path)}).status_code == 403
    assert client.post("/api/lecteur/dossier", json={"chemin": str(tmp_path)}, headers=H).status_code == 403
    assert not ouvertures


def test_chemin_en_tilde_vaut_le_dossier_personnel(client, config, tmp_path, monkeypatch):
    d = tmp_path / "maison" / "docs"
    d.mkdir(parents=True)
    (d / "a.txt").write_text("bonjour", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path / "maison"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "maison"))
    config.lecteur = ConfigLecteur(dossiers=[str(d)])
    lecteur.vider_cache()
    assert client.get("/api/lecteur/page", params={"chemin": "~/docs/a.txt"}).json()["texte"] == "bonjour"


def test_agent_ne_peut_pas_ouvrir_une_application(client, ouvertures):
    for tete in ({"X-Orch-Tache": "chantier"}, {"X-Orch-Jeton": "x"}):
        r = client.post("/api/lecteur/ouvrir", json={"chemin": "Projets/C1-Alpha/notes/budget.docx"}, headers={**H, **tete})
        assert r.status_code == 403
        r = client.post("/api/lecteur/dossier", json={"chemin": "Projets/C1-Alpha/notes/budget.docx"}, headers={**H, **tete})
        assert r.status_code == 403
    assert not ouvertures


def test_reglages_ecrits_et_valides(client, config, tmp_path):
    config.chemin = tmp_path / "config.toml"
    r = client.put("/api/lecteur/reglages", json={"dossiers": ["C:\\Docs"], "lecteur": [], "application": ["md"]}, headers=H)
    assert r.status_code == 200 and r.json()["registre"]["md"] == "application"
    assert config_cles.lire(config.chemin)["lecteur"]["dossiers"] == ["C:\\Docs"]  # nommage interne (INV-CONFIG-1)
    assert client.put("/api/lecteur/reglages", json={"lecteur": ["x y"]}, headers=H).status_code == 400


# --- appareil distant ------------------------------------------------------------------------------
def test_distant_lit_le_vault_jamais_l_application(config, vault, faux, racine, tmp_path):
    from test_appareils import ECOUTE, appairer
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    ecrire(racine, "Projets/C1-Alpha/taches/chantier.md", tache_md(titre="Chantier"))
    ecrire(racine, "Projets/C1-Alpha/notes/n.md", "# N\n")
    dehors = tmp_path / "hors.txt"
    dehors.write_text("x", encoding="utf-8")
    lecteur.vider_cache()
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    tel = appairer(app)
    assert tel.get("/api/lecteur/page", params={"chemin": "Projets/C1-Alpha/notes/n.md"}).json()["texte"].startswith("# N")
    assert tel.get("/api/lecteur/page", params={"chemin": str(dehors)}).status_code == 403
    for chemin in ("ouvrir", "dossier"):
        assert tel.post(f"/api/lecteur/{chemin}", json={"chemin": "Projets/C1-Alpha/notes/n.md"}, headers=H).status_code == 403
    assert tel.put("/api/lecteur/reglages", json={"dossiers": [str(tmp_path)]}, headers=H).status_code == 403


# --- livrables déclarés : le disque n'est interrogé qu'une fois --------------------------------------------------
def _declare(client, path):
    r = client.post("/api/taches/chantier/livrables", json={"cible": str(path), "type": "fichier"}, headers=H)
    assert r.status_code == 201, r.text
    lecteur.vider_cache()


def test_les_livrables_declares_ne_sont_pas_relus_a_chaque_releve(client, moteur, tmp_path, monkeypatch):
    """Un livrable rangé sur un disque réseau : un accès au premier relevé, aucun aux suivants."""
    f = tmp_path / "reseau" / "livre.txt"
    f.parent.mkdir()
    f.write_text("fait", encoding="utf-8")
    _declare(client, f)
    seen, lstat, stat = [], os.lstat, os.stat

    def spy(real):
        def call(p, *a, **k):
            if str(p).startswith(str(f.parent)):
                seen.append(str(p))
            return real(p, *a, **k)
        return call
    monkeypatch.setattr(os, "lstat", spy(lstat))
    monkeypatch.setattr(os, "stat", spy(stat))
    assert f in lecteur._racines(moteur, False)[1] and seen
    seen.clear()
    lecteur._cache.clear()  # relevé périmé (30 s)
    assert f in lecteur._racines(moteur, False)[1] and not seen


@pytest.mark.skipif(sys.platform == "win32", reason="lien symbolique : droits Windows")
def test_livrable_declare_par_un_lien_se_lit_aussi_par_son_chemin_reel(client, tmp_path):
    """L'interface reprend le chemin réel rendu par `info` pour demander les pages suivantes."""
    f, link = tmp_path / "reel.txt", tmp_path / "lien.txt"
    f.write_text("fait", encoding="utf-8")
    os.symlink(f, link)
    _declare(client, link)
    real = client.get("/api/lecteur/info", params={"chemin": str(link)}).json()["chemin"]
    assert real == str(f)
    assert client.get("/api/lecteur/page", params={"chemin": real}).json()["texte"] == "fait"


def test_declarer_un_fichier_ignore_du_vault_ne_l_ouvre_pas(client, moteur, racine):
    ecrire(racine, "Projets/C1-Alpha/.git/config.txt", "jeton")
    t = racine / "Projets/C1-Alpha/taches/chantier.md"
    t.write_text(t.read_text(encoding="utf-8") + f"\n## Traces\n- 2026-12-12 — lu — `{racine}/Projets/C1-Alpha/.git/config.txt`\n", encoding="utf-8")
    lecteur.vider_cache()
    r = client.get("/api/lecteur/page", params={"chemin": "Projets/C1-Alpha/.git/config.txt"})
    assert r.status_code == 403 and "jeton" not in r.text


def test_declared_files_lit_les_trois_sources_sans_toucher_au_disque(moteur, racine, monkeypatch):
    t = racine / "Projets/C1-Alpha/taches/chantier.md"
    livrables.declarer(moteur.vault, "chantier", "/reseau/a.txt", type_="fichier")
    t.write_text(t.read_text(encoding="utf-8") + "\n## Traces\n- 2026-12-12 — rendu — `/reseau/b.txt`, [[Note]], `/reseau/../c.txt`, `relatif/d.txt`\n", encoding="utf-8")
    moteur.vault.index()
    monkeypatch.setattr(os, "lstat", lambda p, *a, **k: pytest.fail(f"disque interrogé : {p}"))
    assert livrables.declared_files(moteur.vault, "chantier") == {os.path.normpath("/reseau/a.txt"), os.path.normpath("/reseau/b.txt")}


# --- listage d'un dossier (tranche 1 de l'explorateur) ------------------------------------------------------------
def _vide(racine, rel):
    d = racine / rel
    d.mkdir(parents=True, exist_ok=True)
    return d


def test_lister_dossier_montre_dossiers_puis_fichiers_sans_les_ignores(client, racine):
    d = _vide(racine, "Projets/C1-Alpha/liste")
    (d / "sous").mkdir()
    (d / ".git").mkdir()
    (d / "node_modules").mkdir()
    (d / "b.md").write_text("b", encoding="utf-8")
    (d / "A.txt").write_text("a", encoding="utf-8")
    r = client.get("/api/lecteur/dossier", params={"chemin": "Projets/C1-Alpha/liste"})
    assert r.status_code == 200, r.text
    corps = r.json()
    assert corps["nom"] == "liste" and corps["tronque"] is False
    assert [(e["nom"], e["type"]) for e in corps["entries"]] == [("sous", "dossier"), ("A.txt", "fichier"), ("b.md", "fichier")]
    fichier = corps["entries"][1]
    assert fichier["ext"] == "txt" and fichier["taille"] == 1 and fichier["mode"] in {"lecteur", "application"}


@pytest.mark.skipif(sys.platform == "win32", reason="lien symbolique : droits Windows")
def test_lister_dossier_exclut_les_liens_symboliques(client, racine, tmp_path):
    d = _vide(racine, "Projets/C1-Alpha/liens")
    cible = tmp_path / "hors.txt"
    cible.write_text("secret", encoding="utf-8")
    (d / "lien.txt").symlink_to(cible)
    (d / "reel.txt").write_text("ok", encoding="utf-8")
    noms = [e["nom"] for e in client.get("/api/lecteur/dossier", params={"chemin": "Projets/C1-Alpha/liens"}).json()["entries"]]
    assert noms == ["reel.txt"]


@pytest.mark.skipif(sys.platform == "win32", reason="lien symbolique : droits Windows")
def test_dossier_lien_vers_l_exterieur_refuse_403(client, racine, tmp_path):
    ext = tmp_path / "ext"
    ext.mkdir()
    (ext / "x.txt").write_text("x", encoding="utf-8")
    d = _vide(racine, "Projets/C1-Alpha/sortie")
    (d / "vers_ext").symlink_to(ext, target_is_directory=True)
    r = client.get("/api/lecteur/dossier", params={"chemin": "Projets/C1-Alpha/sortie/vers_ext"})
    assert r.status_code == 403 and "x.txt" not in r.text


def test_lister_refuse_traversee_400(client):
    assert client.get("/api/lecteur/dossier", params={"chemin": "Projets/../.."}).status_code == 400


def test_lister_hors_racine_403(client):
    assert client.get("/api/lecteur/dossier", params={"chemin": "/"}).status_code == 403


def test_lister_un_fichier_400_pas_un_dossier(client):
    assert client.get("/api/lecteur/dossier", params={"chemin": "Projets/C1-Alpha/notes/rapport.md"}).status_code == 400


def test_lister_dossier_absent_404(client):
    assert client.get("/api/lecteur/dossier", params={"chemin": "Projets/C1-Alpha/fantome"}).status_code == 404


def test_lister_dossier_ignore_refuse_403(client, racine):
    _vide(racine, "Projets/C1-Alpha/depot/.git")
    assert client.get("/api/lecteur/dossier", params={"chemin": "Projets/C1-Alpha/depot/.git"}).status_code == 403


def test_lister_coupe_au_plafond_et_le_dit(moteur, racine, monkeypatch):
    d = _vide(racine, "Projets/C1-Alpha/long")
    for i in range(3):
        (d / f"f{i}.txt").write_text("x", encoding="utf-8")
    monkeypatch.setattr(lecteur, "MAX_ENTRIES", 2)
    corps = lecteur.lister(moteur, "Projets/C1-Alpha/long")
    assert corps["tronque"] is True and len(corps["entries"]) == 2


def test_lister_distant_ne_sort_pas_du_vault(moteur, racine, tmp_path):
    _vide(racine, "Projets/C1-Alpha/distant")
    assert lecteur.lister(moteur, "Projets/C1-Alpha/distant", distant=True)["nom"] == "distant"
    hors = tmp_path / "hors"
    hors.mkdir()
    with pytest.raises(Exception):
        lecteur.lister(moteur, str(hors), distant=True)
