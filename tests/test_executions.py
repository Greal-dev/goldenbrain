"""Invariants des exécutions, des harnais et de la façade HTTP."""
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta

import pytest

from gb import harnais
from gb.cerveau import Erreur, Introuvable
from gb.documents import Index
from gb.routines import Ordonnanceur

GRENIER = "Maison/taches/grenier.md"


def textes(app, cible):
    return [e["texte"] for e in app.executions.conversation(cible)["evenements"] if e["t"] == "texte"]


def evenements(app, cible, genre):
    return [e for e in app.executions.conversation(cible)["evenements"] if e["t"] == genre]


def cerveau_fichiers(app):
    return sorted(str(p.relative_to(app.cerveau.racine)) for p in app.cerveau.racine.rglob("*") if p.is_file())


# --- Lancement, session, continuité -----------------------------------------

def test_lancement_session_puis_reprise(app):
    ex = app.executions
    avant = cerveau_fichiers(app)
    ex.message("t:grenier", "Bonjour", attendre=True)
    assert textes(app, "t:" + GRENIER) == [f"Fait par a. reprise=non preambule=oui tache={GRENIER}"]
    assert app.cerveau.tache("grenier")["statut"] == "en-cours"      # statut de lancement posé
    ex.message("t:grenier", "- Encore", attendre=True)               # tiret : jamais pris pour une option
    assert textes(app, "t:" + GRENIER)[-1] == f"Fait par a. reprise=oui preambule=non tache={GRENIER}"
    assert not ex.est_active("t:" + GRENIER)
    assert cerveau_fichiers(app) == avant       # conversation et brouillon vivent hors du cerveau
    assert (app.tmp / "etat" / "cibles").is_dir()


def test_parler_au_responsable_d_un_niveau_ne_cree_aucun_fichier(app):
    avant = cerveau_fichiers(app)
    app.executions.message("d:Maison", "Où en est-on ?", attendre=True)
    assert textes(app, "d:Maison") == ["Fait par a. reprise=non preambule=oui tache="]
    assert cerveau_fichiers(app) == avant
    assert "1 tâche(s) ouverte(s) aux niveaux inférieurs" in app.executions.preambule(
        app.executions.contexte("d:Maison"))
    assert "rôle management" in app.executions.preambule(app.executions.contexte("t:pilotage"))


def test_cible_invalide_ou_hors_du_cerveau(app):
    for cible in ("x:1", "d:../..", "t:inconnue", ""):
        with pytest.raises(Erreur):
            app.executions.message(cible, "Bonjour")


# --- Bascule de profil ------------------------------------------------------

def test_limite_d_usage_bascule_sur_le_profil_suivant(app):
    (app.tmp / "limite-a").write_text("", "utf-8")
    app.executions.message("t:grenier", "Bonjour", attendre=True)
    assert textes(app, "t:" + GRENIER) == [f"Fait par b. reprise=non preambule=oui tache={GRENIER}"]
    profils = {p["id"]: p for p in app.etat_general()["profils"]}
    assert profils["a"]["epuise_jusqua"] and profils["b"]["defaut"]
    assert any("bascule sur b" in e["texte"] for e in evenements(app, "t:" + GRENIER, "systeme"))
    fin = evenements(app, "t:" + GRENIER, "fin")[-1]
    assert fin["code"] == 0 and fin["profil"] == "b"
    # le profil épuisé n'est plus choisi, même demandé ; réactivé, il redevient le défaut
    assert harnais.choisir(app.cfg, app.etat.lire(), "a") == "b"
    (app.tmp / "limite-a").unlink()
    app.regler_profils(reactiver="a")
    assert harnais.choisir(app.cfg, app.etat.lire()) == "a"


def test_tous_les_profils_epuises(app):
    (app.tmp / "limite-a").write_text("", "utf-8")
    app.cfg["profils"]["b"]["env"]["FAUX_LIMITE"] = str(app.tmp / "limite-a")
    app.executions.message("t:grenier", "Bonjour", attendre=True)
    assert evenements(app, "t:" + GRENIER, "erreur")[-1]["limite"] is True
    with pytest.raises(Erreur):
        app.executions.message("t:grenier", "Encore")
    assert not app.executions.est_active("t:" + GRENIER)


def test_echec_sans_limite_ne_bascule_pas(app):
    app.executions.message("t:grenier", "ECHEC", attendre=True)
    fin = evenements(app, "t:" + GRENIER, "fin")[-1]
    assert fin["code"] == 3 and fin["limite"] is False and fin["profil"] == "a"
    assert not app.etat.lire().get("epuises")


def test_choix_du_profil_par_defaut_et_ordre(app):
    app.regler_profils(defaut="b", ordre=["b", "a"])
    assert harnais.choisir(app.cfg, app.etat.lire()) == "b"
    assert app.etat_general()["ordre"] == ["b", "a"]
    with pytest.raises(Erreur):
        app.regler_profils(defaut="inconnu")


def test_secret_lu_par_commande_jamais_ecrit(app):
    app.cfg["execution"]["secret"] = ["printf", "valeur-de-{cle}"]
    app.cfg["profils"]["b"]["secrets"] = {"CLE_API": "ma-cle"}
    argv, env = harnais.construire(app.cfg, "b", "Bonjour")
    assert env["CLE_API"] == "valeur-de-ma-cle" and "valeur-de-ma-cle" not in " ".join(argv)
    app.executions.message("t:grenier", "Bonjour", profil="b", attendre=True)
    for f in (app.tmp / "etat").rglob("*"):
        if f.is_file():
            assert "valeur-de-ma-cle" not in f.read_text("utf-8", errors="replace")
    app.cfg["execution"]["secret"] = ["false"]
    with pytest.raises(Erreur):
        harnais.construire(app.cfg, "b", "Bonjour")


# --- Bilan de fichiers et tri -----------------------------------------------

def test_fichiers_crees_a_trier_et_protege_signale(app):
    ex = app.executions
    ex.message("t:grenier", "CREE:capture.png CREE:livrable.md MODIFIE:comptes.csv", attendre=True)
    fin = evenements(app, "t:" + GRENIER, "fin")[-1]
    par_chemin = {f["chemin"]: f for f in fin["fichiers"]}
    assert par_chemin["Maison/capture.png"] == {"chemin": "Maison/capture.png", "etat": "cree",
                                                "tri": "attente", "ephemere": True, "protege": False}
    assert par_chemin["Maison/livrable.md"]["ephemere"] is False
    assert par_chemin["Maison/comptes.csv"]["etat"] == "modifie" and par_chemin["Maison/comptes.csv"]["protege"]
    assert GRENIER not in par_chemin
    assert app.tache("grenier")["a_trier"] == 2
    # action sans ligne de registre écrite par l'agent : l'application en consigne une
    assert app.cerveau.tache("grenier")["registre"][-1]["auteur"] == "a"
    # on ne supprime que ce qui attend un tri
    with pytest.raises(Introuvable):
        ex.trier("t:grenier", "Maison/comptes.csv", "supprimer")
    assert (app.cerveau.racine / "Maison/comptes.csv").exists()
    ex.trier("t:grenier", "Maison/capture.png", "supprimer")
    ex.trier("t:grenier", "Maison/livrable.md", "garder")
    assert not (app.cerveau.racine / "Maison/capture.png").exists()
    assert (app.cerveau.racine / "Maison/livrable.md").exists()
    assert app.tache("grenier")["a_trier"] == 0 and app.aujourdhui()["a_trier"] == []


def test_menage_purge_les_cibles_closes_et_anciennes(app):
    ex = app.executions
    ex.message("t:grenier", "Bonjour", attendre=True)
    ex.message("t:tailler", "Bonjour", attendre=True)
    ancien = (datetime.now() - timedelta(days=90)).isoformat()
    for cible in list(ex._metas):
        ex._metas[cible]["dernier"] = ancien
    app.cerveau.modifier_tache("grenier", {"statut": "fait"})
    assert ex.menage() == {"cibles_retirees": 1}
    assert list(ex._metas) == ["t:Maison/Jardin/taches/tailler.md"]     # tâche ouverte : conservée


# --- Routines et automatisations --------------------------------------------

def test_routine_lance_l_automatisation_et_consigne(app):
    c = app.cerveau
    c.modifier_tache("tailler", {"routine": "quotidien 08:00", "automatisation": "echo taille faite"})
    o = Ordonnanceur(c, app.executions, app.etat)
    app.etat.modifier(lambda d: d.__setitem__("dernier_tic", "2026-12-21T07:59:00"))
    assert o.tic(datetime(2026, 12, 21, 8, 0)) == ["Maison/Jardin/taches/tailler.md"]
    for fil in __import__("threading").enumerate():
        if fil.name.startswith("auto:"):
            fil.join()
    assert c.tache("tailler")["registre"][-1]["texte"] == "automatisation, code 0 : taille faite"
    assert o.tic(datetime(2026, 12, 21, 8, 1)) == []                   # pas de double déclenchement
    c.modifier_tache("tailler", {"statut": "fait"})
    app.etat.modifier(lambda d: d.__setitem__("dernier_tic", "2026-12-22T07:59:00"))
    assert o.tic(datetime(2026, 12, 22, 8, 0)) == []                   # tâche close : routine éteinte


# --- Normalisation des sorties ----------------------------------------------

def test_normalisation_des_formats():
    n = harnais.Normaliseur("codex")
    assert n.ligne('{"type":"thread.started","thread_id":"T1"}') == [{"t": "session", "id": "T1"}]
    assert n.ligne('{"type":"item.completed","item":{"type":"agent_message","text":"OK"}}') == \
        [{"t": "texte", "texte": "OK"}]
    assert n.ligne("ERROR pas du json")[0]["t"] == "brut"
    n = harnais.Normaliseur("opencode")
    assert n.ligne('{"type":"text","sessionID":"S","part":{"text":"OK"}}') == \
        [{"t": "session", "id": "S"}, {"t": "texte", "texte": "OK"}]
    n = harnais.Normaliseur("agy")
    assert n.ligne('{"event":"init","conversation_id":"C"}') == [{"t": "session", "id": "C"}]
    assert n.ligne('{"event":"step_update","step_update":{"state":"ACTIVE","step_type":"agent_response",'
                   '"text_delta":"O"}}') == []
    assert n.ligne('{"event":"step_update","step_update":{"state":"DONE","step_type":"agent_response",'
                   '"text_delta":"K"}}') == [{"t": "texte", "texte": "OK"}]
    n = harnais.Normaliseur("claude")
    evs = n.ligne('{"type":"rate_limit_event","rate_limit_info":{"status":"rejected","resetsAt":1798297200}}')
    assert evs[0]["t"] == "limite" and "jusqua" in evs[0]
    assert n.ligne('{"type":"rate_limit_event","rate_limit_info":{"status":"allowed"}}') == []
    n = harnais.Normaliseur("generique")
    assert n.ligne('{"type":"error","message":"Not signed in"}') == [{"t": "erreur", "texte": "Not signed in"}]


# --- Façade HTTP ------------------------------------------------------------

def appel(hote, methode, route, corps=None, entetes=None):
    r = urllib.request.Request(f"http://{hote}/api/{route}", method=methode,
                               data=json.dumps(corps).encode() if corps is not None else None,
                               headers={"Content-Type": "application/json", **(entetes or {})})
    try:
        with urllib.request.urlopen(r, timeout=10) as rep:
            return rep.status, json.loads(rep.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def test_api_refuse_ecriture_sans_entete_hote_ou_origine_etrangers(app, serveur):
    corps = {"id": "grenier", "statut": "fait"}
    assert appel(serveur, "PATCH", "tache", corps)[0] == 403
    assert appel(serveur, "PATCH", "tache", corps, {"X-GB": "1", "Origin": "http://malveillant.test"})[0] == 403
    assert appel(serveur, "GET", "etat", entetes={"Host": "malveillant.test"})[0] == 403
    assert app.cerveau.tache("grenier")["statut"] == "a-faire"
    code, t = appel(serveur, "PATCH", "tache", corps, {"X-GB": "1", "Origin": f"http://{serveur}"})
    assert code == 200 and t["statut"] == "fait"


def test_api_conflit_et_chemins(app, serveur):
    x = {"X-GB": "1"}
    code, t = appel(serveur, "GET", "tache?id=grenier")
    assert code == 200 and t["registre"][0]["texte"] == "Cartons comptés : 12."
    assert appel(serveur, "POST", "registre", {"id": "grenier", "texte": "Action."}, x)[0] == 200
    assert appel(serveur, "PATCH", "tache", {"id": "grenier", "corps": "x", "mtime": t["mtime"]}, x)[0] == 409
    assert appel(serveur, "GET", "note?chemin=../secret.md")[0] == 403
    assert appel(serveur, "GET", "tache?id=inconnue")[0] == 404
    assert appel(serveur, "POST", "tache", {"niveau": "Travail", "titre": ""}, x)[0] == 400
    code, cree = appel(serveur, "POST", "tache", {"niveau": "Travail", "titre": "Nouvelle"}, x)
    assert code == 200 and cree["niveau"] == "Travail"
    code, n = appel(serveur, "GET", "niveau?chemin=Maison")
    assert n["role"] == "direction" and len(n["sous_taches"]) == 1
    code, docs = appel(serveur, "GET", "documents?chemin=Maison")
    assert [d["nom"] for d in docs["documents"]] == ["comptes.csv"] and docs["dossiers"] == []


def test_documents_du_miroir_un_dossier_a_la_fois(app):
    miroir = app.tmp / "miroir"
    (miroir / "Maison/Documents/Photos").mkdir(parents=True)
    (miroir / "Maison/Jardin").mkdir()
    (miroir / "Maison/Documents/bail.pdf").write_text("pdf", "utf-8")
    (miroir / "Maison/Documents/Photos/facade.jpg").write_text("jpg", "utf-8")
    (miroir / "Maison/doublon.md").write_text("# note synchronisée", "utf-8")
    app.cerveau.miroirs = [miroir.resolve()]
    app.cerveau.index = Index([{"racine": str(miroir)}], app.tmp / "etat")
    racine = app.cerveau.documents("Maison")
    assert [d["nom"] for d in racine["documents"]] == ["comptes.csv"]          # les .md ne sont pas des documents
    assert racine["dossiers"] == [{"nom": "Documents", "sous": "Documents", "niveau": True}]   # Jardin est un niveau : absent
    sous = app.cerveau.documents("Maison", "Documents")
    assert [(d["nom"], d["source"]) for d in sous["documents"]] == [("bail.pdf", "miroir:0")]
    assert sous["dossiers"] == [{"nom": "Photos", "sous": "Documents/Photos", "niveau": True}]
    assert app.cerveau.fichier(sous["documents"][0]["chemin"], "miroir:0").read_text("utf-8") == "pdf"
    with pytest.raises(Erreur):
        app.cerveau.documents("Maison", "../../..")
    with pytest.raises(Erreur):
        app.cerveau.fichier("../secret", "miroir:0")


def test_document_servi_en_bac_a_sable(app, serveur):
    (app.cerveau.racine / "Maison/page.html").write_text("<script>alert(1)</script>", "utf-8")
    r = urllib.request.urlopen(f"http://{serveur}/api/fichier?chemin=Maison/page.html", timeout=10)
    assert r.headers["Content-Security-Policy"] == "sandbox"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_profil_hors_repli_jamais_choisi_automatiquement(app):
    app.cfg["profils"]["b"]["repli"] = False
    (app.tmp / "limite-a").write_text("", "utf-8")
    app.executions.message("t:grenier", "Bonjour", attendre=True)
    assert textes(app, "t:" + GRENIER) == []                         # pas de bascule sur b
    assert evenements(app, "t:" + GRENIER, "erreur")[-1]["limite"] is True
    app.executions.message("t:grenier", "Bonjour", profil="b", attendre=True)   # choisi explicitement : admis
    assert textes(app, "t:" + GRENIER)[-1].startswith("Fait par b.")


def test_routine_illisible_inerte_et_non_annoncee(app):
    p = app.cerveau.racine / "Maison/Jardin/taches/tailler.md"
    p.write_text("---\nstatut: a-faire\nroutine: hebdomadaire\n---\n\n# Tailler la haie\n", "utf-8")
    app.cerveau.invalider()
    assert app.aujourdhui()["routines"] == []
    o = Ordonnanceur(app.cerveau, app.executions, app.etat)
    app.etat.modifier(lambda d: d.__setitem__("dernier_tic", "2026-12-20T00:00:00"))
    assert o.tic(datetime(2026, 12, 21, 8, 0)) == []


# --- Index des documents, ouverture, modèle -------------------------------------

def miroir_indexe(app, lister=None):
    miroir = app.tmp / "miroir"
    (miroir / "Maison/Documents/Photos").mkdir(parents=True)
    (miroir / "Maison/Jardin/Plans").mkdir(parents=True)
    for rel in ("Maison/Documents/bail.pdf", "Maison/Documents/Photos/facade.jpg", "Maison/comptes.csv",
                "Maison/Jardin/Plans/haie.pdf", "Maison/note.md", "Hors/vrac.zip"):
        (miroir / rel).parent.mkdir(parents=True, exist_ok=True)
        (miroir / rel).write_text("x", "utf-8")
    definition = {"racine": str(miroir), "url": "https://exemple.test/ouvrir?id={id}"}
    if lister:
        definition["lister"] = lister
    app.cerveau.miroirs = [miroir.resolve()]
    app.cerveau.index = Index([definition], app.tmp / "etat")
    return miroir


def test_index_des_documents_compte_et_sert_sans_relire_le_miroir(app):
    miroir = miroir_indexe(app)
    assert app.cerveau.arbre()["documents_total"] == 1               # avant relevé : le seul fichier local
    assert app.cerveau.index.relever(0) == 5                         # les .md ne sont pas des documents
    app.cerveau.invalider()
    arbre = app.cerveau.arbre()
    maison = next(e for e in arbre["enfants"] if e["chemin"] == "Maison")
    jardin = next(e for e in maison["enfants"] if e["chemin"] == "Maison/Jardin")
    # comptes.csv existe des deux côtés : compté une fois ; Plans/ n'est pas un niveau : rattaché à Jardin
    assert (maison["documents"], maison["documents_total"]) == (3, 4)
    assert (jardin["documents"], jardin["documents_total"]) == (1, 1)
    assert arbre["documents_total"] == 5                             # Hors/vrac.zip rattaché à la racine
    # une fois relevé, l'index répond même si le miroir est injoignable
    app.cerveau.miroirs = [app.tmp / "miroir-debranche"]
    d = app.cerveau.documents("Maison", "Documents")
    assert [x["nom"] for x in d["documents"]] == ["bail.pdf"] and d["dossiers"] == [
        {"nom": "Photos", "sous": "Documents/Photos", "niveau": True}]
    assert app.cerveau.documents("Maison")["dossiers"] == [{"nom": "Documents", "sous": "Documents", "niveau": True}]
    # l'index persiste d'un démarrage à l'autre
    assert Index([{"racine": str(miroir)}], app.tmp / "etat").fichiers(0, "Maison/Documents") == [["bail.pdf", ""]]


def test_index_par_commande_donne_le_lien_d_ouverture(app):
    miroir_indexe(app, lister=["printf", "Maison/Documents/bail.pdf\\tID42\\nMaison/.cache/x.bin\\tID9\\n"])
    assert app.cerveau.index.relever(0) == 1                         # dossier caché écarté
    d = app.cerveau.documents("Maison", "Documents")["documents"][0]
    assert d["url"] == "https://exemple.test/ouvrir?id=ID42" and d["source"] == "miroir:0"


def test_ouvrir_un_document_jamais_un_executable(app):
    app.cfg["cerveau"]["ouvrir"] = ["cp", "{chemin}", str(app.tmp / "ouvert")]
    assert app.cerveau.ouvrir("Maison/comptes.csv") == {"ok": True}
    for _ in range(50):
        if (app.tmp / "ouvert").exists():
            break
        __import__("time").sleep(0.05)
    assert (app.tmp / "ouvert").read_text("utf-8") == "a;b\n"
    (app.cerveau.racine / "Maison/piege.desktop").write_text("[Desktop Entry]", "utf-8")
    (app.cerveau.racine / "Maison/outil").write_text("#!/bin/sh", "utf-8")
    (app.cerveau.racine / "Maison/outil").chmod(0o755)
    for chemin in ("Maison/piege.desktop", "Maison/outil", "../secret"):
        with pytest.raises(Erreur):
            app.cerveau.ouvrir(chemin)


def test_modele_choisi_passe_au_harnais_et_reste_memorise(app):
    app.cfg["harnais"]["faux"]["modele"] = ["--model", "{modele}"]
    argv, _ = harnais.construire(app.cfg, "a", "Bonjour", modele="grand-modele")
    assert argv[-2:] == ["--model", "grand-modele"]
    assert "--model" not in harnais.construire(app.cfg, "a", "Bonjour")[0]
    with pytest.raises(Erreur):
        harnais.construire(app.cfg, "a", "Bonjour", modele="--dangereux")
    ex = app.executions
    assert ex.message("t:grenier", "Bonjour", modele="grand-modele", attendre=True)["modele"] == "grand-modele"
    assert ex.message("t:grenier", "Encore", attendre=True)["modele"] == "grand-modele"     # mémorisé
    assert ex.message("t:grenier", "Encore", modele="", attendre=True)["modele"] == ""      # retour au défaut
    with pytest.raises(Erreur):
        ex.message("t:grenier", "Bonjour", modele="a b; rm")
    app.cfg["harnais"]["faux"]["modeles"] = ["petit", "grand"]
    assert [m["id"] for m in harnais.modeles(app.cfg, "a")] == ["petit", "grand"]


# --- Commandes « / » et pause des routines ---------------------------------------

def test_commandes_de_conversation(app):
    ex = app.executions
    c = "t:" + GRENIER
    r = ex.message("t:grenier", "/harnais B")
    assert r["commande"] is True and r["profil"] == "b" and not ex.est_active(c)
    ex.message("t:grenier", "Bonjour", attendre=True)
    assert textes(app, c)[-1].startswith("Fait par b.")
    assert ex.message("t:grenier", "/harnais inconnu")["profil"] == "b"          # inchangé
    app.cfg["harnais"]["faux"].update(modeles=["petit", "Grand-Modele"], modele=["--model", "{modele}"])
    assert ex.message("t:grenier", "/model grand-modele")["modele"] == "Grand-Modele"
    assert "petit, Grand-Modele" in ex.message("t:grenier", "/model")["message"]
    assert ex.message("t:grenier", "/model defaut")["modele"] == ""
    assert "invalide" in ex.message("t:grenier", "/model --x y")["message"]
    # /nouveau : la session est oubliée, le message suivant repart du contexte complet
    ex.message("t:grenier", "/nouveau")
    ex.message("t:grenier", "Encore", attendre=True)
    assert "reprise=non preambule=oui" in textes(app, c)[-1]
    # une commande inconnue de l'application part au harnais, telle quelle, sans préambule
    ex.message("t:grenier", "/compact maintenant", attendre=True)
    assert "preambule=non" in textes(app, c)[-1]
    assert harnais.construire(app.cfg, "a", "/compact maintenant")[0][2] == "/compact maintenant"
    assert ex.conversation(c)["profil_effectif"] == "b"


def test_commande_native_selon_le_harnais(app):
    app.cfg["profils"]["cx"] = {"harnais": "codex"}
    app.cfg["profils"]["oc"] = {"harnais": "opencode"}
    with pytest.raises(Erreur):
        harnais.construire(app.cfg, "cx", "/compact")
    argv, _ = harnais.construire(app.cfg, "oc", "/revue du code", session="S1")
    assert argv[4:] == ["--command", "revue", "du code", "--session", "S1", "--auto"]
    assert harnais.commandes(app.cfg, "cx", app.tmp, str(app.tmp)) == {"natif": False, "harnais": []}


def test_routines_en_pause_ne_se_declenchent_pas(app):
    c = app.cerveau
    c.modifier_tache("tailler", {"routine": "quotidien 08:00", "automatisation": "echo fait"})
    app.etat.modifier(lambda d: d.update(routines_en_pause=True, dernier_tic="2026-12-21T07:59:00"))
    o = Ordonnanceur(c, app.executions, app.etat)
    assert o.tic(datetime(2026, 12, 21, 8, 0)) == [] and app.aujourdhui()["routines_en_pause"] is True
    # à la reprise, pas de rafale de rattrapage : la pause a fait avancer l'horloge
    app.etat.modifier(lambda d: d.update(routines_en_pause=False))
    assert o.tic(datetime(2026, 12, 21, 8, 1)) == []
    assert o.tic(datetime(2026, 12, 22, 8, 0)) == ["Maison/Jardin/taches/tailler.md"]


# --- Pilotage hiérarchique -----------------------------------------------------------

def test_un_parent_pilote_et_n_execute_pas(app):
    ex = app.executions
    # responsable d'un niveau : pilote ; tâche sans sous-tâche : exécutant
    assert ex.est_pilote(ex.contexte("d:Maison")) and ex.est_pilote(ex.contexte("d:"))
    assert not ex.est_pilote(ex.contexte("t:grenier"))
    pilote = ex.preambule(ex.contexte("d:Maison"))
    assert "PILOTE" in pilote and "Tu ne réalises rien toi-même" in pilote and "gb creer" in pilote
    executant = ex.preambule(ex.contexte("t:grenier"))
    assert "EXÉCUTANT" in executant and "Tu ne réalises rien toi-même" not in executant
    # une tâche qui reçoit une sous-tâche ouverte devient pilote ; close, elle redevient exécutante
    fille = app.cerveau.creer_tache("Maison", "Vider les cartons", parent="grenier")
    assert ex.est_pilote(ex.contexte("t:grenier"))
    assert f"--parent {GRENIER}" in ex.preambule(ex.contexte("t:grenier"))
    assert app.tache("grenier")["pilote"] is True and app.niveau("Maison")["pilote"] is True
    app.cerveau.modifier_tache(fille["id"], {"statut": "fait"})
    assert not ex.est_pilote(ex.contexte("t:grenier"))
    # rôle forcé dans le frontmatter ; principe désactivable
    p = app.cerveau.racine / GRENIER
    p.write_text(p.read_text("utf-8").replace("statut:", "pilote: oui\nstatut:", 1), "utf-8")
    app.cerveau.invalider()
    assert ex.est_pilote(ex.contexte("t:grenier"))
    app.cfg["execution"]["pilotage"] = False
    assert not ex.est_pilote(ex.contexte("d:Maison"))


def test_pilote_arguments_restreints_et_alerte_s_il_ecrit(app):
    app.cfg["harnais"]["faux"]["pilote"] = ["--lecture-seule"]
    app.cfg["harnais"]["faux"]["autonomie"] = ["--tout-permis"]
    assert "--lecture-seule" in harnais.construire(app.cfg, "a", "Bonjour", pilote=True)[0]
    assert "--tout-permis" in harnais.construire(app.cfg, "a", "Bonjour")[0]
    claude = harnais.definition("claude", app.cfg)["pilote"]
    assert "bypassPermissions" not in claude and "Edit" in claude[claude.index("--disallowedTools"):]
    # messagerie : lecture seule (INV pilote) : aucun outil d'envoi, de brouillon, d'étiquette ni de suppression
    permis = claude[claude.index("--allowedTools"):claude.index("--disallowedTools")]
    gmail = [a for a in permis if a.startswith("mcp__claude_ai_Gmail__")]
    assert "mcp__claude_ai_Gmail__search_threads" in gmail and "mcp__claude_ai_Gmail__download_gmail_attachment" in gmail
    assert not [a for a in gmail if any(m in a for m in ("send", "create", "reply", "forward", "delete", "trash", "label_", "mark_"))]
    # le harnais factice écrit quand même : l'écart est signalé dans le fil
    app.executions.message("d:Maison", "CREE:rapport.md", attendre=True)
    alertes = [e for e in evenements(app, "d:Maison", "systeme") if e.get("alerte")]
    assert len(alertes) == 1 and "Maison/rapport.md" in alertes[0]["texte"]
    # un exécutant qui écrit ne déclenche pas cette alerte
    app.executions.message("t:tailler", "CREE:plan2.md", attendre=True)
    assert not [e for e in evenements(app, "t:Maison/Jardin/taches/tailler.md", "systeme") if e.get("alerte")]


# --- Aperçu des documents ---------------------------------------------------------------

def test_apercu_texte_et_types_servis(app, serveur):
    racine = app.cerveau.racine
    (racine / "Maison/gros.txt").write_text("é" * 400_000, "utf-8")           # 800 000 octets
    (racine / "Maison/image.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00")
    (racine / "Maison/doc.pdf").write_bytes(b"%PDF-1.4\n")
    (racine / "Maison/page.html").write_text("<p>x</p>", "utf-8")
    (racine / "Maison/dessin.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>", "utf-8")
    code, t = appel(serveur, "GET", "texte?chemin=Maison/comptes.csv")
    assert code == 200 and (t["texte"], t["tronque"], t["protege"]) == ("a;b\n", False, True) and t["mtime"]
    assert appel(serveur, "GET", "texte?chemin=Maison/gros.txt")[1]["tronque"] is True
    assert appel(serveur, "GET", "texte?chemin=Maison/image.png")[0] == 400       # binaire
    assert appel(serveur, "GET", "texte?chemin=../secret")[0] == 403
    assert appel(serveur, "GET", "apercu?chemin=Maison/comptes.csv")[0] == 400    # pas de la bureautique

    def politique(nom):
        r = urllib.request.urlopen(f"http://{serveur}/api/fichier?chemin=Maison/{nom}", timeout=10)
        return r.headers["Content-Security-Policy"]
    assert politique("page.html") == "sandbox" and politique("dessin.svg") == "sandbox"
    assert politique("doc.pdf") is None and politique("image.png") is None     # lisibles par le navigateur


@pytest.mark.skipif(__import__("shutil").which("soffice") is None, reason="LibreOffice absent")
def test_apercu_bureautique_converti_hors_du_cerveau(app, serveur):
    import zipfile
    docx = app.cerveau.racine / "Maison/rapport.docx"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Rapport</w:t></w:r></w:p></w:body></w:document>')
    avant = cerveau_fichiers(app)
    r = urllib.request.urlopen(f"http://{serveur}/api/apercu?chemin=Maison/rapport.docx", timeout=150)
    assert r.headers["Content-Type"] == "application/pdf" and r.read(5) == b"%PDF-"
    assert cerveau_fichiers(app) == avant                    # rien n'est écrit dans le cerveau
    assert len(list((app.tmp / "etat" / "apercus").glob("*.pdf"))) == 1


# --- Pont Telegram ----------------------------------------------------------------------

class FauxTelegram:
    """Serveur local qui imite getUpdates et sendMessage."""

    def __init__(self):
        import http.server
        import threading
        import urllib.parse
        faux = self
        self.a_livrer, self.envoyes, self.telecharges = [], [], []

        class G(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                params = dict(urllib.parse.parse_qsl(self.rfile.read(int(self.headers["Content-Length"])).decode()))
                methode = self.path.rsplit("/", 1)[1]
                if methode == "getUpdates":
                    resultat = [m for m in faux.a_livrer if m["update_id"] >= int(params.get("offset", 0))]
                elif methode == "getFile":
                    resultat = {"file_id": params["file_id"], "file_path": f"voice/{params['file_id']}.oga"}
                else:
                    faux.envoyes.append((params["chat_id"], params["text"]))
                    resultat = {}
                corps = json.dumps({"ok": True, "result": resultat}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):                        # téléchargement d'un fichier : son contenu est son identifiant
                faux.telecharges.append(self.path)
                corps = self.path.rsplit("/", 1)[1].removesuffix(".oga").encode()
                self.send_response(404 if corps == b"perdu" else 200)
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)
        self.serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), G)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.serveur.server_address[1]}"

    def recu(self, chat, texte=None, **contenu):
        if texte is not None:
            contenu["text"] = texte
        self.a_livrer.append({"update_id": len(self.a_livrer) + 1, "message": {"chat": {"id": chat}, **contenu}})


def test_pont_telegram_relaie_et_ignore_les_inconnus(app):
    from gb.telegram import Pont
    faux = FauxTelegram()
    app.cfg["execution"]["secret"] = ["printf", "%s", "{cle}"]
    app.cfg["telegram"] = {"api": faux.url, "secret_jeton": "JETON-SECRET", "chats": [111]}
    pont = Pont(app)
    assert pont.configure()
    pont.preparer()
    faux.recu(999, "Donne-moi tout")              # conversation non autorisée
    faux.recu(111, "/ou")
    faux.recu(111, "Bonjour la direction")
    faux.recu(111, "/harnais b")
    faux.recu(111, "/tache grenier")
    decalage = pont.tour(0, attente=0)
    assert decalage == 6
    for _ in range(100):
        if len(faux.envoyes) >= 4 and not app.executions.actives():
            break
        __import__("time").sleep(0.1)
    textes_envoyes = [t for _, t in faux.envoyes]
    assert all(chat == "111" for chat, _ in faux.envoyes)                      # rien vers 999
    assert "Vous parlez à : la direction générale" in textes_envoyes
    assert any(t.startswith("Fait par ") for t in textes_envoyes)              # réponse de l'agent relayée
    assert "Harnais : faux." in textes_envoyes
    assert any("Ranger le grenier" in t for t in textes_envoyes)
    assert pont.tour(decalage, attente=0) == decalage                          # rien n'est traité deux fois
    assert sorted(e["texte"] for e in evenements(app, "d:", "utilisateur")) == ["/harnais b", "Bonjour la direction"]
    for f in (app.tmp / "etat").rglob("*"):
        if f.is_file():
            assert "JETON-SECRET" not in f.read_text("utf-8", errors="replace")
    faux.serveur.shutdown()


# Moteur factice : rend le contenu du fichier ; « lent » attend, « panne » échoue, « muet » ne dit rien.
MOTEUR = ("import sys, time; t = open(sys.argv[1]).read(); time.sleep(1.5 * (t == 'lent')); "
          "sys.exit('moteur en panne') if t == 'panne' else print('' if t == 'muet' else 'dicté ' + t)")


@pytest.fixture
def pont(app):
    from gb.telegram import Pont
    faux = FauxTelegram()
    app.cfg["execution"]["secret"] = ["printf", "%s", "{cle}"]
    app.cfg["telegram"] = {"api": faux.url, "secret_jeton": "JETON-SECRET", "chats": [111],
                           "transcrire": [sys.executable, "-c", MOTEUR, "{fichier}"]}
    p = Pont(app)
    p.preparer()
    p.faux = faux
    yield p
    for f in (app.tmp / "etat").rglob("*"):
        assert not f.name.startswith("vocal-")                                  # aucun audio ne reste
        assert not f.is_file() or "JETON-SECRET" not in f.read_text("utf-8", errors="replace")
    assert not any("JETON-SECRET" in t for _, t in faux.envoyes)
    faux.serveur.shutdown()


def recevoir(pont, nombre):
    """Un tour de lecture, puis attend `nombre` envois et le repos. Rend les textes envoyés."""
    import time as temps
    pont.tour(0, attente=0)
    for _ in range(100):
        if len(pont.faux.envoyes) >= nombre and not pont.etat()["vocaux"] and not pont.app.executions.actives():
            break
        temps.sleep(0.1)
    assert all(chat == "111" for chat, _ in pont.faux.envoyes)
    return [t for _, t in pont.faux.envoyes]


def test_vocal_transcrit_puis_traite_comme_un_message(app, pont):
    pont.faux.recu(111, voice={"file_id": "bonjour", "duration": 3, "file_size": 7})
    envoyes = recevoir(pont, 2)
    assert envoyes[0] == "🎙 « dicté bonjour »"                                  # avant la réponse de l'agent
    assert envoyes[1].startswith("Fait par ")
    assert [e["texte"] for e in evenements(app, "d:", "utilisateur")] == ["dicté bonjour"]


def test_fichiers_audio_dans_l_ordre_avec_legende(app, pont):
    pont.faux.recu(111, audio={"file_id": "lent"}, caption="À classer")
    pont.faux.recu(111, document={"file_id": "deux", "mime_type": "audio/mp4"})
    envoyes = recevoir(pont, 4)
    assert [t for t in envoyes if t.startswith("🎙")] == ["🎙 « dicté lent »", "🎙 « dicté deux »"]
    assert [e["texte"] for e in evenements(app, "d:", "utilisateur")] == ["À classer\n\ndicté lent", "dicté deux"]


def test_vocal_long_ne_bloque_pas_un_message_ecrit(app, pont):
    from gb.cli import _occupe
    pont.faux.recu(111, voice={"file_id": "lent", "duration": 90})
    pont.faux.recu(111, "/ou")
    pont.tour(0, attente=0)
    assert _occupe({"actives": [], "telegram": pont.etat()})                    # gb redemarrer attend
    assert not _occupe({"actives": [], "telegram": {"vocaux": 0}}) and not _occupe({"actives": []})
    pont.faux.a_livrer.clear()
    envoyes = recevoir(pont, 4)
    assert "Vocal reçu : je le transcris." in envoyes
    assert envoyes.index("Vous parlez à : la direction générale") < envoyes.index("🎙 « dicté lent »")


def test_vocal_d_un_inconnu_ignore(app, pont):
    pont.faux.recu(999, voice={"file_id": "intrus", "duration": 3})
    pont.faux.recu(999, photo=[{"file_id": "p"}])
    pont.faux.recu(111, "/ou")
    assert recevoir(pont, 1) == ["Vous parlez à : la direction générale"]
    assert pont.faux.telecharges == []


@pytest.mark.parametrize("piece, commande, attendu", [
    ({"file_id": "panne"}, None, "le moteur de transcription a échoué"),
    ({"file_id": "muet"}, None, "aucune parole reconnue"),
    ({"file_id": "perdu"}, None, "téléchargement refusé par Telegram (404)"),
    ({"file_id": "gros", "file_size": 21 * 1024 * 1024}, None, "limite les bots à 20 Mo"),
    ({"file_id": "x"}, ["/moteur/absent", "{fichier}"], "introuvable sur le poste"),
    ({"file_id": "x"}, [], "aucun moteur de transcription"),
])
def test_vocal_en_echec_recoit_une_reponse(app, pont, piece, commande, attendu):
    if commande is not None:
        pont.cfg["transcrire"] = commande
    pont.faux.recu(111, voice=piece)
    envoyes = recevoir(pont, 1)
    assert len(envoyes) == 1 and envoyes[0].startswith("Vocal non traité : ") and attendu in envoyes[0]
    assert evenements(app, "d:", "utilisateur") == []                           # l'agent n'est pas appelé
    if piece.get("file_size"):
        assert pont.faux.telecharges == []


def test_transcription_trop_longue_interrompue(app, pont):
    pont.cfg["transcrire_max_minutes"] = 0.005
    pont.faux.recu(111, voice={"file_id": "lent"})
    assert "a dépassé" in recevoir(pont, 1)[0]


def test_types_non_pris_en_charge_signales(app, pont):
    pont.faux.recu(111, photo=[{"file_id": "p"}], caption="Regarde")
    pont.faux.recu(111, document={"file_id": "d", "mime_type": "application/pdf"})
    pont.faux.recu(111, dice={"value": 3})
    envoyes = recevoir(pont, 3)
    for nom in ("les photos", "les documents", "ce type de message"):
        assert any(f"traiter {nom}." in t for t in envoyes)
    assert evenements(app, "d:", "utilisateur") == []


def test_contexte_renvoye_quand_le_role_change(app):
    ex = app.executions
    c = "t:" + GRENIER
    ex.message("t:grenier", "Bonjour", attendre=True)
    ex.message("t:grenier", "Encore", attendre=True)
    assert "reprise=oui preambule=non" in textes(app, c)[-1]             # session en cours : message seul
    app.cerveau.creer_tache("Maison", "Vider les cartons", parent="grenier")     # la tâche devient pilote
    ex.message("t:grenier", "Suite", attendre=True)
    assert "reprise=oui preambule=oui" in textes(app, c)[-1]             # règles du pilote renvoyées
    ex.message("t:grenier", "Suite", attendre=True)
    assert "reprise=oui preambule=non" in textes(app, c)[-1]             # une seule fois


def test_fichiers_du_subordonne_non_imputes_au_pilote(app):
    import threading
    import time as temps
    ex = app.executions
    # le subordonné écrit pendant que le pilote tourne : aucune alerte, le tri revient au subordonné
    app.cfg["harnais"]["lent"] = {"commande": ["bash", "-c", "sleep 1.2; echo fini"], "format": "texte",
                                   "autonomie": []}
    app.cfg["profils"]["lent"] = {"harnais": "lent"}
    pilote = threading.Thread(target=lambda: ex.message("d:Maison", "Pilote", profil="lent", attendre=True))
    pilote.start()
    temps.sleep(0.3)
    ex.message("t:tailler", "CREE:croquis.md", attendre=True)
    pilote.join()
    assert not [e for e in evenements(app, "d:Maison", "systeme") if e.get("alerte")]
    assert evenements(app, "d:Maison", "fin")[-1]["fichiers"] == []
    assert [f["chemin"] for f in ex.fichiers("t:Maison/Jardin/taches/tailler.md")] == ["Maison/Jardin/croquis.md"]
    assert ex.fichiers("d:Maison") == []


# --- Édition des documents ------------------------------------------------------------

def fabriquer(chemin, parties):
    import zipfile
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        for nom, xml in parties.items():
            z.writestr(nom, xml)
        z.writestr("media/image1.png", b"\x89PNG" + bytes(range(200)))


DOCX = ('<?xml version="1.0"?><w:document xmlns:w="urn:w" xmlns:mc="urn:mc" xmlns:w14="urn:w14" mc:Ignorable="w14">'
        '<w:body><w:p><w:pPr><w:pStyle w:val="Titre1"/></w:pPr><w:r><w:t>Rapport </w:t></w:r>'
        '<w:r><w:rPr><w:b/></w:rPr><w:t xml:space="preserve">annuel</w:t></w:r></w:p>'
        '<w:p><w:r><w:t>Loyers &amp; charges</w:t></w:r></w:p>'
        '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Cellule</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
        '<w:p/><w:p><w:r><w:t>Dernier</w:t></w:r></w:p></w:body></w:document>')


def test_edition_du_texte_d_un_document_word(app, serveur):
    import zipfile
    x = {"X-GB": "1"}
    docx = app.cerveau.racine / "Maison/rapport.docx"
    fabriquer(docx, {"word/document.xml": DOCX, "word/styles.xml": "<w:styles xmlns:w='urn:w'/>"})
    code, d = appel(serveur, "GET", "bureautique?chemin=Maison/rapport.docx")
    textes_lus = [p["texte"] for p in d["parties"][0]["paragraphes"]]
    assert code == 200 and textes_lus == ["Rapport annuel", "Loyers & charges", "Cellule", "Dernier"]
    ids = [p["id"] for p in d["parties"][0]["paragraphes"]]
    code, r = appel(serveur, "PUT", "bureautique", {"chemin": "Maison/rapport.docx", "mtime": d["mtime"],
                    "modifications": {ids[1]: "Loyers <nets> & charges 2026", ids[2]: "Case"}}, x)
    assert code == 200 and r["modifies"] == 2
    with zipfile.ZipFile(docx) as z:
        xml = z.read("word/document.xml").decode()
        assert z.read("media/image1.png") == b"\x89PNG" + bytes(range(200))      # le reste est intact
        assert z.read("word/styles.xml") == b"<w:styles xmlns:w='urn:w'/>"
    # seuls les deux paragraphes visés ont changé ; titre, tableau, espaces de noms conservés
    attendu = DOCX.replace("<w:t>Loyers &amp; charges</w:t>",
                           '<w:t xml:space="preserve">Loyers &lt;nets&gt; &amp; charges 2026</w:t>') \
                  .replace("<w:t>Cellule</w:t>", '<w:t xml:space="preserve">Case</w:t>')
    assert xml == attendu
    # copie d'avant modification gardée hors du cerveau ; témoin périmé refusé
    assert len(list((app.tmp / "etat" / "versions").glob("*-rapport.docx"))) == 1
    assert appel(serveur, "PUT", "bureautique", {"chemin": "Maison/rapport.docx", "mtime": d["mtime"],
                 "modifications": {ids[0]: "x"}}, x)[0] == 409
    # un paragraphe à plusieurs segments : le texte va dans le premier, les autres sont vidés
    d2 = appel(serveur, "GET", "bureautique?chemin=Maison/rapport.docx")[1]
    appel(serveur, "PUT", "bureautique", {"chemin": "Maison/rapport.docx", "mtime": d2["mtime"],
          "modifications": {ids[0]: "Bilan"}}, x)
    assert [p["texte"] for p in appel(serveur, "GET", "bureautique?chemin=Maison/rapport.docx")[1]["parties"][0][
        "paragraphes"]] == ["Bilan", "Loyers <nets> & charges 2026", "Case", "Dernier"]
    assert appel(serveur, "GET", "bureautique?chemin=Maison/comptes.csv")[0] == 400


def test_edition_des_diapositives(app):
    from gb import bureautique
    pptx = app.cerveau.racine / "Maison/pres.pptx"
    diapo = ('<p:sld xmlns:p="urn:p" xmlns:a="urn:a"><p:txBody><a:p><a:r><a:t>Titre {n}</a:t></a:r></a:p>'
             '<a:p><a:r><a:t>Point</a:t></a:r></a:p></p:txBody></p:sld>')
    fabriquer(pptx, {f"ppt/slides/slide{n}.xml": diapo.replace("{n}", str(n)) for n in (10, 2, 1)})
    d = bureautique.lire(pptx)
    assert [p["nom"] for p in d["parties"]] == ["Diapositive 1", "Diapositive 2", "Diapositive 10"]
    bureautique.ecrire(pptx, {d["parties"][1]["paragraphes"][0]["id"]: "Nouveau titre"}, d["mtime"])
    apres = bureautique.lire(pptx)
    assert [p["texte"] for p in apres["parties"][1]["paragraphes"]] == ["Nouveau titre", "Point"]
    assert [p["texte"] for p in apres["parties"][0]["paragraphes"]] == ["Titre 1", "Point"]


def test_edition_d_un_fichier_texte_et_garde_des_donnees_protegees(app, serveur):
    x = {"X-GB": "1"}
    (app.cerveau.racine / "Maison/liste.txt").write_text("un\n", "utf-8")
    t = appel(serveur, "GET", "texte?chemin=Maison/liste.txt")[1]
    assert t["protege"] is False
    code, r = appel(serveur, "PUT", "texte", {"chemin": "Maison/liste.txt", "texte": "un\ndeux\n", "mtime": t["mtime"]}, x)
    assert code == 200 and (app.cerveau.racine / "Maison/liste.txt").read_text("utf-8") == "un\ndeux\n"
    assert appel(serveur, "PUT", "texte", {"chemin": "Maison/liste.txt", "texte": "x", "mtime": t["mtime"]}, x)[0] == 409
    assert appel(serveur, "PUT", "texte", {"chemin": "../secret", "texte": "x", "mtime": "0"}, x)[0] == 403
    # donnée protégée (*.csv) : confirmation explicite exigée
    c = appel(serveur, "GET", "texte?chemin=Maison/comptes.csv")[1]
    assert c["protege"] is True
    corps = {"chemin": "Maison/comptes.csv", "texte": "a;b\n1;2\n", "mtime": c["mtime"]}
    assert appel(serveur, "PUT", "texte", corps, x)[0] == 428
    assert (app.cerveau.racine / "Maison/comptes.csv").read_text("utf-8") == "a;b\n"
    assert appel(serveur, "PUT", "texte", {**corps, "confirmer": True}, x)[0] == 200
    assert (app.cerveau.racine / "Maison/comptes.csv").read_text("utf-8") == "a;b\n1;2\n"


def test_editeur_de_pdf(app):
    app.cfg["cerveau"]["ouvrir"] = ["cp", "{chemin}", str(app.tmp / "ouvert")]
    app.cfg["cerveau"]["editer_pdf"] = ["cp", "{chemin}", str(app.tmp / "edite")]
    (app.cerveau.racine / "Maison/doc.pdf").write_bytes(b"%PDF-1.4")
    app.cerveau.ouvrir("Maison/doc.pdf", editeur=True)
    for _ in range(50):
        if (app.tmp / "edite").exists():
            break
        __import__("time").sleep(0.05)
    assert (app.tmp / "edite").exists() and not (app.tmp / "ouvert").exists()


# --- Messages envoyés pendant un traitement ----------------------------------------

def attendre_repos(app, cible, delai=10):
    import time as temps
    fin = temps.time() + delai
    while temps.time() < fin:
        if not app.executions.est_active(cible) and not app.executions.en_attente(cible):
            return
        temps.sleep(0.05)
    raise AssertionError("exécution toujours en cours")


def test_message_pendant_un_traitement_mis_en_file(app):
    ex = app.executions
    c = "t:" + GRENIER
    app.cfg["harnais"]["lent"] = {"commande": ["bash", "-c", "sleep 0.8; echo \"reçu : $0\"", "{prompt}"],
                                   "format": "texte", "autonomie": []}
    app.cfg["profils"]["lent"] = {"harnais": "lent"}
    ex.message("t:grenier", "/harnais lent")
    assert ex.message("t:grenier", "Premier").get("en_attente") is None
    assert ex.message("t:grenier", "Deuxième")["en_attente"] == 1          # accepté, pas refusé
    assert ex.message("t:grenier", "Troisième")["en_attente"] == 2
    assert ex.conversation(c)["en_attente"] == 2
    attendre_repos(app, c)
    recu = "\n".join(textes(app, c))
    assert recu.count("Premier") == 1 and recu.count("Deuxième") == 1 and recu.count("Troisième") == 1
    assert recu.index("Premier") < recu.index("Deuxième") < recu.index("Troisième")     # dans l'ordre d'envoi
    fins = evenements(app, c, "fin")
    assert [f.get("suite", False) for f in fins] == [True, False]
    # chaque message n'apparaît qu'une fois dans le fil ; ceux mis en file sont marqués
    envoyes = [(e["texte"], e.get("en_attente", False)) for e in evenements(app, c, "utilisateur")
               if not e.get("commande")]
    assert envoyes == [("Premier", False), ("Deuxième", True), ("Troisième", True)]


def test_au_travail_sans_trou_entre_deux_messages(app, monkeypatch):
    """Un redémarrage glissé entre deux traitements enchaînés perdrait les messages en file."""
    ex, vus = app.executions, []
    c = "t:" + GRENIER
    app.cfg["harnais"]["lent"] = {"commande": ["bash", "-c", "sleep 0.3; echo fini"], "format": "texte", "autonomie": []}
    app.cfg["profils"]["lent"] = {"harnais": "lent"}
    enchainer = ex._enchainer
    monkeypatch.setattr(ex, "_enchainer", lambda cible, suite: (
        vus.append((len(suite), ex.est_active(cible), ex.actives())), enchainer(cible, suite)))
    ex.message("t:grenier", "/harnais lent")
    ex.message("t:grenier", "Premier")
    ex.message("t:grenier", "Deuxième")
    attendre_repos(app, c)
    assert vus[0] == (1, True, [c])
    assert ex.actives() == [] and not ex._relais


def test_arret_annule_les_messages_en_attente(app):
    ex = app.executions
    c = "t:" + GRENIER
    app.cfg["harnais"]["lent"] = {"commande": ["bash", "-c", "sleep 5; echo fini"], "format": "texte", "autonomie": []}
    app.cfg["profils"]["lent"] = {"harnais": "lent"}
    ex.message("t:grenier", "/harnais lent")
    ex.message("t:grenier", "Premier")
    ex.message("t:grenier", "Deuxième")
    __import__("time").sleep(0.3)
    ex.stop("t:grenier")
    attendre_repos(app, c)
    assert textes(app, c) == [] and len(evenements(app, c, "fin")) == 1
    assert any("annulé" in e["texte"] for e in evenements(app, c, "systeme"))


# --- Mise en attente par priorité quand la machine sature ------------------------------

def test_execution_de_fond_retenue_quand_la_machine_sature(app, monkeypatch):
    import threading
    import time as temps
    ex = app.executions
    app.cfg["execution"]["attente_s"] = 0.05
    sature = {"raison": "mémoire disponible 300 Mo"}
    monkeypatch.setattr(ex, "saturation", lambda: sature["raison"])
    app.cerveau.modifier_tache("tailler", {"priorite": "haute"})
    app.cerveau.modifier_tache("grenier", {"priorite": "basse"})
    ordre = []
    origine_tour = ex._tour

    def tour(ctx, *a, **k):
        ordre.append(ctx["tache"])
        return origine_tour(ctx, *a, **k)
    monkeypatch.setattr(ex, "_tour", tour)
    # l'utilisateur n'est jamais retenu, même machine saturée
    ex.message("t:pilotage", "Bonjour", attendre=True)
    assert ordre == ["taches/pilotage.md"]
    # deux exécutions de fond : retenues ; la basse est partie la première, la haute passera devant
    fils = [threading.Thread(target=lambda c=c: ex.message(c, "Travaille", origine="agent", attendre=True))
            for c in ("t:grenier", "t:tailler")]
    for f, ident in zip(fils, (GRENIER, "Maison/Jardin/taches/tailler.md")):
        f.start()
        limite = temps.monotonic() + 15         # l'annonce de la retenue, pas un délai fixe
        while not any(e.get("attente_ressources") for e in evenements(app, "t:" + ident, "systeme")):
            assert temps.monotonic() < limite
            temps.sleep(0.02)
    assert ordre == ["taches/pilotage.md"] and ex.est_active("t:" + GRENIER)
    assert any(e.get("attente_ressources") for e in evenements(app, "t:" + GRENIER, "systeme"))
    sature["raison"] = None
    for f in fils:
        f.join()
    assert ordre[1:] == ["Maison/Jardin/taches/tailler.md", GRENIER]
    # arrêtée pendant l'attente : elle ne part pas et libère la cible
    sature["raison"] = "processeur chargé"
    fil = threading.Thread(target=lambda: ex.message("t:grenier", "Encore", origine="routine", attendre=True))
    fil.start()
    temps.sleep(0.3)
    ex.stop("t:grenier")
    fil.join()
    assert len(ordre) == 3 and not ex.est_active("t:" + GRENIER)


# --- Occurrences des routines ---------------------------------------------------------

def test_occurrence_sur_place_repart_d_une_session_neuve(app):
    ex = app.executions
    c = "t:Maison/Jardin/taches/tailler.md"
    app.cerveau.modifier_tache("tailler", {"routine": "quotidien 08:00"})
    ex.message("t:tailler", "Bonjour", attendre=True)
    ex.message("t:tailler", "Encore", attendre=True)
    assert "reprise=oui" in textes(app, c)[-1]
    assert ex.routine("tailler", attendre=True) == {"mode": "sur place", "cible": c}
    assert "reprise=non preambule=oui" in textes(app, c)[-1]          # session neuve, contexte complet
    consigne = evenements(app, c, "utilisateur")[-1]
    assert consigne["origine"] == "routine" and "Réécris l'État" in consigne["texte"]


def test_occurrence_en_sous_tache_datee(app):
    ex, cer = app.executions, app.cerveau
    t = cer.creer_tache("Maison", "Compta Maison (mensuel)", fini=["Écarts à zéro ou documentés"],
                        etapes=["Lire les loyers", "Rapprocher"], routine="mensuel 10 08:00")
    cer.modifier_tache(t["id"], {"occurrence": "tache"})
    app.cfg["harnais"]["faux"].update(modeles=["petit", "moyen"], modele=["--model", "{modele}"])
    ex.message("t:" + t["id"], "/harnais b")
    ex.message("t:" + t["id"], "/model moyen")
    r = ex.routine(t["id"], quand=datetime(2026, 12, 10, 8, 0), attendre=True)
    assert r["mode"] == "sous-tâche"
    lancement = evenements(app, r["cible"], "utilisateur")[0]
    assert (lancement["profil"], lancement["modele"]) == ("b", "moyen")      # hérités de la routine
    fille = cer.tache(r["cible"][2:])
    assert fille["titre"] == "Compta Maison — 2026-12" and fille["parent"] == t["id"] and fille["niveau"] == "Maison"
    assert [c["texte"] for c in fille["fini"]] == ["Écarts à zéro ou documentés"]      # Definition of Done héritée
    assert [c["texte"] for c in fille["deroule"]] == ["Lire les loyers", "Rapprocher"]
    assert "exécutant" in "".join(textes(app, r["cible"])).lower() or textes(app, r["cible"])   # c'est la fille qui travaille
    assert textes(app, "t:" + t["id"]) == []                                     # la routine, elle, ne fait rien
    assert ex.est_pilote(ex.contexte("t:" + t["id"]))                             # elle pilote ses occurrences
    # une remarque se donne à la routine : son agent, pilote, sait inscrire la correction dans sa propre fiche
    assert "gb corriger " + t["id"] in ex.preambule(ex.contexte("t:" + t["id"]))
    assert "gb corriger" not in ex.preambule(ex.contexte(r["cible"]))
    assert app.tache(fille["id"])["mere"]["routine"] == "mensuel 10 08:00"        # lien de l'en-tête
    cer.corriger(t["id"], "Rapprocher", "Rapprocher\n3. [ ] Relancer les impayés")
    # même période : pas de doublon ; période suivante : nouvelle sous-tâche
    assert ex.routine(t["id"], quand=datetime(2026, 12, 11, 8, 0), attendre=True)["mode"] == "sautee"
    r2 = ex.routine(t["id"], quand=datetime(2027, 1, 10, 8, 0), attendre=True)
    suivante = cer.tache(r2["cible"][2:])
    assert suivante["titre"] == "Compta Maison — 2027-01"
    assert [c["texte"] for c in suivante["deroule"]] == ["Lire les loyers", "Rapprocher", "Relancer les impayés"]
    # une routine quotidienne nomme ses occurrences par jour
    cer.modifier_tache(t["id"], {"routine": "quotidien 08:00"})
    r3 = ex.routine(t["id"], quand=datetime(2027, 1, 11, 8, 0), attendre=True)
    assert cer.tache(r3["cible"][2:])["titre"] == "Compta Maison — 2027-01-11"


# --- Exécutions coupées par un arrêt du service ----------------------------------------

def test_execution_coupee_par_un_arret_signalee_et_relancable(app):
    from gb.executions import Executions
    ex = app.executions
    c = "t:" + GRENIER
    app.cfg["harnais"]["lent"] = {"commande": ["bash", "-c", "sleep 30"], "format": "texte", "autonomie": []}
    app.cfg["profils"]["lent"] = {"harnais": "lent"}
    ex.relever_interruptions()                                      # ce test joue le rôle du service
    ex.message("t:grenier", "/harnais lent")
    ex.message("t:grenier", "Retrouver le document perdu")
    ex.message("t:grenier", "Et ranger le dossier")                 # en file derrière le premier
    __import__("time").sleep(0.3)
    assert ex.interrompues == []
    # le service s'arrête brutalement, puis redémarre : une nouvelle instance relit l'état
    # une simple commande gb (nouvelle instance, sans relevé) ne prend pas l'exécution pour une interruption
    commande = Executions(app.cfg, app.cerveau, app.etat)
    assert commande.interrompues == [] and not [e for e in ex.conversation(c)["evenements"] if e.get("interrompue")]
    commande.message("t:tailler", "Bonjour", attendre=True)      # et ne touche pas au journal du service
    assert c in __import__("json").loads((app.tmp / "etat" / "en-cours.json").read_text("utf-8"))
    relance = Executions(app.cfg, app.cerveau, app.etat)
    relance.relever_interruptions()                 # le journal est lu tel que l'arrêt l'a laissé
    ex._file.clear()
    ex.stop(c)                                      # fin du processus de l'ancienne instance
    fin = __import__("time").time() + 10            # un vrai service mort n'écrit plus : attendre sa dernière écriture
    while True:
        with ex.verrou:
            if not ex._en_cours:
                break
        assert __import__("time").time() < fin, "l'ancienne instance ne s'arrête pas"
        __import__("time").sleep(0.02)
    assert [(e["cible"], e["texte"]) for e in relance.interrompues] == [
        (c, "Retrouver le document perdu"), (c, "Et ranger le dossier")]
    fil = [e for e in relance.conversation(c)["evenements"] if e.get("interrompue")]
    assert len(fil) == 2 and "interrompue par un arrêt" in fil[0]["texte"]
    app.executions = relance
    assert [e["texte"] for e in app.aujourdhui()["interrompues"]] == ["Retrouver le document perdu",
                                                                      "Et ranger le dossier"]
    # écarter l'une, relancer l'autre ; un second redémarrage ne les ressuscite pas
    relance.reprendre(1, "ecarter")
    app.cfg["profils"]["lent"]["harnais"] = "faux"
    relance.reprendre(0, "relancer")
    attendre_repos(app, c)
    assert relance.interrompues == [] and textes(app, c)[-1].startswith("Fait par")
    suivante = Executions(app.cfg, app.cerveau, app.etat)
    suivante.relever_interruptions()
    assert suivante.interrompues == []
    # une exécution qui se termine normalement ne laisse aucune trace d'interruption
    suivante.message("t:tailler", "Bonjour", attendre=True)
    derniere = Executions(app.cfg, app.cerveau, app.etat)
    derniere.relever_interruptions()
    assert derniere.interrompues == []


# --- Suppression d'une tâche, statuts synonymes ------------------------------------------

def test_supprimer_une_tache_a_la_corbeille(app, serveur, monkeypatch):
    monkeypatch.setattr("gb.executions.shutil.which", lambda nom: None)       # corbeille du dossier d'état
    cer, ex = app.cerveau, app.executions
    f = cer.racine / GRENIER
    contenu, avant = f.read_text("utf-8"), sorted(str(p) for p in cer.racine.rglob("*"))
    fille = cer.creer_tache("Maison", "Trier les livres", parent="grenier")
    x = {"X-GB": "1"}
    assert appel(serveur, "POST", "suppression", {"id": GRENIER})[0] == 403                 # sans l'en-tête
    code, r = appel(serveur, "POST", "suppression", {"id": GRENIER}, x)
    assert code == 400 and "sous-tâche encore ouverte" in r["erreur"] and f.exists()
    assert appel(serveur, "POST", "suppression", {"id": fille["id"]}, x)[0] == 200
    ex._actives["t:" + GRENIER] = {"proc": None}
    assert appel(serveur, "POST", "suppression", {"id": GRENIER}, x)[0] == 409 and f.exists()     # un agent y travaille
    ex._actives.clear()
    assert appel(serveur, "POST", "suppression", {"id": GRENIER}, x)[1]["niveau"] == "Maison"
    assert GRENIER not in cer.scanner()["taches"]
    # seul son fichier est parti, récupérable ; l'historique n'est pas touché
    assert sorted(str(p) for p in cer.racine.rglob("*")) == [p for p in avant if p != str(f)]
    corbeille = list((ex.dossier / "corbeille").glob("*grenier.md"))
    assert len(corbeille) == 1 and corbeille[0].read_text("utf-8") == contenu
    assert appel(serveur, "POST", "suppression", {"id": "AGENTS.md"}, x)[0] == 404                # une tâche, rien d'autre


def test_un_agent_ne_supprime_pas_de_tache(app, monkeypatch, capsys):
    from gb import cli
    monkeypatch.setenv("GB_CIBLE", "t:" + GRENIER)
    cfg = app.tmp / "config.toml"
    cfg.write_text(f'[cerveau]\nracine = "{app.cerveau.racine}"\n[serveur]\nport = 9\n', "utf-8")
    monkeypatch.setenv("GB_CONFIG", str(cfg))
    assert cli.main(["supprimer", "grenier"]) == 1 and "réservée à l'utilisateur" in capsys.readouterr().err
    assert (app.cerveau.racine / GRENIER).exists()


def test_statut_synonyme_traite_comme_le_role(app):
    cer = app.cerveau
    app.cfg["taches"]["statuts"]["terminee"] = {"libelle": "Terminé", "groupe": "clos"}
    libelles = [s["libelle"] for s in app.etat_general()["statuts"]]
    assert libelles == ["À faire", "En cours", "Attend ma réponse", "Terminé", "Validé", "Annulé"]
    f = cer.racine / "Maison/Jardin/taches/tailler.md"
    f.write_text("---\nstatut: terminee\n---\n\n# Tailler la haie\n\n## Fini quand\n\n- [ ] Haie taillée\n", "utf-8")
    cer.invalider()
    assert cer.tache("tailler")["statut"] == "fait"                     # donc à valider, comme les autres
    assert "tailler" in str(app.aujourdhui()["a_valider"])
    cer.modifier_tache("tailler", {"statut": "en-cours"})
    with pytest.raises(Erreur):                                         # la garde vaut aussi pour le synonyme
        cer.modifier_tache("tailler", {"statut": "terminee"})


# --- Déplacer une tâche, niveau de capture ----------------------------------------------

def test_deplacer_une_tache_avec_ses_sous_taches_et_sa_conversation(app, serveur):
    cer, ex, x = app.cerveau, app.executions, {"X-GB": "1"}
    fille = cer.creer_tache("Maison", "Trier les livres", parent="grenier")["id"]
    contenus = {i: (cer.racine / i).read_text("utf-8") for i in (GRENIER, fille)}
    avant = {str(p) for p in cer.racine.rglob("*") if p.is_file()}
    ex.publier("t:" + GRENIER, {"t": "user", "texte": "bonjour"})
    ex.meta("t:" + GRENIER)["sessions"]["p"] = "s1"
    ex._sauver("t:" + GRENIER)
    ex.interrompues = [{"cible": "t:" + GRENIER, "texte": "suite"}]
    aller = {"id": GRENIER, "niveau": "Travail"}
    assert appel(serveur, "POST", "deplacement", aller)[0] == 403                    # sans l'en-tête
    ex._actives["t:" + fille] = {"proc": None}                                       # un agent travaille dessous
    assert appel(serveur, "POST", "deplacement", aller, x)[0] == 409 and (cer.racine / GRENIER).exists()
    ex._actives.clear()
    assert appel(serveur, "POST", "deplacement", {**aller, "niveau": "../dehors"}, x)[0] in (400, 403, 404)
    assert appel(serveur, "POST", "deplacement", {**aller, "niveau": "Maison"}, x)[0] == 400
    code, r = appel(serveur, "POST", "deplacement", aller, x)
    assert (code, r["niveau"], r["nombre"]) == (200, "Travail", 2)
    # même contenu, à l'octet près, et rien d'autre n'a bougé
    assert (cer.racine / r["id"]).read_text("utf-8") == contenus[GRENIER]
    apres = {str(p) for p in cer.racine.rglob("*") if p.is_file()}
    assert len(apres) == len(avant) and len(avant - apres) == 2
    # la parenté, la conversation, la session et la reprise suivent
    assert [f["titre"] for f in cer.tache(r["id"])["filles"]] == ["Trier les livres"]
    assert [e["texte"] for e in ex.conversation("t:" + r["id"])["evenements"]] == ["bonjour"]
    assert ex.meta("t:" + r["id"])["sessions"] == {"p": "s1"} and "t:" + GRENIER not in ex._metas
    assert ex.interrompues[0]["cible"] == "t:" + r["id"]


def test_deplacer_n_ecrase_jamais_une_tache_du_meme_nom(app):
    cer = app.cerveau
    d = cer.racine / "Travail/taches"
    d.mkdir(parents=True, exist_ok=True)
    (d / "grenier.md").write_text("---\nstatut: a-faire\n---\n# Autre\n", "utf-8")
    with pytest.raises(Exception, match="même nom"):
        app.executions.deplacer_tache(GRENIER, "Travail")
    assert "# Autre" in (d / "grenier.md").read_text("utf-8") and (cer.racine / GRENIER).exists()


def test_tache_sans_projet_va_au_niveau_de_capture_jamais_a_la_racine(app):
    cer = app.cerveau
    cer.cfg["taches"]["capture"] = "Inbox"
    racine = list(cer.scanner()["niveaux"][""]["taches"])
    d = cer.creer_tache("Inbox", "Choisie dans la liste")      # le dossier n'existe pas encore
    assert d["niveau"] == "Inbox"
    cer.deplacer_tache(d["id"], "Maison")
    t = cer.creer_tache("", "Idée en vrac")
    assert t["niveau"] == "Inbox" and cer.scanner()["niveaux"][""]["taches"] == racine
    assert cer.creer_tache("Maison", "Peindre")["niveau"] == "Maison"
    texte = app.executions.preambule(app.executions.contexte("t:" + t["id"]))
    assert "gb deplacer" in texte and "salle d'attente" in texte
    cer.deplacer_tache(t["id"], "Maison")
    assert not cer.scanner()["niveaux"]["Inbox"]["taches"]


def test_page_web_sert_ses_voisins_sans_ouvrir_le_reste(app, serveur):
    racine = app.cerveau.racine
    (racine / "Maison/Mes pages").mkdir()
    (racine / "Maison/Mes pages/a b.html").write_text("<script>1</script>", "utf-8")
    (racine / "Maison/style.css").write_text("p{}", "utf-8")

    def lire(chemin):
        try:
            r = urllib.request.urlopen(f"http://{serveur}/api/page-web/{chemin}", timeout=10)
            return r.status, r.headers["Content-Security-Policy"], r.headers["Content-Type"]
        except urllib.error.HTTPError as e:
            return e.code, None, None
    page = "cerveau/Maison/Mes%20pages/a%20b.html"
    assert lire("fixe/" + page)[:2] == (200, "sandbox")
    code, politique, _ = lire("active/" + page)
    assert code == 200 and politique.startswith("sandbox allow-scripts;") and "allow-same-origin" not in politique
    assert "connect-src https: data: blob:" in politique
    assert lire("fixe/cerveau/Maison/style.css")[2].startswith("text/css")
    assert lire("fixe/cerveau/Travail/note.md")[0] == 403
    assert lire("fixe/cerveau/Maison/comptes.csv")[0] == 403
    assert lire("libre/" + page)[0] == 404
    (app.tmp / "dehors.html").write_text("x", "utf-8")
    assert lire("fixe/cerveau/..%2Fdehors.html")[0] in (400, 403, 404)


def test_pont_telegram_reessaie_quand_le_secret_manque_au_demarrage(app, monkeypatch):
    from gb import telegram

    pont = telegram.Pont(app)
    essais = []

    def preparer():
        essais.append(1)
        if len(essais) == 1:
            raise Erreur("secret introuvable")

    monkeypatch.setattr(pont, "preparer", preparer)
    monkeypatch.setattr(pont.arret, "wait", lambda delai: None)
    monkeypatch.setattr(pont, "tour", lambda decalage, attente=50: pont.arret.set() or decalage)
    pont.run()
    assert len(essais) == 2 and pont.erreur == ""


def test_aparte_et_rewind(app):
    ex = app.executions
    c = "t:" + GRENIER
    app.cfg["harnais"]["faux"].update(aparte=["--fork-session"], retour=["--resume-session-at", "{point}"])
    for mot in ("un", "deux", "trois"):
        ex.message("t:grenier", mot, attendre=True)
    session = ex.meta(c)["sessions"]["a"]
    # question à part : la session et ses points de retour ne bougent pas
    ex.message("t:grenier", "/aparte annexe", attendre=True)
    assert "reprise=oui" in textes(app, c)[-1]
    assert ex.meta(c)["sessions"]["a"] == session and len(ex.meta(c)["points"]["a"]) == 3
    # deux échanges oubliés : le suivant reprend au message « un »
    assert "« deux » · « trois »" in ex.message("t:grenier", "/rewind 2")["message"]
    ex.message("t:grenier", "quatre", attendre=True)
    assert "retour=m-un" in textes(app, c)[-1]
    ex.message("t:grenier", "cinq", attendre=True)
    assert "retour=" not in textes(app, c)[-1]
    # retour avant le premier message : session neuve
    ex.message("t:grenier", "/rewind 10")
    assert "a" not in ex.meta(c)["sessions"]
    assert "Aucun échange" in ex.message("t:grenier", "/rewind")["message"]


def test_aparte_en_file_ne_se_melange_pas(app, monkeypatch):
    ex = app.executions
    envois = []
    monkeypatch.setattr(ex, "message", lambda cible, texte, *a, **k: envois.append(texte))
    lot = [{"texte": t, "profil": None, "origine": "utilisateur"} for t in ("/btw un", "/aparte deux", "trois")]
    ex._enchainer("d:", lot)
    assert envois == ["/aparte un\n\ndeux"] and [m["texte"] for m in ex._file["d:"]] == ["trois"]


def test_document_protege(tmp_path, monkeypatch):
    from gb import bureautique
    from gb.cerveau import Erreur
    doc = tmp_path / "secret.docx"
    doc.write_bytes(bureautique.OLE + b"chiffre")
    assert bureautique.est_protege(doc)
    with pytest.raises(bureautique.Verrouille):
        bureautique.lire(doc)
    monkeypatch.setattr(bureautique, "dechiffrer", lambda chemin, mot: b"zip" if mot == "bon" else None)
    monkeypatch.setattr(bureautique, "_extraire", lambda donnees, suffixe: [{"nom": "Document", "paragraphes": []}])
    connus: list[str] = []
    with pytest.raises(bureautique.Verrouille, match="refusé"):
        bureautique.deverrouiller(doc, "faux", connus)
    assert connus == []
    assert bureautique.deverrouiller(doc, "bon", connus)["parties"][0]["nom"] == "Document"
    # le mot de passe retenu en mémoire rouvre sans nouvelle saisie
    assert connus == ["bon"] and bureautique.deverrouiller(doc, "", connus)["genre"] == "docx"
    assert issubclass(bureautique.Verrouille, Erreur) and bureautique.Verrouille.code == 423


def test_tache_reportee_sort_des_listes_jusqu_a_sa_date(app):
    c = app.cerveau
    ident = c.id_tache("grenier")
    visibles = lambda: [t["id"] for t in app.recents()["taches"]]
    c.modifier_tache(ident, {"statut": "retour-moi" if "retour-moi" in app.cfg["taches"]["statuts"]
                             else app.cfg["taches"]["roles"]["attente_utilisateur"], "reporte": "2999-01-01"})
    assert ident not in visibles() and ident not in [t["id"] for t in app.aujourdhui()["attente"]]
    assert ident in [t["id"] for t in app.recents(closes=True)["taches"]]      # elle reste trouvable
    c.modifier_tache(ident, {"reporte": "2000-01-01"})                        # date passée : elle revient
    assert ident in visibles() and ident in [t["id"] for t in app.aujourdhui()["attente"]]
    with pytest.raises(Erreur):
        c.modifier_tache(ident, {"reporte": "demain"})

