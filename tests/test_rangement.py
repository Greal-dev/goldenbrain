"""Créer un projet, déplacer une note ou un document : sans perte, sans écrasement, liens suivis."""
import os

import pytest

from gb import cli
from gb.cerveau import Conflit, Confirmation, Erreur, Interdit, Introuvable
from test_executions import GRENIER, appel, miroir_indexe

X = {"X-GB": "1"}


def photo(racine):
    return {p.relative_to(racine).as_posix(): p.read_bytes() for p in racine.rglob("*") if p.is_file()}


# --- Projet ---------------------------------------------------------------------------

def test_creer_un_projet_pose_un_dossier_et_sa_fiche(app, serveur):
    app.cfg["cerveau"]["gabarit_projet"] = {"type": "contexte", "created": "{date}"}
    avant = photo(app.cerveau.racine)
    corps = {"niveau": "Maison", "nom": "Été à  Nantes", "objectif": "Préparer le séjour."}
    assert appel(serveur, "POST", "projet", corps)[0] == 403                     # sans l'en-tête
    code, r = appel(serveur, "POST", "projet", corps, X)
    assert (code, r) == (200, {"chemin": "Maison/Ete-a-Nantes", "nom": "Ete-a-Nantes"})
    apres = photo(app.cerveau.racine)
    assert set(apres) - set(avant) == {"Maison/Ete-a-Nantes/AGENTS.md"} and avant.items() <= apres.items()
    fiche = apres["Maison/Ete-a-Nantes/AGENTS.md"].decode()
    assert fiche.startswith("---\ntype: contexte\ncreated: 20") and "# Été à Nantes\n\n## Objectif\n\nPréparer le séjour.\n" in fiche
    assert app.cerveau.creer_tache("Maison/Ete-a-Nantes", "Réserver")["niveau"] == "Maison/Ete-a-Nantes"


def test_noms_sans_ligature_perdue(app):
    from gb import rangement
    assert rangement.creer_projet(app.cerveau, "Maison", "Œuvre et cœur")["nom"] == "Oeuvre-et-coeur"
    assert app.cerveau.creer_tache("Maison", "Relire l'œuvre")["id"].endswith("-relire-l-oeuvre.md")
    assert app.cerveau.creer_note("Maison", "Idées pour l’œuvre")["chemin"] == "Maison/idees-pour-l-oeuvre.md"


@pytest.mark.parametrize("niveau, nom, refus", [
    ("Maison", "jardin", Conflit), ("Maison", " ", Erreur), ("Maison", "../..", Erreur), ("Maison", "Tâches", Erreur),
    ("Maison", "node_modules", Erreur), ("Nulle-Part", "X", Introuvable), ("../dehors", "X", Interdit),
    ("Maison/taches", "X", Introuvable)])
def test_projet_refuse_sans_rien_creer(app, niveau, nom, refus):
    from gb import rangement
    avant = sorted(app.cerveau.racine.parent.rglob("*"))
    with pytest.raises(refus):
        rangement.creer_projet(app.cerveau, niveau, nom)
    assert sorted(app.cerveau.racine.parent.rglob("*")) == avant


# --- Note -----------------------------------------------------------------------------

def test_deplacer_une_note_fait_suivre_ses_liens_et_rien_d_autre(app, serveur):
    r = app.cerveau.racine
    (r / "Travail/note.md").write_bytes(
        b"[[Maison/Jardin/plan]] [[Maison/Jardin/plan.md|le plan]] ![[Maison/Jardin/plan#Haie]]\r\n"
        b"[[Maison/Jardin/plan-b]] Maison/Jardin/plan [[plan]] \xff\n")
    (r / "Travail/historique.md").write_text("- vu dans [[Maison/Jardin/plan]]\n", "utf-8")
    os.utime(r / "Travail/note.md", (1_700_000_000, 1_700_000_000))
    avant = photo(r)
    code, x = appel(serveur, "POST", "deplacement", {"chemin": "Maison/Jardin/plan.md", "niveau": "Travail"}, X)
    assert (code, x["chemin"], x["origine"], x["liens"]) == (200, "Travail/plan.md", "Maison/Jardin", 3)
    apres = photo(r)
    assert apres.pop("Travail/plan.md") == avant.pop("Maison/Jardin/plan.md")
    assert apres.pop("Travail/note.md") == (
        b"[[Travail/plan]] [[Travail/plan.md|le plan]] ![[Travail/plan#Haie]]\r\n"
        b"[[Maison/Jardin/plan-b]] Maison/Jardin/plan [[plan]] \xff\n")
    avant.pop("Travail/note.md")
    assert apres == avant                                                        # l'historique compris
    assert (r / "Travail/note.md").stat().st_mtime == 1_700_000_000              # pas une activité
    # le retour rétablit tout
    appel(serveur, "POST", "deplacement", {"chemin": "Travail/plan.md", "dossier": "Maison/Jardin"}, X)
    assert b"[[Maison/Jardin/plan#Haie]]" in (r / "Travail/note.md").read_bytes()


def test_note_ni_ecrasee_ni_perdue(app):
    ex, r = app.executions, app.cerveau.racine
    (r / "Travail/plan.md").write_text("# Autre plan\n", "utf-8")
    (r / "Maison/locataires").mkdir()
    (r / "Maison/locataires/x.md").write_text("# X\n", "utf-8")
    app.cfg["hygiene"]["proteges"] = ["*/locataires/*"]
    avant = photo(r)
    for chemin, niveau, refus in (
            ("Maison/Jardin/plan.md", "Travail", Conflit), ("Maison/Jardin/plan.md", "Maison/Jardin", Erreur),
            ("Maison/Jardin/plan.md", "../dehors", Interdit), ("Maison/Jardin/plan.md", "Maison/taches", Introuvable),
            ("AGENTS.md", "Travail", Erreur), (GRENIER, "Travail", Erreur), ("Maison/absente.md", "Travail", Introuvable),
            ("Maison/locataires/x.md", "Travail", Confirmation)):
        with pytest.raises(refus):
            ex.deplacer_fichier(chemin, niveau=niveau)
        assert photo(r) == avant, chemin
    assert ex.deplacer_fichier("Maison/locataires/x.md", niveau="Travail", confirmer=True)["chemin"] == "Travail/x.md"


def test_liens_vers_une_tache_deplacee(app):
    r = app.cerveau.racine
    (r / "Travail/note.md").write_text("voir [[Maison/taches/grenier|le grenier]]\n", "utf-8")
    x = app.executions.deplacer_tache("grenier", "Travail")
    assert (x["origine"], x["liens"]) == ("Maison", 1)
    assert (r / "Travail/note.md").read_text("utf-8") == "voir [[Travail/taches/grenier|le grenier]]\n"


# --- Document -------------------------------------------------------------------------

def test_document_en_ligne_va_dans_les_documents_du_projet(app, serveur):
    miroir, cer = miroir_indexe(app), app.cerveau
    cer.index.relever(0)
    corps = {"chemin": "Maison/Documents/bail.pdf", "source": "miroir:0", "niveau": "Travail"}
    code, x = appel(serveur, "POST", "deplacement", corps, X)
    assert (code, x["chemin"], x["source"]) == (200, "Travail/Documents/bail.pdf", "miroir:0")
    assert (miroir / x["chemin"]).read_text("utf-8") == "x" and not (miroir / corps["chemin"]).exists()
    # l'affichage suit sans nouveau relevé, et survit à un redémarrage
    assert [d["nom"] for d in cer.documents("Travail", "Documents")["documents"]] == ["bail.pdf"]
    assert cer.documents("Maison", "Documents")["documents"] == []
    # dossier précis, puis retour
    y = app.executions.deplacer_fichier(x["chemin"], "miroir:0", dossier="Maison/Documents/Photos")
    assert y["origine"] == "Travail/Documents" and (miroir / "Maison/Documents/Photos/bail.pdf").exists()
    app.executions.deplacer_fichier(y["chemin"], "miroir:0", dossier=x["origine"], vers="miroir:0")
    assert (miroir / corps["chemin"]).exists()


def test_document_du_cerveau_vers_un_dossier_en_ligne_et_retour(app):
    miroir, cer, ex = miroir_indexe(app), app.cerveau, app.executions
    cer.index.relever(0)
    (cer.racine / "Maison/photo.png").write_bytes(b"\x89png")
    x = ex.deplacer_fichier("Maison/photo.png", dossier="Maison/Documents/Photos")
    assert x["source"] == "miroir:0" and (miroir / x["chemin"]).read_bytes() == b"\x89png"
    assert not (cer.racine / "Maison/photo.png").exists() and not (cer.racine / "Maison/Documents").exists()
    y = ex.deplacer_fichier(x["chemin"], x["source"], dossier=x["origine"], vers="cerveau")
    assert (cer.racine / y["chemin"]).read_bytes() == b"\x89png" and not (miroir / x["chemin"]).exists()
    assert ex.deplacer_fichier("Maison/photo.png", niveau="Travail")["chemin"] == "Travail/photo.png"


def test_document_ni_ecrase_ni_sorti_du_cerveau(app):
    miroir, ex = miroir_indexe(app), app.executions
    app.cerveau.index.relever(0)
    (miroir / "Travail/Documents").mkdir(parents=True)
    (miroir / "Travail/Documents/bail.pdf").write_text("autre", "utf-8")
    avant = photo(app.tmp / "miroir"), photo(app.cerveau.racine)
    bail = "Maison/Documents/bail.pdf"
    for chemin, source, lieu, refus in (
            (bail, "miroir:0", {"niveau": "Travail"}, Conflit), (bail, "miroir:0", {"niveau": "Maison"}, Erreur),
            (bail, "miroir:0", {"dossier": "../../x"}, Interdit), (bail, "miroir:0", {"dossier": "Maison/taches"}, Erreur),
            (bail, "miroir:0", {"dossier": "Maison/.cache"}, Erreur), (bail, "miroir:7", {"niveau": "Travail"}, Erreur),
            (bail, "poste", {"niveau": "Travail"}, Erreur), (bail, "miroir:0", {"niveau": "Nulle-Part"}, Introuvable),
            ("Maison/comptes.csv", "cerveau", {"niveau": "Travail"}, Confirmation)):
        with pytest.raises(refus):
            ex.deplacer_fichier(chemin, source, **lieu)
        assert (photo(app.tmp / "miroir"), photo(app.cerveau.racine)) == avant, (chemin, lieu)


def test_deplacement_sans_destination_ou_a_distance_refuse(app, serveur):
    from gb import distant
    assert appel(serveur, "POST", "deplacement", {"chemin": "Travail/note.md"}, X)[0] == 400
    with pytest.raises(Interdit):
        distant.autoriser(app, "POST", "deplacement", {}, {"chemin": "Travail/note.md", "niveau": "Maison"})
    with pytest.raises(Interdit):
        distant.autoriser(app, "POST", "projet", {}, {"niveau": "Maison", "nom": "X"})


def test_commande_reconnait_tache_note_et_document(app):
    assert cli._fichier_a_deplacer(app.cerveau, "Travail/note.md") == {"chemin": "Travail/note.md", "source": "cerveau"}
    assert cli._fichier_a_deplacer(app.cerveau, GRENIER) is None and cli._fichier_a_deplacer(app.cerveau, "grenier") is None
    miroir_indexe(app)
    app.cerveau.index.relever(0)
    assert cli._fichier_a_deplacer(app.cerveau, "Maison/Documents/bail.pdf")["source"] == "miroir:0"


def test_routine_creee_avec_une_sous_tache_par_occurrence(app, serveur):
    corps = {"niveau": "Maison", "titre": "Relever les compteurs", "routine": "mensuel 5 09:00", "occurrence": "tache"}
    code, t = appel(serveur, "POST", "tache", corps, X)
    assert (code, t["routine_active"], app.cerveau.tache(t["id"])["occurrence"]) == (200, True, "tache")
    assert appel(serveur, "POST", "tache", {**corps, "routine": "tous les mardis"}, X)[0] == 400
