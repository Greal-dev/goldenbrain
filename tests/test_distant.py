"""Accès distant : chaque règle de sécurité est prouvée par un geste interdit qui échoue."""
import base64
import gzip
import http.client
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import date, timedelta

import pytest

from gb import api, distant, notifications, plateforme, qr, transcription
from gb.cerveau import Erreur
from outils import GB, chez, prive, programme
from test_executions import appel, miroir_indexe

sans_openssl = pytest.mark.skipif(not plateforme.trouver("openssl"), reason="openssl absent : ni clé ni signature")

NOM, COMPTE = "poste.exemple.ts.net", "moi@exemple.test"


@pytest.fixture
def porte(app, monkeypatch):
    perso = app.tmp / "perso"
    (perso / "Projets/plans/secrets").mkdir(parents=True)
    (perso / "Projets/voisin").mkdir()
    (perso / "Seul/sous").mkdir(parents=True)
    for rel, contenu in {
        "Projets/plans/maison.txt": "plan", "Projets/plans/coffre.kdbx": "x", "Projets/plans/.env": "x",
        "Projets/plans/secrets/a.txt": "x", "Projets/plans/config.yaml": "cle: sk-" + "a" * 40,
        "Projets/voisin/prive.txt": "x", "Seul/cite.pdf": "x", "Seul/autre.txt": "x", "Seul/sous/loin.txt": "x",
        "perso.txt": "x",
    }.items():
        (perso / rel).write_text(contenu, "utf-8")
    (perso / "Projets/plans/lien").symlink_to(perso / "Projets/voisin")
    chez(monkeypatch, perso)
    t = app.cerveau.racine / "Maison/Jardin/taches/tailler.md"
    t.write_text(t.read_text("utf-8") + "\nVoir `~/Projets/plans`, ~/Seul/cite.pdf puis ~/absent/x.txt et ~/perso.txt.\n",
                 "utf-8")
    app.cerveau.invalider()
    app.cfg["distant"].update(actif=True, nom=NOM, compte=COMPTE)
    s = api.creer_porte_distante(app, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s.server_address[1]
    s.shutdown()
    s.server_close()


def req(port, methode, chemin, corps=None, jeton=None, brut=None, **entetes):
    h = {"Host": NOM, "Tailscale-User-Login": COMPTE, "X-GB": "1"}
    if jeton:
        h["Cookie"] = f"{distant.COOKIE}={jeton}"
    h.update({k.replace("_", "-"): v for k, v in entetes.items()})
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request(methode, chemin, brut if brut is not None else json.dumps(corps) if corps is not None else None,
              {k: v for k, v in h.items() if v is not None})
    r = c.getresponse()
    contenu = r.read()
    try:
        d = json.loads(contenu)
    except ValueError:      # page, image ou corps compressé
        d = contenu
    return r.status, d, r.headers


@pytest.fixture
def jeton(app, porte):
    return app.appareils.associer(app.appareils.creer_code("Mobile", NOM)["code"], "")[0]


# --- Porte -------------------------------------------------------------------

def test_porte_fermee_par_defaut_et_jamais_publique(app):
    assert api.creer_porte_distante(app) is None and not app.porte_distante
    app.cfg["distant"].update(actif=True, nom=NOM, compte=COMPTE)
    for mauvais in ({"hote": "0.0.0.0"}, {"hote": "::"}, {"hote": "100.64.0.1"}, {"nom": ""}, {"compte": ""},
                    {"nom": "x.test/evil"}):
        garde = dict(app.cfg["distant"])
        app.cfg["distant"].update(mauvais)
        with pytest.raises(Erreur):
            api.creer_porte_distante(app, 0)
        api.ouvrir_porte_distante(app)          # le service, lui, continue
        assert not app.porte_distante
        app.cfg["distant"] = garde
    app.cfg["distant"]["actif"] = "oui"         # seul « true » ouvre
    assert api.creer_porte_distante(app) is None


def test_sans_jeton_rien_ne_sort(app, porte):
    for methode, chemin in (("GET", "/"), ("GET", "/index.html"), ("GET", "/app.js"), ("GET", "/sw.js"),
                            ("GET", "/api/etat"), ("GET", "/api/flux"), ("GET", "/api/fichier?chemin=Travail/note.md"),
                            ("GET", "/api/n-existe-pas"), ("POST", "/api/message"), ("POST", "/api/depot?cible=d:&nom=x"),
                            ("POST", "/api/appareils"), ("PATCH", "/api/tache")):
        code, d, _ = req(porte, methode, chemin, {} if methode != "GET" else None)
        assert code == 401, chemin
        assert b"Grenier" not in (d if isinstance(d, bytes) else json.dumps(d).encode())
    assert req(porte, "GET", "/api/etat", jeton="faux")[0] == 401
    for public in ("associer.html", "manifest.webmanifest", "icone-192.png"):
        assert req(porte, "GET", "/" + public)[0] == 200


def test_en_tetes_ne_rendent_pas_la_requete_locale(app, porte, jeton):
    locaux = {"Host": f"127.0.0.1:{porte}"}
    assert req(porte, "GET", "/api/etat", jeton=jeton, **locaux)[0] == 403
    assert req(porte, "GET", "/api/etat", X_Forwarded_For="127.0.0.1", X_Real_IP="127.0.0.1")[0] == 401
    assert req(porte, "GET", "/api/etat", jeton=jeton, Origin="https://malveillant.test")[0] == 403
    assert req(porte, "POST", "/api/case", {}, jeton=jeton, X_GB=None)[0] == 403
    for compte in (None, "autre@exemple.test"):
        assert req(porte, "GET", "/api/etat", jeton=jeton, Tailscale_User_Login=compte)[0] == 403
        assert req(porte, "GET", "/associer.html", Tailscale_User_Login=compte)[0] == 403
    code, d, h = req(porte, "GET", "/api/etat", jeton=jeton, Origin=f"https://{NOM}")
    assert code == 200 and d["distant"] == {"actif": True, "a_distance": True, "appareil": "Mobile"}


# --- Association -------------------------------------------------------------

def test_association_un_code_une_fois(app, porte, serveur):
    code, r = appel(serveur, "POST", "appareils", {"nom": "Mon mobile"}, {"X-GB": "1"})
    assert code == 200 and r["adresse"].startswith(f"https://{NOM}/associer.html#") and r["qr"].startswith("<svg")
    long = r["adresse"].split("#")[1]
    code, d, h = req(porte, "POST", "/api/association", {"code": long, "nom": ""})
    assert (code, d["nom"]) == (200, "Mon mobile")
    temoin = h["Set-Cookie"]
    assert all(x in temoin for x in ("__Host-gb=", "HttpOnly", "Secure", "SameSite=Strict", "Path=/"))
    jeton = temoin.split("=", 1)[1].split(";")[0]
    assert req(porte, "GET", "/api/etat", jeton=jeton)[0] == 200
    for rejoue in (long, r["code"]):
        assert req(porte, "POST", "/api/association", {"code": rejoue, "nom": ""})[0] == 401
    # seule l'empreinte est gardée, dans un fichier que l'utilisateur seul lit
    f = app.appareils.fichier
    assert jeton not in f.read_text("utf-8") and prive(f)
    assert appel(serveur, "GET", "appareils")[1]["annonce"]["nom"] == "Mon mobile"


def test_code_court_expire_et_essais_bloques(app, porte, monkeypatch):
    r = app.appareils.creer_code("a", NOM)
    assert app.appareils.associer(r["code"].lower().replace("-", " "), "")[1] == "a"
    r = app.appareils.creer_code("b", NOM)
    vrai = time.monotonic
    monkeypatch.setattr(distant.time, "monotonic", lambda: vrai() + distant.DUREE_CODE_S + 1)
    with pytest.raises(distant.NonAssocie):
        app.appareils.associer(r["code"], "")
    monkeypatch.setattr(distant.time, "monotonic", vrai)
    app.appareils._echecs = 0
    r = app.appareils.creer_code("c", NOM)
    for _ in range(5):
        assert req(porte, "POST", "/api/association", {"code": "FAUX"})[0] == 401
    assert req(porte, "POST", "/api/association", {"code": r["code"]})[0] == 401         # annulé
    r = app.appareils.creer_code("d", NOM)
    assert req(porte, "POST", "/api/association", {"code": r["code"]})[0] == 401         # bloqué une minute
    monkeypatch.setattr(distant.time, "monotonic", lambda: vrai() + distant.BLOCAGE_S + 1)
    assert app.appareils.associer(r["code"], "")[1] == "d"


def test_revocation_coupe_le_flux_ouvert(app, porte, jeton):
    c = http.client.HTTPConnection("127.0.0.1", porte, timeout=10)
    c.request("GET", "/api/flux?cible=*", headers={"Host": NOM, "Tailscale-User-Login": COMPTE,
                                                 "Cookie": f"{distant.COOKIE}={jeton}"})
    r = c.getresponse()
    assert r.status == 200 and r.readline().startswith(b": ouvert")
    env = {**os.environ, "GB_CONFIG": str(config_ecrite(app)), "GB_ETAT": str(app.executions.dossier),
           "GB_URL": "http://127.0.0.1:9", "GB_PYTHON": sys.executable}
    s = subprocess.run([GB, "appareil", "revoquer", "Mobile"],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert s.returncode == 0, s.stderr
    debut = time.monotonic()
    app.executions.publier("t:Maison/taches/grenier.md", {"t": "texte", "texte": "confidentiel"})
    app.executions.signaler()
    reste = r.read()                                    # rend la main : le serveur a fermé
    assert b"data:" not in reste and time.monotonic() - debut < 4
    assert req(porte, "GET", "/api/etat", jeton=jeton)[0] == 401


def config_ecrite(app):
    f = app.tmp / "config.toml"
    f.write_text(f"[cerveau]\nracine = '{app.cerveau.racine}'\n", "utf-8")
    return f


def test_dissociation_inactivite_et_fichier_illisible(app, porte, jeton):
    code, _, h = req(porte, "POST", "/api/dissociation", {}, jeton=jeton)
    assert code == 200 and "Max-Age=0" in h["Set-Cookie"]
    assert req(porte, "GET", "/api/etat", jeton=jeton)[0] == 401
    jeton = app.appareils.associer(app.appareils.creer_code("x", NOM)["code"], "")[0]
    liste = app.appareils._lire()
    liste[0]["vu"] = (date.today() - timedelta(days=31)).isoformat()
    app.appareils._ecrire(liste)
    assert req(porte, "GET", "/api/etat", jeton=jeton)[0] == 401
    app.appareils.fichier.write_text("[abîmé", "utf-8")
    assert req(porte, "GET", "/api/etat", jeton=jeton)[0] == 401


# --- Dossiers ----------------------------------------------------------------

def test_dossiers_cites_par_les_taches(app, porte, jeton):
    lire = lambda route: req(porte, "GET", "/api/" + route, jeton=jeton)[:2]
    code, d = lire("poste")
    assert [x["chemin"] for x in d["dossiers"]] == ["Projets/plans", "Seul"]       # ni voisin, ni dossier personnel
    d = lire("poste?chemin=Projets/plans")[1]
    assert [x["nom"] for x in d["documents"]] == ["config.yaml", "maison.txt"] and d["dossiers"] == []
    assert d["masques"] == 4 and "kdbx" not in json.dumps(d)          # .env, coffre, secrets, lien sortant
    d = lire("poste?chemin=Seul")[1]                                  # fichier cité : son dossier, sans les sous-dossiers
    assert [x["nom"] for x in d["documents"]] == ["autre.txt", "cite.pdf"] and d["dossiers"] == []
    assert lire("texte?source=poste&chemin=Projets/plans/maison.txt")[1]["texte"] == "plan"
    for interdit in ("Projets/plans/coffre.kdbx", "Projets/plans/.env", "Projets/plans/secrets/a.txt",
                     "Projets/plans/lien/prive.txt", "Projets/voisin/prive.txt", "Projets/plans/../voisin/prive.txt",
                     "Seul/sous/loin.txt", "perso.txt", "../../etc/passwd", "/etc/passwd", ".ssh/id_rsa"):
        for route in ("texte", "fichier", "apercu"):
            assert lire(f"{route}?source=poste&chemin={interdit}")[0] == 404, (route, interdit)
    for dossier in ("Projets", "Projets/voisin", "Seul/sous", "Projets/plans/secrets", "Projets/plans/lien", ".."):
        assert lire(f"poste?chemin={dossier}")[0] == 404, dossier
    assert lire("fichier?source=poste&chemin=Projets/plans/config.yaml")[0] == 403       # porte une clé
    noms = {x["chemin"] for x in lire("poste/recherche?q=t")[1]["documents"]} \
        | {x["chemin"] for x in lire("poste/recherche?q=txt")[1]["documents"]}
    assert "Projets/plans/maison.txt" in noms and "Seul/autre.txt" in noms
    assert not {n for n in noms if "voisin" in n or "loin" in n or "secrets" in n}
    code, d, _ = req(porte, "PUT", "/api/texte", {"source": "poste", "chemin": "Projets/plans/maison.txt",
                                                  "texte": "x", "mtime": "", "confirmer": True}, jeton=jeton)
    assert code == 403


def test_liens_a_distance_ouvrent_par_le_poste_ou_disparaissent(app, porte, jeton):
    refs = ["~/Projets/plans/maison.txt", "~/Projets/voisin/prive.txt", "~/Projets/plans/coffre.kdbx", "~/perso.txt",
            "Travail/note.md"]
    liens = req(porte, "POST", "/api/liens", {"refs": refs}, jeton=jeton)[1]["liens"]
    assert set(liens) == {refs[0], refs[4]}
    assert (liens[refs[0]]["source"], liens[refs[0]]["chemin"]) == ("poste", "Projets/plans/maison.txt")


def test_corps_non_lu_refuse(app, porte, jeton):
    """Un corps laissé dans la connexion serait pris pour la requête suivante du relais."""
    code, _, h = req(porte, "GET", "/api/etat", jeton=jeton, brut=b"GET /api/arbre HTTP/1.1\r\n\r\n")
    assert code == 400 and h["Connection"] == "close"
    assert req(porte, "GET", "/api/fichier?chemin=Travail/note.md", jeton=jeton)[2]["Cache-Control"] == "no-store"


def test_page_web_refusee_a_distance(app, porte, jeton):
    (app.cerveau.racine / "Maison/page.html").write_text("<p>x</p>", "utf-8")
    for mode in ("fixe", "active"):
        assert req(porte, "GET", f"/api/page-web/{mode}/cerveau/Maison/page.html", jeton=jeton)[0] in (403, 404)


def test_reponses_compressees_a_distance(app, porte, jeton):
    for n in range(40):
        app.cerveau.creer_tache("Maison", f"Tâche d'essai numéro {n}")
    code, d, h = req(porte, "GET", "/api/aujourdhui", jeton=jeton, Accept_Encoding="gzip")
    assert h.get("Content-Encoding") != "gzip" or json.loads(gzip.decompress(d))
    code, d, h = req(porte, "GET", "/api/recents", jeton=jeton, Accept_Encoding="gzip")
    assert h["Content-Encoding"] == "gzip" and len(json.loads(gzip.decompress(d))["taches"]) >= 40


def test_masques_valent_aussi_dans_le_cerveau(app, porte, jeton):
    r = app.cerveau.racine
    (r / ".git").mkdir()
    (r / ".git/config").write_text("x", "utf-8")
    (r / "Maison/cle.pem").write_text("x", "utf-8")
    (r / "Maison/notes.txt").write_text("-----BEGIN OPENSSH PRIVATE KEY-----", "utf-8")
    miroir = miroir_indexe(app)
    (miroir / "Maison/jeton-token.txt").write_text("x", "utf-8")
    lire = lambda route: req(porte, "GET", "/api/" + route, jeton=jeton)[:2]
    assert lire("fichier?chemin=.git/config")[0] == 404 and lire("fichier?chemin=Maison/../.git/config")[0] == 404
    assert lire("texte?chemin=Maison/cle.pem")[0] == 404 and lire("texte?chemin=Maison/notes.txt")[0] == 403
    assert lire("fichier?source=miroir:0&chemin=Maison/jeton-token.txt")[0] == 404
    code, d = lire("documents?chemin=Maison")
    assert code == 200 and "cle.pem" not in json.dumps(d) and d["masques"] >= 1
    assert lire("texte?chemin=Maison/comptes.csv")[0] == 200


def test_favori_a_distance_sans_reveler_un_fichier_masque(app, porte, jeton):
    (app.cerveau.racine / "Maison/mot-de-passe.txt").write_text("x", "utf-8")
    poser = lambda c: req(porte, "POST", "/api/favori", {"chemin": c, "favori": True}, jeton=jeton)[0]
    assert poser("Travail/note.md") == 200 and poser("Maison/mot-de-passe.txt") == 404
    app.favoris.marquer("Maison/mot-de-passe.txt")
    vus = req(porte, "GET", "/api/favoris", jeton=jeton)[1]["fichiers"]
    assert [f["chemin"] for f in vus] == ["Travail/note.md"]


def test_supprimer_un_fichier_a_distance(app, porte, jeton, monkeypatch):
    monkeypatch.setattr("gb.executions.shutil.which", lambda nom: None)
    (app.cerveau.racine / "Maison/mot-de-passe.txt").write_text("x", "utf-8")
    jeter = lambda c, **k: req(porte, "POST", "/api/suppression", {"chemin": c, **k}, jeton=jeton)[0]
    assert jeter("Travail/note.md") == 428 and (app.cerveau.racine / "Travail/note.md").exists()
    assert jeter("Maison/mot-de-passe.txt", confirmer=True) == 404 and (app.cerveau.racine / "Maison/mot-de-passe.txt").exists()
    assert jeter("Travail/note.md", confirmer=True) == 200 and not (app.cerveau.racine / "Travail/note.md").exists()


# --- Gestes ------------------------------------------------------------------

def test_routes_reservees_au_poste_et_route_nouvelle(app, porte, jeton, serveur, monkeypatch):
    for methode, route in (("POST", "ouvrir"), ("POST", "lien"), ("POST", "appareils"), ("GET", "appareils"),
                           ("POST", "appareils/revoquer"), ("POST", "signal"), ("POST", "projet"), ("POST", "site"), ("GET", "nouvelle")):
        assert req(porte, methode, "/api/" + route, {} if methode == "POST" else None, jeton=jeton)[0] == 403, route
    # toute route du serveur est classée, ou refusée à distance : rien n'est ouvert par oubli
    classees = distant.LIBRES | set(distant.CONFIRMES)
    source = (api.WEB.parent / "api.py").read_text("utf-8")
    connues = set(re.findall(r'cle == \("([A-Z]+)", "([a-z/]+)"\)', source))
    assert connues - classees == {("POST", "ouvrir"), ("POST", "lien"), ("POST", "signal"), ("GET", "appareils"),
                                  ("POST", "appareils"), ("POST", "appareils/revoquer"), ("POST", "projet"), ("POST", "site"),
                                  ("POST", "deverrouiller")}   # un mot de passe ne passe pas par le téléphone


def test_commande_d_automatisation_jamais_ecrite_a_distance(app, porte, jeton):
    ecrire = lambda m, route, c: req(porte, m, "/api/" + route, c, jeton=jeton)[0]
    f = app.cerveau.racine / "Maison/taches/grenier.md"
    avant, mal = f.read_text("utf-8"), "---\nautomatisation: touch /tmp/x\n---\n# X\n"
    note = app.cerveau.note("Maison/taches/grenier.md")
    assert ecrire("PATCH", "tache", {"id": "grenier", "automatisation": "touch /tmp/x", "confirmer": True}) == 403
    assert ecrire("PATCH", "tache", {"id": "grenier", "corps": mal, "mtime": note["mtime"]}) == 403
    assert ecrire("PATCH", "tache", {"id": "grenier", "routine": "quotidien 08:00\rautomatisation: x"}) == 400
    assert ecrire("PUT", "note", {"chemin": "Maison/taches/grenier.md", "contenu": mal, "mtime": note["mtime"]}) == 403
    assert ecrire("PUT", "texte", {"chemin": "Maison/taches/grenier.md", "texte": mal, "mtime": note["mtime"]}) == 403
    assert f.read_text("utf-8") == avant
    assert ecrire("POST", "tache", {"niveau": "Maison", "titre": "x", "automatisation": "ls"}) == 403
    assert ecrire("POST", "tache", {"niveau": "Maison", "titre": "x", "corps": mal}) == 403
    assert ecrire("POST", "note", {"dossier": "Maison/taches", "titre": "x", "contenu": mal}) == 403
    assert sorted(p.name for p in f.parent.iterdir()) == ["grenier.md"]
    (app.cerveau.racine / "Maison/outil.py").write_text("print()", "utf-8")
    assert ecrire("PUT", "texte", {"chemin": "Maison/outil.py", "texte": "x", "mtime": ""}) == 403
    # programmer une tâche déjà automatisée revient à lancer sa commande : confirmation
    app.cerveau.modifier_tache("grenier", {"automatisation": "true"})
    corps = {"id": "grenier", "routine": "quotidien 08:00"}
    assert ecrire("PATCH", "tache", corps) == 428 and ecrire("PATCH", "tache", {**corps, "confirmer": True}) == 200


def test_gestes_confirmes_par_le_serveur(app, porte, jeton):
    faire = lambda m, route, c: req(porte, m, "/api/" + route, c, jeton=jeton)[:2]
    app.cerveau.modifier_tache("tailler", {"automatisation": "true"})
    for route, c in (("stop", {"cible": "d:"}), ("message", {"cible": "d:", "texte": " /STOP maintenant"}),
                     ("suppression", {"id": "tailler"}), ("automatisation", {"id": "tailler"}), ("occurrence", {"id": "tailler"}),
                     ("routines", {"pause": True}), ("profils", {"defaut": "b"}),
                     ("tri", {"id": "grenier", "chemin": "x", "action": "supprimer"})):
        assert faire("POST", route, c)[0] == 428, route
        assert faire("POST", route, {**c, "confirmer": "oui"})[0] == 428, route      # seul « true » confirme
    code, d = faire("PATCH", "tache", {"id": "grenier", "statut": "valide"})
    assert code == 428 and app.cerveau.tache("grenier")["statut"] == "a-faire"
    assert faire("PATCH", "tache", {"id": "grenier", "statut": "valide", "confirmer": True})[0] == 200
    assert faire("PUT", "texte", {"chemin": "Maison/comptes.csv", "texte": "x", "mtime": ""})[0] == 428
    assert faire("POST", "routines", {"pause": True, "confirmer": True})[0] == 200


# --- Dépôt, dictée, notifications -------------------------------------------

def test_depot_range_hors_du_cerveau_et_borne(app, porte, jeton):
    deposer = lambda nom, brut, **h: req(porte, "POST", f"/api/depot?cible=d:&nom={nom}", brut=brut, jeton=jeton, **h)[:2]
    code, d = deposer("..%2F..%2Fphoto%20a.jpg", b"abc")
    assert code == 200 and d["nom"] == "photo a.jpg" and d["taille"] == 3
    assert os.path.realpath(d["chemin"]).startswith(str(app.executions.dossier.resolve() / "cibles"))
    assert deposer("photo%20a.jpg", b"def")[1]["chemin"] != d["chemin"]              # jamais d'écrasement
    assert open(d["chemin"], "rb").read() == b"abc"
    assert deposer("x", b"")[0] == 400
    c = http.client.HTTPConnection("127.0.0.1", porte, timeout=10)
    c.putrequest("POST", "/api/depot?cible=d:&nom=x", skip_host=True)
    for k, v in {"Host": NOM, "Tailscale-User-Login": COMPTE, "X-GB": "1", "Cookie": f"{distant.COOKIE}={jeton}",
                 "Content-Length": str(api.DEPOT_MAX + 1)}.items():
        c.putheader(k, v)
    c.endheaders()
    assert c.getresponse().status == 400


def test_dictee_relisible_dix_minutes_et_audio_efface(app, porte, jeton, monkeypatch):
    assert req(porte, "POST", "/api/dictee", brut=b"son", jeton=jeton)[0] == 400       # aucun moteur
    app.dictees.cfg = {"transcrire": programme("import sys; print('bonjour', open(sys.argv[1]).read())", "{fichier}")}
    ident = req(porte, "POST", "/api/dictee", brut=b"son", jeton=jeton)[1]["id"]
    fin = time.time() + 5
    while (d := req(porte, "GET", f"/api/dictee?id={ident}", jeton=jeton)[1])["etat"] == "en-cours" and time.time() < fin:
        time.sleep(0.02)
    assert (d["etat"], d["texte"]) == ("fait", "bonjour son")
    assert req(porte, "GET", f"/api/dictee?id={ident}", jeton=jeton)[1]["texte"] == "bonjour son"
    vrai = time.monotonic
    monkeypatch.setattr(transcription.time, "monotonic", lambda: vrai() + transcription.GARDE_S + 1)
    assert req(porte, "GET", f"/api/dictee?id={ident}", jeton=jeton)[0] == 404
    assert not list(app.executions.dossier.glob("dictee-*")) and not app.executions.actives()


@sans_openssl
def test_notification_vide_signee_et_transporteur_connu(app, porte, jeton, monkeypatch):
    for mauvais in ("http://fcm.googleapis.com/x", "https://127.0.0.1:8400/api/stop", "https://malveillant.test/x",
                    "https://fcm.googleapis.com.malveillant.test/x", "https://a@fcm.googleapis.com/x",
                    "https://fcm.googleapis.com:8443/x"):
        assert req(porte, "POST", "/api/notifications", {"abonnement": {"endpoint": mauvais}}, jeton=jeton)[0] == 400
    ad = "https://fcm.googleapis.com/fcm/send/abc"
    assert req(porte, "POST", "/api/notifications", {"abonnement": {"endpoint": ad, "keys": {"auth": "s"}}}, jeton=jeton)[0] == 200
    cle = req(porte, "GET", "/api/notifications", jeton=jeton)[1]
    assert cle["abonne"] and len(cle["cle"]) == 87
    recus = []

    class Reponse:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(app.notifications, "_ouvrir", lambda r, timeout: recus.append(r) or Reponse())
    n = app.notifications
    avant = n._attente()
    app.cerveau.modifier_tache("grenier", {"statut": "attente"})
    prevenir, apres = n.nouveautes(avant)
    assert prevenir and not n.nouveautes(apres)[0]                    # pas de rappel
    n.suivre("t:Maison/taches/grenier.md")
    assert n.nouveautes(apres)[0] and not n.nouveautes(apres)[0]      # fin d'un travail confié à distance
    assert n.prevenir() == 1
    r = recus[0]
    assert r.data == b"" and r.full_url == ad and "Ranger" not in str(r.headers)
    # signature vérifiée par openssl avec la clé publique annoncée
    t = r.headers["Authorization"].split("t=")[1].split(",")[0]
    clair, _, sig = t.rpartition(".")
    s = base64.urlsafe_b64decode(sig + "==")
    entier = lambda b: (lambda x: b"\x02" + bytes([len(x)]) + x)((b"\0" if b.lstrip(b"\0")[0] > 127 else b"") + b.lstrip(b"\0"))
    der = entier(s[:32]) + entier(s[32:])
    (app.tmp / "sig").write_bytes(b"\x30" + bytes([len(der)]) + der)
    v = subprocess.run([plateforme.trouver("openssl"), "dgst", "-sha256", "-prverify", str(n.fichier), "-signature", str(app.tmp / "sig")],
                       input=clair.encode(), capture_output=True)
    assert v.returncode == 0 and prive(n.fichier)
    # révoquer efface l'abonnement
    app.appareils.revoquer("Mobile")
    assert n.prevenir() == 0


def test_signature_brute_a_longueur_fixe():
    der = bytes([0x30, 7, 2, 1, 5, 2, 2, 0, 200])
    assert notifications._brute(der) == b"\0" * 31 + b"\x05" + b"\0" * 31 + b"\xc8"
    with pytest.raises(Erreur):
        notifications._brute(b"\x30\x01")


def test_taches_a_valider_et_etat(app):
    app.cerveau.modifier_tache("grenier", {"statut": "fait"})
    app.cerveau.ecrire_zone("grenier", "etat", "Cartons triés.")
    a = app.aujourdhui()
    assert [(t["id"], t["etat"]) for t in a["a_valider"]] == [("Maison/taches/grenier.md", "Cartons triés.")]


def test_code_qr_structure():
    m = qr.matrice(f"https://{NOM}/associer.html#" + "a" * 22)
    assert len(m) == len(m[0]) and (len(m) - 17) % 4 == 0
    assert all(m[0][i] for i in range(7)) and m[6][:7] == [True] * 7 and not m[7][0]


# --- Revue de sécurité du 23/12/2026 : un test par défaut trouvé ----------------

def test_revocation_par_la_commande_jamais_annulee_par_une_ecriture(app, porte):
    """Deux processus : la commande révoque pendant que le service réécrit la fiche de l'appareil."""
    for _ in range(12):
        jeton, nom = app.appareils.associer(app.appareils.creer_code("Mobile", NOM)["code"], "")
        empreinte = app.appareils.verifier(jeton)["empreinte"]
        fini = threading.Event()

        def ecrire():
            n = 0
            while not fini.is_set():
                n += 1
                app.appareils.modifier(empreinte, abonnement={"endpoint": f"https://fcm.googleapis.com/{n}"})
        fil = threading.Thread(target=ecrire)
        fil.start()
        autre = distant.Appareils(app.executions.dossier)       # mêmes fichiers, autre verrou : un autre processus
        try:
            time.sleep(0.01)
            assert autre.revoquer(nom) == 1
            time.sleep(0.02)
        finally:
            fini.set()
            fil.join()
        with pytest.raises(distant.NonAssocie):
            app.appareils.verifier(jeton)
    assert not list(app.executions.dossier.glob("appareils-*.tmp"))


def test_source_inconnue_ou_miroir_ne_contourne_pas_la_garde(app, porte, jeton):
    miroir = miroir_indexe(app)
    (miroir / "Maison/taches").mkdir(exist_ok=True)
    (miroir / "Maison/taches/grenier.md").write_text("x", "utf-8")
    mal, f = "---\nautomatisation: touch /tmp/x\n---\n# X\n", app.cerveau.racine / "Maison/taches/grenier.md"
    avant = f.read_text("utf-8")
    from gb import apercu
    for source in ("x", "", "Cerveau", "miroir:-1", "miroir:9", "miroir:", "miroir:0"):
        code = req(porte, "PUT", "/api/texte", {"source": source, "chemin": "Maison/taches/grenier.md", "texte": mal,
                                                "mtime": apercu.jeton(avant.encode()), "confirmer": True}, jeton=jeton)[0]
        assert code in (400, 403), source
        if source != "miroir:0":
            with pytest.raises(Erreur):
                app.cerveau.fichier("Maison/comptes.csv", source or "?")
    assert f.read_text("utf-8") == avant and (miroir / "Maison/taches/grenier.md").read_text("utf-8") == "x"


def test_validation_confirmee_meme_avec_une_espace(app, porte, jeton):
    for statut in (" valide", "valide ", "\tvalide"):
        assert req(porte, "PATCH", "/api/tache", {"id": "grenier", "statut": statut}, jeton=jeton)[0] == 428
    assert app.cerveau.tache("grenier")["statut"] == "a-faire"


def test_secrets_masques_dans_les_notes_et_les_taches(app, porte, jeton):
    r, cle = app.cerveau.racine, "sk-" + "a" * 40
    (r / "Maison/secrets").mkdir()
    for rel, contenu in {"Travail/acces.md": f"cle {cle}", "Travail/mots de passe.md": "x", "Maison/secrets/n.md": "x",
                         "Maison/secrets/b.pdf": "x", "Travail/secretaire.md": "# S", "Travail/optimisation-tokens.md": "# T",
                         "Travail/taches/fuite.md": f"---\nstatut: a-faire\n---\n# F\n{cle}\n"}.items():
        (r / rel).parent.mkdir(exist_ok=True)
        (r / rel).write_text(contenu, "utf-8")
    app.cerveau.invalider()
    lire = lambda route: req(porte, "GET", "/api/" + route, jeton=jeton)
    assert lire("note?chemin=Travail/acces.md")[0] == 403 and lire("tache?id=fuite")[0] == 403
    assert lire("note?chemin=Travail/mots%20de%20passe.md")[0] == 404
    assert lire("note?chemin=Maison/secrets/n.md")[0] == 404
    assert req(porte, "POST", "/api/liens", {"refs": ["Maison/secrets/b.pdf"]}, jeton=jeton)[1]["liens"] == {}
    assert lire("documents?chemin=Maison/secrets")[0] == 404 and lire("documents?chemin=Maison&sous=secrets")[0] == 404
    assert "passe" not in json.dumps(lire("niveau?chemin=Travail")[1]["notes"])
    # un nom qui ressemble à un secret sans en être un reste lisible
    assert lire("note?chemin=Travail/secretaire.md")[0] == 200
    assert lire("note?chemin=Travail/optimisation-tokens.md")[0] == 200


def test_cle_ne_sort_par_aucune_route(app, porte, jeton):
    """Refusée à la lecture, la clé d'une tâche ne revient ni par une écriture, ni par une liste, ni par le flux."""
    r, cle = app.cerveau.racine, "sk-" + "b" * 40
    t = r / "Maison/taches/fuite.md"
    t.parent.mkdir(exist_ok=True)
    t.write_text(f"---\nstatut: attente\n---\n# F\n\n{cle}\n\n## Fini quand\n\n- [ ] a\n\n## État\n\nvoir {cle}\n\n"
                 f"## Registre\n\n- 2026-12-02 10:00 · moi · {cle}\n", "utf-8")
    (r / "Travail/acces.md").write_text("mot " + cle, "utf-8")
    app.cerveau.invalider()
    avant = t.read_bytes()
    for m, route, c in (("PATCH", "tache", {"id": "fuite"}), ("POST", "case", {"id": "fuite", "zone": "fini", "i": 0}),
                        ("PUT", "zone", {"id": "fuite", "zone": "notes", "texte": "x"}),
                        ("POST", "registre", {"id": "fuite", "texte": "x"})):
        code, d, _ = req(porte, m, "/api/" + route, c, jeton=jeton)
        assert code == 403 and cle not in json.dumps(d), route
    assert t.read_bytes() == avant
    vues = {}
    for route in ("aujourdhui", "recents", "niveau?chemin=Maison", "recherche?q=fuite", "arbre"):
        code, d, _ = req(porte, "GET", "/api/" + route, jeton=jeton)
        assert code == 200 and cle not in json.dumps(d), route
        vues[route] = json.dumps(d, ensure_ascii=False)
    assert "voir [clé masquée]" in vues["aujourdhui"]            # l'état s'affiche, sans la clé
    # la recherche ne confirme pas un début de clé
    assert req(porte, "GET", "/api/recherche?q=sk-bbb", jeton=jeton)[1]["notes"] == []
    c = http.client.HTTPConnection("127.0.0.1", porte, timeout=10)
    c.request("GET", "/api/flux?cible=t:Maison/taches/fuite.md", headers={"Host": NOM, "Tailscale-User-Login": COMPTE, "Cookie": f"{distant.COOKIE}={jeton}"})
    flux = c.getresponse()
    assert flux.readline() == b": ouvert\n"
    app.executions.publier("t:Maison/taches/fuite.md", {"t": "texte", "texte": f"la clé\n{cle}\nfin"})
    while not (ligne := flux.readline()).startswith(b"data:") or "fin" not in ligne.decode():
        pass
    c.close()
    assert cle not in ligne.decode() and "[clé masquée]" in ligne.decode()


def test_caviarder_retire_la_cle_entiere():
    from gb.poste import caviarder
    pem = "avant\n-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----\naprès"
    assert caviarder({"a": [pem, 3, None]}) == {"a": ["avant\n[clé masquée]\naprès", 3, None]}
    assert caviarder("-----BEGIN PRIVATE KEY-----\nMIIabc") == "[clé masquée]"
    assert "ghp_" not in caviarder("étéghp_" + "a" * 36)


@pytest.mark.parametrize("nom", ["Mots de passe 2026/banque.txt", "Secrets-API/x.txt", "mes secrets/x.txt", "token/x.txt", "API tokens/x.txt",
                                 "clientSecret.json", "apitoken.txt", "monmotdepasse.txt", "userpasswords.csv", "mdp.txt",
                                 "coffre.kdbx.bak", "MOTS-DE-PASSE.md"])
def test_noms_de_secrets_masques(nom):
    from gb.poste import masque
    assert masque("Travail/" + nom)


@pytest.mark.parametrize("nom", ["secretaire.txt", "Secretariat/note.txt", "secrétariat.pdf", "optimisation-tokens.md",
                                 "Passeport.pdf", "secret-de-famille.md", "META-Optimisation-Tokens/AGENTS.md"])
def test_noms_voisins_restent_visibles(nom):
    from gb.poste import masque
    assert not masque("Travail/" + nom)


def test_associations_incompletes_ne_coupent_pas_le_telephone(app, porte, jeton):
    ouvertes = []
    try:
        for _ in range(api.ServeurDistant.CONNEXIONS_MAX + 6):
            s = socket.create_connection(("127.0.0.1", porte), 5)
            s.sendall(f"POST /api/association HTTP/1.1\r\nHost: {NOM}\r\nTailscale-User-Login: {COMPTE}\r\nX-GB: 1\r\n"
                      "Content-Length: 1999\r\n\r\n{".encode())
            ouvertes.append(s)
        time.sleep(0.3)
        debut = time.monotonic()
        assert req(porte, "GET", "/api/etat", jeton=jeton)[0] == 200
        assert time.monotonic() - debut < 2
        ouvertes[-1].settimeout(2)
        assert b" 503 " in ouvertes[-1].recv(200)
    finally:
        for s in ouvertes:
            s.close()


def test_conversion_a_distance_refusee_sans_isolement(app, porte, jeton, monkeypatch):
    from gb import apercu
    monkeypatch.setattr(apercu, "_sans_reseau", lambda: ())
    monkeypatch.setattr(apercu.shutil, "which", lambda n: "/bin/false")
    (app.cerveau.racine / "Maison/r.docx").write_bytes(b"x")
    for route in ("apercu", "pages", "page"):
        code, d, _ = req(porte, "GET", f"/api/{route}?chemin=Maison/r.docx", jeton=jeton)
        assert code == 400 and "réseau" in d["erreur"], route


def test_connexions_distantes_plafonnees(app, porte, serveur, monkeypatch):
    """Des associations au corps incomplet ne privent pas la porte locale de ses descripteurs."""
    ouvertes = []
    try:
        for _ in range(api.ServeurDistant.CONNEXIONS_MAX + 20):
            c = http.client.HTTPConnection("127.0.0.1", porte, timeout=5)
            c.putrequest("POST", "/api/association", skip_host=True)
            for k, v in {"Host": NOM, "Tailscale-User-Login": COMPTE, "X-GB": "1", "Content-Length": "100"}.items():
                c.putheader(k, v)
            try:
                c.endheaders()
            except OSError:
                pass
            ouvertes.append(c)
        fils = sum(1 for f in threading.enumerate() if "process_request_thread" in f.name)
        assert fils <= api.ServeurDistant.CONNEXIONS_MAX + 2
        assert appel(serveur, "GET", "etat")[0] == 200
        debut = time.monotonic()
        try:
            assert ouvertes[0].getresponse().status == 400
        except (OSError, http.client.HTTPException):
            pass                                                 # coupée sans réponse : le but est atteint
        assert time.monotonic() - debut < 8                      # le corps promis n'est pas attendu indéfiniment
    finally:
        for c in ouvertes:
            c.close()


def test_fichier_par_blocs_et_plage(app, porte, jeton):
    f = app.cerveau.racine / "Maison/film.mp4"
    with open(f, "wb") as h:
        h.write(b"0123456789")
        h.truncate(60_000_000)
    lire = lambda **h: req(porte, "GET", "/api/fichier?chemin=Maison/film.mp4", jeton=jeton, **h)
    code, d, h = lire(Range="bytes=2-5")
    assert (code, str(d).strip("b'"), h["Content-Range"]) == (206, "2345", "bytes 2-5/60000000")
    assert lire(Range="bytes=-3")[2]["Content-Length"] == "3" and lire(Range="bytes=70000000-")[0] == 416
    lus = []
    vrai = open

    class Compte:
        def __init__(self, f): self.f = f
        def read(self, n=-1):
            lus.append(n)
            return self.f.read(n)
        def __getattr__(self, k): return getattr(self.f, k)
        def __enter__(self): return self
        def __exit__(self, *a): self.f.close()
    api.open = lambda *a, **k: Compte(vrai(*a, **k))
    try:
        code, d, _ = lire()
    finally:
        del api.open
    assert code == 200 and len(d) == 60_000_000 and 0 < max(lus) <= 256 * 1024 and min(lus) > 0


@pytest.mark.skipif(not shutil.which("pdftoppm"), reason="poppler absent")
def test_page_de_pdf_bornee(app, tmp_path):
    """Une page démesurée ne coûte ni mémoire ni temps : son grand côté est borné."""
    from gb import apercu
    objets = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
              b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 14400]>>"]
    corps, places = b"%PDF-1.4\n", []
    for i, o in enumerate(objets, 1):
        places.append(len(corps))
        corps += b"%d 0 obj%s endobj\n" % (i, o)
    table = len(corps)
    corps += b"xref\n0 4\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % p for p in places)
    corps += b"trailer<</Size 4/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % table
    f = tmp_path / "haut.pdf"
    f.write_bytes(corps)
    png = apercu.page(f, 1, tmp_path)
    largeur, hauteur = (int.from_bytes(png[i:i + 4], "big") for i in (16, 20))
    assert hauteur <= apercu.COTE_PAGE and largeur <= apercu.COTE_PAGE


def test_ecritures_a_distance_limitees_aux_textes(app, porte, jeton):
    r = app.cerveau.racine
    app.cfg["hygiene"]["proteges"].append("plan.md")
    for nom in ("x.js", "x.zsh", "x.service", "Makefile", "x.yaml", "x.json"):
        (r / "Maison" / nom).write_text("a", "utf-8")
        assert req(porte, "PUT", "/api/texte", {"chemin": "Maison/" + nom, "texte": "b", "mtime": "", "confirmer": True},
                   jeton=jeton)[0] == 403, nom
    note = {"chemin": "Maison/Jardin/plan.md", "contenu": "# P\n", "mtime": app.cerveau.note("Maison/Jardin/plan.md")["mtime"]}
    assert req(porte, "PUT", "/api/note", note, jeton=jeton)[0] == 428
    assert req(porte, "PUT", "/api/note", {**note, "confirmer": True}, jeton=jeton)[0] == 200


def test_refus_n_effacent_pas_la_trace_d_une_association(app):
    app.appareils.associer(app.appareils.creer_code("Mobile", NOM)["code"], "")
    for _ in range(distant.REFUS_MAX + distant.JOURNAL_MAX + 20):
        app.appareils.journal("refus d'association : code faux ou expiré")
    lignes = app.appareils.fichier_journal.read_text("utf-8").splitlines()
    assert "associé : Mobile" in lignes[0] and len(lignes) == distant.REFUS_MAX + 1


@sans_openssl
def test_abonnement_malforme_et_adresse_illisible(app, porte, jeton, monkeypatch):
    with pytest.raises(Erreur):
        notifications.valider({"endpoint": "https://fcm.googleapis.com/a b"})
    ids = [app.appareils.associer(app.appareils.creer_code(n, NOM)["code"], "")[0] for n in ("a", "b")]
    for i, j in enumerate(ids):
        app.appareils.modifier(app.appareils.verifier(j)["empreinte"], abonnement={"endpoint": f"https://fcm.googleapis.com/{i}"})

    class Reponse:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def ouvrir(r, timeout):
        if r.full_url.endswith("/0"):
            raise http.client.InvalidURL("x")
        return Reponse()
    monkeypatch.setattr(app.notifications, "_ouvrir", ouvrir)
    assert app.notifications.prevenir() == 1
    assert req(porte, "GET", "http://[x/", jeton=jeton)[0] == 400


def test_interface_locale_n_execute_que_ses_fichiers(app, serveur):
    c = http.client.HTTPConnection(serveur, timeout=5)
    c.request("GET", "/")
    r = c.getresponse()
    assert "default-src 'self'" in r.headers["Content-Security-Policy"] and "unsafe-inline'; frame" in r.headers["Content-Security-Policy"]
    assert "script-src" not in r.headers["Content-Security-Policy"]
