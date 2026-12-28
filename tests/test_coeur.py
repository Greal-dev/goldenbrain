"""Invariants du cœur : écriture chirurgicale, registre, confinement, hiérarchie, routines."""
import os
from datetime import datetime

import pytest

from gb import frontmatter as fmr
from gb import routines
from gb.cerveau import Conflit, Erreur, Interdit
from conftest import TACHE


# --- Écriture chirurgicale ---------------------------------------------------

def test_definir_ne_touche_qu_une_ligne():
    apres = fmr.definir(TACHE, "statut", "fait")
    avant_l, apres_l = TACHE.split("\n"), apres.split("\n")
    assert len(avant_l) == len(apres_l)
    differentes = [(a, b) for a, b in zip(avant_l, apres_l) if a != b]
    assert differentes == [("statut: a-faire", "statut: fait")]


def test_definir_ajoute_retire_et_protege_les_valeurs_speciales():
    t = fmr.definir(TACHE, "routine", "0 8 * * 1")
    assert fmr.lire(t)["routine"] == "0 8 * * 1"
    assert 'routine: "0 8 * * 1"' in t
    assert fmr.definir(t, "routine", None) == TACHE
    assert fmr.lire(fmr.definir(TACHE, "x", "a: b"))["x"] == "a: b"


def test_definir_conserve_les_fins_de_ligne_windows_et_les_listes():
    source = "---\r\ntags:\r\n  - a\r\n  - b\r\nstatut: x\r\n---\r\ncorps\r\n"
    t = fmr.definir(source, "statut", "y")
    assert t == source.replace("statut: x", "statut: y")
    assert fmr.lire(t)["tags"] == ["a", "b"]


def test_fichier_sans_frontmatter():
    assert fmr.definir("# Titre\n", "statut", "fait") == "---\nstatut: fait\n---\n# Titre\n"
    assert fmr.lire("# Titre\n") == {}


def test_modifier_statut_sur_disque_ne_change_qu_une_ligne(app):
    p = app.cerveau.racine / "Maison/taches/grenier.md"
    app.cerveau.modifier_tache("Maison/taches/grenier.md", {"statut": "en-cours"})
    assert p.read_text("utf-8") == TACHE.replace("statut: a-faire", "statut: en-cours")


# --- Registre ---------------------------------------------------------------

def test_registre_ajout_seul_et_succinct():
    t = fmr.ajouter_registre(TACHE, "x" * 500 + "\nsuite", "claude", quand=datetime(2026, 12, 3, 9, 5))
    assert t.startswith(TACHE.rstrip("\n"))          # rien d'existant n'a bougé
    ajoutee = t[len(TACHE.rstrip("\n")):].strip("\n")
    assert "\n" not in ajoutee                      # une seule ligne
    entrees = fmr.lire_registre(t)
    assert len(entrees) == 2 and entrees[1]["auteur"] == "claude"
    assert len(entrees[1]["texte"]) <= fmr.LONGUEUR_REGISTRE


def test_registre_cree_la_section_et_refuse_le_vide():
    t = fmr.ajouter_registre("# T\n\nBrief.\n", "Fait.", "moi")
    assert t.startswith("# T\n\nBrief.\n\n## Registre\n\n- ")
    with pytest.raises(ValueError):
        fmr.ajouter_registre(t, "   ", "moi")


def test_brief_modifie_sans_toucher_frontmatter_ni_registre(app):
    c = app.cerveau
    t = c.tache("grenier")
    apres = c.modifier_tache("grenier", corps="# Ranger le grenier\n\nNouveau brief.\n", mtime=t["mtime"])
    texte = (c.racine / "Maison/taches/grenier.md").read_text("utf-8")
    assert texte.startswith(TACHE.split("# Ranger")[0])
    assert texte.endswith("## Registre\n\n- 2026-12-02 10:00 · moi · Cartons comptés : 12.\n")
    assert "Nouveau brief." in apres["corps"] and "Trier les cartons" not in texte


def test_enregistrement_refuse_si_le_fichier_a_change(app):
    c = app.cerveau
    t = c.tache("grenier")
    c.registre("grenier", "Une action entre-temps.", "moi")
    with pytest.raises(Conflit):
        c.modifier_tache("grenier", corps="écrasement", mtime=t["mtime"])
    assert "Une action entre-temps." in (c.racine / "Maison/taches/grenier.md").read_text("utf-8")
    n = c.note("Travail/note.md")
    (c.racine / "Travail/note.md").write_text("# Autre\n", "utf-8")
    os.utime(c.racine / "Travail/note.md", ns=(1, 1))
    with pytest.raises(Conflit):
        c.ecrire_note("Travail/note.md", "écrasement", n["mtime"])


# --- Confinement ------------------------------------------------------------

@pytest.mark.parametrize("chemin", ["../secret.md", "Maison/../../secret.md", "./../secret.md", "lien/secret.md"])
def test_aucun_chemin_ne_sort_du_cerveau(app, chemin):
    (app.tmp / "secret.md").write_text("secret", "utf-8")
    os.symlink(app.tmp, app.cerveau.racine / "lien")
    with pytest.raises(Interdit):
        app.cerveau.note(chemin)
    with pytest.raises(Interdit):
        app.cerveau.ecrire_note(chemin, "x", "0")
    with pytest.raises(Interdit):
        app.cerveau.fichier(chemin)
    assert (app.tmp / "secret.md").read_text("utf-8") == "secret"


def test_creation_hors_du_cerveau_refusee(app):
    with pytest.raises(Interdit):
        app.cerveau.creer_tache("../ailleurs", "Titre")
    with pytest.raises(Interdit):
        app.cerveau.creer_note("..", "Titre")
    assert not (app.tmp / "titre.md").exists()


# --- Hiérarchie -------------------------------------------------------------

def test_une_tache_supervise_les_niveaux_inferieurs(app):
    c = app.cerveau
    assert c.role("") == "management" and c.role("Maison") == "direction"
    assert c.role("Maison/Jardin") == "opérationnel"
    racine = c.niveau("")
    assert [t["id"] for t in racine["taches"]] == ["taches/pilotage.md"]
    assert {t["id"] for t in racine["sous_taches"]} == {"Maison/taches/grenier.md",
                                                        "Maison/Jardin/taches/tailler.md"}
    assert [t["id"] for t in c.niveau("Maison")["sous_taches"]] == ["Maison/Jardin/taches/tailler.md"]
    assert c.niveau("Maison/Jardin")["sous_taches"] == []
    assert c.arbre()["ouvertes_total"] == 3
    assert c.tache("pilotage")["supervisees"] == 2


def test_creer_tache_au_bon_niveau_et_statut_inconnu_refuse(app):
    t = app.cerveau.creer_tache("Travail", "Préparer l'été : plan", echeance="2027-01-15")
    assert t["niveau"] == "Travail" and t["statut"] == "a-faire" and t["echeance"] == "2027-01-15"
    assert t["id"].startswith("Travail/taches/") and t["titre"] == "Préparer l'été : plan"
    with pytest.raises(Erreur):
        app.cerveau.modifier_tache(t["id"], {"statut": "nimporte"})
    with pytest.raises(Erreur):
        app.cerveau.modifier_tache(t["id"], {"routine": "tous les jours"})


def test_vocabulaire_de_statuts_adaptable(app):
    app.cfg["taches"]["statuts"] = {"todo": {"libelle": "À faire", "groupe": "ouvert"},
                                    "done": {"libelle": "Fini", "groupe": "clos"}}
    app.cfg["taches"]["champ_statut"] = "status"
    p = app.cerveau.racine / "Travail/taches/x.md"
    p.parent.mkdir()
    p.write_text("---\nstatus: done\n---\n# X\n", "utf-8")
    app.cerveau.invalider()
    assert app.cerveau.tache("x")["groupe"] == "clos"
    assert app.cerveau.modifier_tache("x", {"statut": "todo"})["libelle"] == "À faire"
    assert "status: todo" in p.read_text("utf-8")


# --- Routines ---------------------------------------------------------------

def test_expressions_de_routine():
    lundi_9h = datetime(2026, 12, 21, 9, 0)
    assert routines.correspond(routines.analyser("hebdo lun 09:00"), lundi_9h)
    assert routines.correspond(routines.analyser("0 9 * * 1"), lundi_9h)
    assert not routines.correspond(routines.analyser("hebdo mar 09:00"), lundi_9h)
    assert routines.correspond(routines.analyser("quotidien 9:00"), lundi_9h)
    assert routines.correspond(routines.analyser("mensuel 21 09:00"), lundi_9h)
    assert routines.correspond(routines.analyser("*/15 8-10 * * 1-5"), lundi_9h)
    for mauvaise in ("demain", "61 9 * * *", "0 9 * *", "hebdo xyz 09:00"):
        with pytest.raises(Erreur):
            routines.analyser(mauvaise)


def test_rattrapage_une_seule_fois_apres_un_arret():
    assert routines.echue("quotidien 08:00", datetime(2026, 12, 20, 22, 0), datetime(2026, 12, 21, 10, 0))
    assert not routines.echue("quotidien 08:00", datetime(2026, 12, 21, 8, 0), datetime(2026, 12, 21, 10, 0))
    # arrêt de dix jours : borné à 24 h, donc une occurrence au plus est rattrapée
    assert routines.echue("quotidien 08:00", datetime(2026, 12, 11, 0, 0), datetime(2026, 12, 21, 10, 0))


# --- Hiérarchie entre tâches ---------------------------------------------------

def test_tache_mere_filles_et_chaine_hierarchique(app):
    c = app.cerveau
    fille = c.creer_tache("Maison", "Vider les cartons", parent="grenier")
    assert fille["parent"] == "Maison/taches/grenier.md"
    assert "parent: grenier" in (c.racine / fille["id"]).read_text("utf-8")
    mere = c.tache("grenier")
    assert [t["id"] for t in mere["filles"]] == [fille["id"]] and mere["mere"] is None
    assert c.tache(fille["id"])["mere"]["id"] == "Maison/taches/grenier.md"
    # chaîne vers le haut : la tâche du jardin voit Maison puis la racine
    haut = c.tache("tailler")["superieures"]
    assert [(n["chemin"], sorted(t["id"] for t in n["taches"])) for n in haut] == [
        ("Maison", sorted(["Maison/taches/grenier.md", fille["id"]])), ("", ["taches/pilotage.md"])]
    # organigramme vers le bas : imbriqué, niveaux sans tâche ouverte absents
    bas = c.tache("pilotage")["subordonnees"]
    assert [n["chemin"] for n in bas] == ["Maison"]
    assert [n["chemin"] for n in bas[0]["enfants"]] == ["Maison/Jardin"]
    assert [t["id"] for t in bas[0]["enfants"][0]["taches"]] == ["Maison/Jardin/taches/tailler.md"]
    assert c.niveau("")["organigramme"][0]["nom"] == "Maison"
    with pytest.raises(Erreur):
        c.creer_tache("Maison", "Orpheline", parent="inconnue")


def test_arbre_compte_notes_et_documents_par_niveau(app):
    a = app.cerveau.arbre()
    maison = next(e for e in a["enfants"] if e["chemin"] == "Maison")
    assert (maison["notes"], maison["notes_total"]) == (0, 1)            # plan.md est dans Jardin
    assert (maison["documents"], maison["documents_total"]) == (1, 1)    # comptes.csv
    assert a["notes_total"] == 2 and a["documents_total"] == 1           # la fiche AGENTS.md n'est pas une note


def test_prochaine_occurrence():
    depuis = datetime(2026, 12, 22, 10, 0)                      # un mardi
    assert routines.prochaine("quotidien 08:00", depuis) == datetime(2026, 12, 23, 8, 0)
    assert routines.prochaine("30 9,17 * * 1-5", depuis) == datetime(2026, 12, 22, 17, 30)
    assert routines.prochaine("mensuel 10 08:00", depuis) == datetime(2027, 1, 10, 8, 0)
    assert routines.prochaine("hebdo dim 09:00", depuis) == datetime(2026, 12, 27, 9, 0)
    assert routines.prochaine("0 12,17 * * 6", depuis) == datetime(2026, 12, 26, 12, 0)
    assert routines.prochaine("0 8 30 2 *", depuis) is None      # 30 février : jamais


# --- Tâches sans redite du contexte ------------------------------------------------

def test_titre_court_sans_redite_du_niveau():
    from gb.cerveau import titre_court
    n = "Casquettes/C2-Immobilier/SCI-Tilleuls"
    assert titre_court("Compta et suivi locatif SCI Tilleuls (mensuel)", n, True) == "Compta et suivi locatif"
    assert titre_court("Compta et suivi locatif SCI Tilleuls (mensuel)", n, False) == "Compta et suivi locatif SCI Tilleuls (mensuel)"
    assert titre_court("Pilotage — Appartement Rivage", "Casquettes/C2/Appartement-Rivage", False) == "Pilotage"
    assert titre_court("Relouer l'appartement de Rivage après le départ", "C2/Appartement-Rivage", False) \
        == "Relouer l'appartement de Rivage après le départ"
    assert titre_court("Veille vidéo : Camille Exemple", "Casquettes/C1-META/META-Veille-Video", True) == "Camille Exemple"
    assert titre_court("Tailler la haie", "Maison/Jardin", False) == "Tailler la haie"


def test_proprietes_redondantes_masquees_et_allegement(app):
    c = app.cerveau
    p = c.racine / "Maison/Jardin/taches/tailler.md"
    p.write_text("---\ntype: tache\nprojet: Jardin\ncasquette: maison\nstatut: a-faire\necheance:\n"
                 "priorite: haute\ntags: [maison, jardin]\nsession: abc\n---\n\n# Tailler la haie\n\nCorps.\n", "utf-8")
    c.invalider()
    app.cfg["taches"]["proprietes_masquees"] = ["session"]
    t = c.tache("tailler")
    assert t["proprietes"] == [] and t["priorite"] == "haute"        # la priorité a sa place dans la bande
    assert t["redondantes"] == ["type", "projet", "casquette", "tags"]
    avant = p.read_text("utf-8")
    assert c.alleger("Maison/Jardin") == [{"id": "Maison/Jardin/taches/tailler.md",
                                    "retirees": ["type", "projet", "casquette", "tags"]}]
    assert p.read_text("utf-8") == avant                      # simulation : rien n'est écrit
    c.alleger("Maison/Jardin", appliquer=True)
    assert p.read_text("utf-8") == ("---\nstatut: a-faire\necheance:\npriorite: haute\nsession: abc\n---\n\n"
                                    "# Tailler la haie\n\nCorps.\n")
    assert c.alleger("Maison/Jardin") == []


def test_tache_creee_sans_redite(app):
    t = app.cerveau.creer_tache("Maison/Jardin", "Arroser")
    texte = (app.cerveau.racine / t["id"]).read_text("utf-8")
    assert texte == ("---\nstatut: a-faire\n---\n\n# Arroser\n\n## Fini quand\n\n## Déroulé\n\n"
                     "## État\n\n## Notes\n")
    app.cfg["taches"]["gabarit"] = {"type": "tache", "created": "{date}"}
    t2 = app.cerveau.creer_tache("Maison/Jardin", "Semer")
    assert (app.cerveau.racine / t2["id"]).read_text("utf-8").startswith(
        f"---\ntype: tache\ncreated: {__import__('datetime').date.today():%Y-%m-%d}\nstatut: a-faire\n---")
    ex = app.executions
    pre = ex.preambule(ex.contexte("t:tailler"))
    assert "Contexte hérité des niveaux supérieurs" in pre and "AGENTS.md" in pre and "ne le recopie jamais" in pre


def test_recents_par_derniere_activite_sans_la_retouche_de_masse(app):
    import time as temps
    c = app.cerveau
    racine = c.racine
    ancien = temps.time() - 40 * 86400
    for rel in ("taches/pilotage.md", "Maison/taches/grenier.md", "Maison/Jardin/taches/tailler.md"):
        os.utime(racine / rel, (ancien, ancien))
    c.invalider()
    c.registre("tailler", "Haie taillée.", "moi")                 # activité d'aujourd'hui
    ordre = [t["id"] for t in app.recents()["taches"]]
    assert ordre[0] == "Maison/Jardin/taches/tailler.md"
    # le registre de grenier date du 02/12/2026 ; pilotage n'a que la date de son fichier (il y a 40 jours)
    assert app.cerveau.tache("grenier")["activite"].startswith("2026-12-02T10:00")
    # un allègement touche les fichiers : il ne doit pas remonter les tâches en tête
    (racine / "taches/pilotage.md").write_text("---\ntype: tache\nstatut: en-cours\n---\n\n# Pilotage général\n", "utf-8")
    os.utime(racine / "taches/pilotage.md", (ancien, ancien))
    c.invalider()
    assert c.alleger("", appliquer=True)
    apres = app.cerveau.tache("pilotage")
    assert "type" not in apres["meta"]
    assert apres["activite"][:10] != __import__("datetime").date.today().isoformat()      # la retouche ne compte pas
    assert [t["id"] for t in app.recents()["taches"]][0] == "Maison/Jardin/taches/tailler.md"
    # une tâche close n'y figure que sur demande
    c.modifier_tache("tailler", {"statut": "fait"})
    assert "Maison/Jardin/taches/tailler.md" not in [t["id"] for t in app.recents()["taches"]]
    assert "Maison/Jardin/taches/tailler.md" in [t["id"] for t in app.recents(closes=True)["taches"]]


# --- Structure d'une tâche : Definition of Done, déroulé, état, notes -----------------

def test_tache_structuree_creation_cases_et_etat(app):
    c = app.cerveau
    t = c.creer_tache("Maison", "Clore la compta", fini=["Compta à jour, zéro écart", "Brouillon prêt"],
                      etapes=["Lire les loyers", "Rapprocher"], priorite="haute")
    p = c.racine / t["id"]
    assert p.read_text("utf-8") == (
        "---\nstatut: a-faire\npriorite: haute\n---\n\n# Clore la compta\n\n## Fini quand\n\n"
        "- [ ] Compta à jour, zéro écart\n- [ ] Brouillon prêt\n\n## Déroulé\n\n1. [ ] Lire les loyers\n"
        "2. [ ] Rapprocher\n\n## État\n\n## Notes\n")
    assert (t["fini_total"], t["fini_faits"], t["etapes_total"], t["priorite"]) == (2, 0, 2, "haute")
    avant = p.read_text("utf-8")
    t = c.cocher(t["id"], "deroule", 0)
    apres = p.read_text("utf-8")
    assert apres == avant.replace("1. [ ] Lire", "1. [x] Lire")          # un seul caractère change
    assert t["etapes_faites"] == 1 and [x["fait"] for x in t["deroule"]] == [True, False]
    t = c.ecrire_zone(t["id"], "etat", "Étape 2 en cours.\nJ'attends le relevé.")
    assert t["etat"] == "Étape 2 en cours.\nJ'attends le relevé."
    assert "- [ ] Compta à jour" in p.read_text("utf-8") and "## Notes" in p.read_text("utf-8")
    t = c.ecrire_zone(t["id"], "etat", "")                               # à la fin, l'état se vide
    assert t["etat"] == "" and "## État\n\n## Notes" in p.read_text("utf-8")
    with pytest.raises(Erreur):
        c.cocher(t["id"], "fini", 7)
    with pytest.raises(Erreur):
        c.modifier_tache(t["id"], {"priorite": "urgente"})


def test_termine_exige_la_definition_of_done(app):
    c = app.cerveau
    t = c.creer_tache("Maison", "Payer la facture", fini=["Virement fait", "Reçu classé"])
    with pytest.raises(Erreur) as e:
        c.modifier_tache(t["id"], {"statut": "fait"})
    assert "Virement fait" in str(e.value) and c.tache(t["id"])["statut"] == "a-faire"
    c.cocher(t["id"], "fini", 0)
    with pytest.raises(Erreur):
        c.modifier_tache(t["id"], {"statut": "fait"})
    c.cocher(t["id"], "fini", 1)
    assert c.modifier_tache(t["id"], {"statut": "fait"})["statut"] == "fait"
    # une tâche à l'ancien format, sans cette zone, n'est pas bloquée
    assert c.modifier_tache("grenier", {"statut": "fait"})["statut"] == "fait"


def test_validation_verse_le_registre_a_l_historique_et_archive(app):
    c = app.cerveau
    app.cfg["taches"]["archives"] = "Archives/taches/{annee}"
    t = c.creer_tache("Maison/Jardin", "Payer le paysagiste", fini=["Virement fait"])
    c.registre(t["id"], "Virement de 420 € réalisé vers FR76 1234 pour le motif taille de haie", "claude")
    c.cocher(t["id"], "fini", 0)
    with pytest.raises(Erreur):                       # sous-tâche ouverte : pas de validation
        fille = c.creer_tache("Maison/Jardin", "Sous-tâche", parent=t["id"])
        c.modifier_tache(t["id"], {"statut": "valide"})
    c.modifier_tache(fille["id"], {"statut": "abandonne"})
    (c.racine / "Maison/Jardin/historique.md").write_text("# Historique\n\n- 2026-01-01 · Ancien · fait ancien\n", "utf-8")
    r = c.modifier_tache(t["id"], {"statut": "valide"})
    annee = __import__("datetime").date.today().year
    assert r["archivee"]["historique"] == "Maison/Jardin/historique.md" and r["archivee"]["lignes"] == 1
    assert r["archivee"]["archive"] == f"Archives/taches/{annee}/Maison/Jardin/{os.path.basename(t['id'])}"
    historique = (c.racine / "Maison/Jardin/historique.md").read_text("utf-8")
    assert historique.startswith("# Historique\n\n- 2026-01-01 · Ancien · fait ancien\n")      # rien d'ancien ne bouge
    assert historique.endswith(f"- {__import__('datetime').date.today():%Y-%m-%d} · Payer le paysagiste · "
                               "Virement de 420 € réalisé vers FR76 1234 pour le motif taille de haie\n")
    assert not (c.racine / t["id"]).exists() and (c.racine / r["archivee"]["archive"]).exists()
    assert "statut: valide" in (c.racine / r["archivee"]["archive"]).read_text("utf-8")
    assert t["id"] not in c.scanner()["taches"]
    # sans registre : une ligne de clôture ; sans dossier d'archives configuré : le fichier reste en place
    app.cfg["taches"]["archives"] = ""
    r2 = c.modifier_tache("tailler", {"statut": "valide"})
    assert r2["archivee"]["archive"] is None and (c.racine / "Maison/Jardin/taches/tailler.md").exists()
    assert (c.racine / "Maison/Jardin/historique.md").read_text("utf-8").endswith("· Tailler la haie · Terminée et validée.\n")


def test_corriger_un_passage_unique_sans_toucher_au_reste(app):
    f = app.cerveau.racine / "Maison/taches/grenier.md"
    avant = f.read_text("utf-8")
    app.cerveau.corriger("grenier", "Trier les cartons.", "Trier les cartons par pièce.")
    assert f.read_text("utf-8") == avant.replace("Trier les cartons.", "Trier les cartons par pièce.")
    apres = f.read_text("utf-8")
    for refuse in ("absent", "", "cartons comptés", "priorite: haute", "r"):      # registre, frontmatter, ambigu
        with pytest.raises(Erreur):
            app.cerveau.corriger("grenier", refuse, "x")
    assert f.read_text("utf-8") == apres


def test_etoile_posee_retiree_et_eteinte_avec_la_tache(app):
    cer, ident = app.cerveau, "Maison/Jardin/taches/tailler.md"
    fichier = cer.racine / ident
    avant = fichier.read_text("utf-8")
    liste = lambda: [t["id"] for t in app.importantes()["taches"]]
    assert cer.modifier_tache(ident, {"importante": "oui"})["importante"] is True
    assert liste() == [ident] and "importante: oui" in fichier.read_text("utf-8")
    cer.modifier_tache(ident, {"importante": ""})
    assert liste() == [] and fichier.read_text("utf-8") == avant
    with pytest.raises(Erreur):
        cer.modifier_tache(ident, {"importante": "peut-être"})

    roles, statuts = app.cfg["taches"]["roles"], app.cfg["taches"]["statuts"]
    statuts["annule"] = {"libelle": "Annulé", "groupe": "clos"}
    statuts["valide"] = {"libelle": "Validé", "groupe": "clos"}
    roles["valide"] = "valide"
    cer.modifier_tache(ident, {"importante": "oui"})
    cer.modifier_tache(ident, {"statut": roles["termine"]})
    assert liste() == [ident]                      # terminée, pas encore validée
    cer.modifier_tache(ident, {"statut": "annule"})
    assert liste() == [] and "importante" not in fichier.read_text("utf-8")
    with pytest.raises(Erreur):
        cer.modifier_tache(ident, {"importante": "oui"})
    cer.modifier_tache(ident, {"statut": roles["defaut"]})
    assert liste() == []                           # rouverte : l'étoile ne revient pas seule
    cer.modifier_tache(ident, {"importante": "oui"})
    r = cer.modifier_tache(ident, {"statut": "valide"})
    archive = r["archivee"]["archive"] or ident
    assert liste() == [] and "importante" not in (cer.racine / archive).read_text("utf-8")


def test_recents_sur_un_volume_choisi_et_compte_de_ce_qui_attend(app):
    """La vue « Toutes les tâches » lit la liste entière ; la pastille compte sans la lire."""
    for i in range(12):
        app.cerveau.creer_tache("Maison", f"Tâche {i}")
    assert len(app.recents(closes=True, limite=5)["taches"]) == 5
    assert len(app.recents(closes=True, limite=5000)["taches"]) == len(app.cerveau.scanner()["taches"])
    roles = app.cfg["taches"]["roles"]
    avant = app.etat_general()["a_moi"]
    app.cerveau.modifier_tache("Maison/taches/grenier.md", {"statut": roles["attente_utilisateur"]})
    assert app.etat_general()["a_moi"] == avant + 1
