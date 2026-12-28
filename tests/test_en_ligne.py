"""Dossiers présents seulement en ligne : niveaux à part entière, créés au premier geste. Fichiers favoris."""
from datetime import datetime

import pytest

from gb import cli, rangement
from gb.cerveau import Conflit, Confirmation, Erreur, Interdit, Introuvable
from test_executions import appel, miroir_indexe

X = {"X-GB": "1"}
PHOTOS = "Maison/Documents/Photos"


@pytest.fixture
def en_ligne(app):
    miroir = miroir_indexe(app)
    for rel in ("Maison/Archives/vieux.pdf", "Maison/taches/fiche.pdf"):
        (miroir / rel).parent.mkdir(parents=True, exist_ok=True)
        (miroir / rel).write_text("x", "utf-8")
    app.cerveau._ignorer.add("Archives")
    app.cerveau.index.relever(0)
    app.cerveau.invalider()
    return miroir


def dossiers(app):
    return {p.relative_to(app.cerveau.racine).as_posix() for p in app.cerveau.racine.rglob("*")}


def test_lire_un_dossier_en_ligne_ne_cree_rien(app, serveur, en_ligne):
    avant = dossiers(app)
    d = app.cerveau.documents("Maison", "Documents")["dossiers"]
    assert d == [{"nom": "Photos", "sous": "Documents/Photos", "niveau": True}]
    code, n = appel(serveur, "GET", "niveau?chemin=" + PHOTOS)
    assert (code, n["nom"], n["en_ligne"], n["documents_total"], n["taches"]) == (200, "Photos", True, 1, [])
    assert appel(serveur, "GET", "niveau?chemin=Maison/Documents")[1]["documents_total"] == 2
    code, c = appel(serveur, "GET", "conversation?cible=d:" + PHOTOS)
    assert (code, c["evenements"]) == (200, [])
    app.executions.message("d:" + PHOTOS, "/aide")
    assert dossiers(app) == avant


def test_premier_message_cree_le_dossier_et_lance_l_agent(app, en_ligne):
    avant = dossiers(app)
    assert app.executions.message("d:" + PHOTOS, "Bonjour", attendre=True)["ok"]
    assert dossiers(app) - avant == {"Maison/Documents", PHOTOS}
    evs = app.executions.conversation("d:" + PHOTOS)["evenements"]
    assert [e["texte"] for e in evs if e["t"] == "utilisateur"] == ["Bonjour"] and len(evs) > 1
    assert app.cerveau.niveau(PHOTOS)["en_ligne"] is False
    assert app.cerveau.documents(PHOTOS)["documents"][0]["nom"] == "facade.jpg"         # toujours visibles


def test_tache_note_et_projet_adoptent_le_dossier(app, en_ligne):
    c = app.cerveau
    assert c.creer_tache("Maison/Jardin/Plans", "Mesurer")["niveau"] == "Maison/Jardin/Plans"
    assert c.creer_note("Hors", "Idée")["chemin"] == "Hors/idee.md"
    assert rangement.creer_projet(c, "Maison/Documents", "Été")["chemin"] == "Maison/Documents/Ete"
    assert c.deplacer_tache("tailler", PHOTOS) == {"Maison/Jardin/taches/tailler.md": PHOTOS + "/taches/tailler.md"}


def test_dossier_inconnu_ignore_ou_reserve_refuse(app, en_ligne):
    avant = dossiers(app)
    for rel, refus in (("Maison/Archives", Introuvable), ("Maison/taches", None), ("Inconnu", Introuvable),
                       ("../miroir/Hors", Interdit), (".git", Introuvable)):
        if refus is None:       # existe ici : c'est le dossier des tâches, pas un niveau
            assert not app.cerveau.dossier_en_ligne(rel)
            continue
        with pytest.raises(refus):
            app.executions.message("d:" + rel, "Bonjour")
        with pytest.raises(refus):
            app.cerveau.creer_note(rel, "Essai")
    assert [d["niveau"] for d in app.cerveau.documents("Maison")["dossiers"] if d["nom"] == "Archives"] == [False]
    assert dossiers(app) == avant


# --- Favoris --------------------------------------------------------------------------

def test_favoris_marquer_retrouver_retirer(app, serveur, en_ligne):
    corps = {"chemin": "Maison/Documents/bail.pdf", "source": "miroir:0", "favori": True}
    assert appel(serveur, "POST", "favori", corps)[0] == 403                     # sans l'en-tête
    contenu = (app.cerveau.racine / "Travail/note.md").read_bytes()
    assert appel(serveur, "POST", "favori", corps, X)[0] == 200
    appel(serveur, "POST", "favori", corps, X)                                   # deux fois : une seule entrée
    appel(serveur, "POST", "favori", {"chemin": "Travail/note.md", "favori": True}, X)
    f = appel(serveur, "GET", "favoris")[1]["fichiers"]
    assert [(x["nom"], x["note"], x["absent"]) for x in f] == [("note", True, False), ("bail.pdf", False, False)]
    assert (app.cerveau.racine / "Travail/note.md").read_bytes() == contenu
    appel(serveur, "POST", "favori", {**corps, "favori": False}, X)
    assert [x["chemin"] for x in appel(serveur, "GET", "favoris")[1]["fichiers"]] == ["Travail/note.md"]


def test_favori_suit_son_fichier_et_signale_sa_disparition(app, en_ligne):
    app.favoris.marquer("Maison/Documents/bail.pdf", "miroir:0")
    app.favoris.marquer("Travail/note.md")
    app.executions.deplacer_fichier("Maison/Documents/bail.pdf", "miroir:0", niveau="Travail")
    app.executions.deplacer_fichier("Travail/note.md", niveau="Maison")
    assert [(x["chemin"], x["absent"]) for x in app.favoris.liste()["fichiers"]] == [
        ("Maison/note.md", False), ("Travail/Documents/bail.pdf", False)]
    (app.cerveau.racine / "Maison/note.md").unlink()
    assert app.favoris.liste()["fichiers"][0]["absent"]
    app.favoris.marquer("Maison/note.md", oui=False)
    assert len(app.favoris.liste()["fichiers"]) == 1


def test_favori_refuse_tache_inconnu_et_hors_du_cerveau(app, en_ligne):
    for args, refus in ((("Maison/taches/grenier.md",), Erreur), (("absent.pdf",), Introuvable),
                        (("../secret",), Interdit), (("x", "miroir:9"), Erreur), (("Maison/Documents/rien.pdf", "miroir:0"), Introuvable)):
        with pytest.raises(refus):
            app.favoris.marquer(*args)
    assert app.favoris.liste() == {"fichiers": []}


def test_favoris_en_commande(app, monkeypatch, capsys):
    cfg = app.tmp / "config.toml"
    cfg.write_text(f"[cerveau]\nracine = '{app.cerveau.racine}'\n[serveur]\nport = 9\n", "utf-8")
    monkeypatch.setenv("GB_CONFIG", str(cfg))
    assert not cli.main(["favori", "Travail/note.md"]) and not cli.main(["favoris"])
    assert capsys.readouterr().out == "Favori : Travail/note.md\nTravail/note.md\n"
    assert not cli.main(["favori", "Travail/note.md", "--non"]) and app.favoris.liste() == {"fichiers": []}


# --- Suppression d'un fichier --------------------------------------------------

@pytest.fixture
def corbeille(app, monkeypatch):
    monkeypatch.setattr("gb.executions.shutil.which", lambda nom: None)       # corbeille du dossier d'état
    return lambda: sorted(p.name.split("-", 2)[2] for p in (app.tmp / "etat/corbeille").glob("*"))


def test_supprimer_une_note_et_un_document_en_ligne(app, serveur, en_ligne, corbeille):
    c, bail = app.cerveau, {"chemin": "Maison/Documents/bail.pdf", "source": "miroir:0"}
    app.favoris.marquer("Travail/note.md")
    app.favoris.marquer(**bail)
    avant = dossiers(app)
    assert appel(serveur, "POST", "suppression", bail)[0] == 403 and (en_ligne / bail["chemin"]).exists()   # sans l'en-tête
    assert appel(serveur, "POST", "suppression", bail, X)[0] == 200
    assert appel(serveur, "POST", "suppression", {"chemin": "Travail/note.md"}, X)[0] == 200
    assert avant - dossiers(app) == {"Travail/note.md"} and corbeille() == ["bail.pdf", "note.md"]
    assert not (en_ligne / bail["chemin"]).exists() and (en_ligne / "Maison/comptes.csv").exists()
    assert [d["nom"] for d in c.documents("Maison", "Documents")["documents"]] == []       # sans attendre le relevé
    assert app.favoris.liste() == {"fichiers": []}
    assert appel(serveur, "POST", "suppression", bail, X)[0] == 404


@pytest.mark.parametrize("source", ["cerveau", "miroir:0"])
def test_supprimer_retire_les_deux_exemplaires(app, en_ligne, corbeille, source):
    for racine in (app.cerveau.racine, en_ligne):
        (racine / "Maison/plan.txt").write_text("x", "utf-8")
    app.cerveau.index.relever(0)
    app.executions.supprimer_fichier("Maison/plan.txt", source)
    assert not (app.cerveau.racine / "Maison/plan.txt").exists() and not (en_ligne / "Maison/plan.txt").exists()
    assert corbeille() == ["plan.txt", "plan.txt"]


def test_corbeille_garde_deux_homonymes_jetes_au_meme_instant(app, corbeille, monkeypatch):
    class Horloge(datetime):
        now = classmethod(lambda cls, tz=None: cls(2026, 12, 28, 12))
    monkeypatch.setattr("gb.executions.datetime", Horloge)
    for contenu in ("un", "deux"):
        p = app.cerveau.racine / "Maison/plan.txt"
        p.write_text(contenu, "utf-8")
        app.executions._corbeille(p)
    assert corbeille() == ["plan.txt", "plan.txt"]
    assert {p.read_text("utf-8") for p in (app.tmp / "etat/corbeille").glob("*")} == {"un", "deux"}


def test_suppression_refusee(app, en_ligne, corbeille):
    c = app.cerveau
    (c.racine / "Maison/AGENTS.md").write_text("x", "utf-8")
    (c.racine / "Maison/lien.txt").symlink_to(c.racine / "Travail/note.md")
    (c.racine / "Maison/base.kdbx").write_text("x", "utf-8")
    app.cfg["hygiene"]["proteges"] = ["*.kdbx"]
    avant, loin = dossiers(app), {p for p in en_ligne.rglob("*")}
    for args, refus in ((("Maison/taches/grenier.md",), Erreur), (("Maison/AGENTS.md",), Erreur), (("Maison/lien.txt",), Erreur),
                        (("Maison/base.kdbx",), Confirmation), (("Maison",), Introuvable), (("../secret",), Interdit),
                        (("x", "miroir:9"), Erreur), (("etc/hosts", "poste"), Interdit)):
        with pytest.raises(refus):
            app.executions.supprimer_fichier(*args)
    assert dossiers(app) == avant and {p for p in en_ligne.rglob("*")} == loin and corbeille() == []
    app.executions.supprimer_fichier("Maison/base.kdbx", confirmer=True)
    assert corbeille() == ["base.kdbx"]


def test_montage_en_ligne_sans_corbeille_locale(app, en_ligne, corbeille, monkeypatch):
    monkeypatch.setattr("gb.executions._corbeille_en_ligne", lambda p: p.is_relative_to(en_ligne))
    app.executions.supprimer_fichier("Maison/Documents/bail.pdf", "miroir:0")
    assert not (en_ligne / "Maison/Documents/bail.pdf").exists() and corbeille() == []


def test_un_agent_ne_supprime_pas_de_fichier(app, monkeypatch, capsys, corbeille):
    cfg = app.tmp / "config.toml"
    cfg.write_text(f"[cerveau]\nracine = '{app.cerveau.racine}'\n[serveur]\nport = 9\n", "utf-8")
    monkeypatch.setenv("GB_CONFIG", str(cfg))
    monkeypatch.setenv("GB_CIBLE", "d:Travail")
    assert cli.main(["supprimer", "Travail/note.md"]) == 1 and (app.cerveau.racine / "Travail/note.md").exists()
    monkeypatch.delenv("GB_CIBLE")
    assert not cli.main(["supprimer", "Travail/note.md"]) and not (app.cerveau.racine / "Travail/note.md").exists()


# --- Un site rangé comme un fichier -----------------------------------------------------

def test_lien_liste_favori_et_ouvert_comme_un_document(app, serveur, monkeypatch):
    r = appel(serveur, "POST", "site", {"dossier": "Maison", "titre": "Suivi des loyers", "adresse": " https://exemple.fr/locatif?a=1&b=2 "}, X)
    assert r[0] == 200 and r[1]["chemin"] == "Maison/suivi-des-loyers.url"
    doc = next(d for d in appel(serveur, "GET", "documents?chemin=Maison")[1]["documents"] if d["nom"] == "suivi-des-loyers.url")
    assert doc["lien"] == doc["url"] == "https://exemple.fr/locatif?a=1&b=2"
    assert appel(serveur, "GET", "texte?chemin=" + r[1]["chemin"])[1]["lien"] == doc["lien"]
    appel(serveur, "POST", "favori", {"chemin": r[1]["chemin"], "favori": True}, X)
    f = appel(serveur, "GET", "favoris")[1]["fichiers"][0]
    assert (f["nom"], f["lien"], f["note"], f["absent"]) == ("suivi-des-loyers", doc["lien"], False, False)
    lances = []
    app.cfg["cerveau"]["ouvrir"] = ["ouvre", "{chemin}"]
    monkeypatch.setattr("gb.cerveau.subprocess.Popen", lambda commande, **_: lances.append(commande[-1]))
    app.cerveau.ouvrir(r[1]["chemin"])
    assert lances == [doc["lien"]]                      # le navigateur reçoit l'adresse, pas le fichier
    app.executions.deplacer_fichier(r[1]["chemin"], niveau="Travail")
    assert app.favoris.liste()["fichiers"][0]["lien"] == doc["lien"]
    with pytest.raises(Conflit):
        app.cerveau.creer_lien("Travail", "Suivi des loyers", "https://autre.fr")


def test_lien_seulement_vers_un_site(app, monkeypatch):
    for adresse in ("", "exemple.fr", "file:///etc/passwd", "javascript:alert(1)", "https://", "https://a b", "https://a.fr\nURL=file:///x", "--help"):
        with pytest.raises(Erreur):
            app.cerveau.creer_lien("Maison", "Essai", adresse)
    app.cfg["cerveau"]["ouvrir"] = ["ouvre", "{chemin}"]
    monkeypatch.setattr("gb.cerveau.subprocess.Popen", lambda *a, **k: pytest.fail("rien ne s'ouvre"))
    p = app.cerveau.racine / "Maison/piege.url"
    for contenu in ("[InternetShortcut]\nURL=file:///etc/passwd\n", "URL=https://sans-section.fr\n", ""):
        p.write_text(contenu, "utf-8")
        assert not next(d for d in app.cerveau.documents("Maison")["documents"] if d["nom"] == "piege.url")["lien"]
        with pytest.raises(Erreur):
            app.cerveau.ouvrir("Maison/piege.url")
    p.write_bytes("\ufeff[InternetShortcut]\r\nIconIndex=0\r\nURL=https://windows.fr/é\r\n".encode())     # raccourci fait sous Windows
    assert app.cerveau.documents("Maison")["documents"][-1]["lien"] == "https://windows.fr/é"
