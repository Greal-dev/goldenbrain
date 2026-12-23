"""Façade HTTP : API JSON, flux SSE, fichiers de l'interface. Aucune logique métier ici."""
from __future__ import annotations

import json
import mimetypes
import queue
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import apercu, bureautique, config, harnais, telegram
from .cerveau import Cerveau, Erreur, Interdit
from .executions import Executions
from .routines import Ordonnanceur, analyser, prochaine

WEB = Path(__file__).resolve().parent / "web"
TAILLE_MAX = 2_000_000


def routine_valide(expr: str) -> bool:
    """Une routine illisible (autre convention, heure absente) est inerte : elle n'est pas annoncée."""
    if not expr:
        return False
    try:
        analyser(expr)
        return True
    except Erreur:
        return False


class Application:
    """Le cœur assemblé : partagé par l'API et par la commande."""

    def __init__(self, cfg: dict | None = None):
        self.cfg = cfg or config.charger()
        self.etat = config.Etat()
        self.cerveau = Cerveau(self.cfg)
        self.executions = Executions(self.cfg, self.cerveau, self.etat)
        self.telegram = telegram.Pont(self)

    def enrichir(self, t: dict) -> dict:
        cible = "t:" + t["id"]
        dernier = (self.executions._metas.get(cible) or {}).get("dernier") or ""
        return {**t, "active": self.executions.est_active(cible), "routine_active": routine_valide(t["routine"]),
                "activite": max(t["activite"], dernier),
                "pilote": self.executions.est_pilote({"tache": t["id"]}),
                "a_trier": len(self.executions.meta(cible)["fichiers"]) if cible in self.executions._metas else 0}

    def etat_general(self) -> dict:
        liste, ordre = harnais.profils(self.cfg, self.etat.lire())
        t = self.cfg["taches"]
        return {"cerveau": {"nom": self.cfg["cerveau"]["nom"], "racine": str(self.cerveau.racine),
                            "miroirs": bool(self.cerveau.miroirs) and not self.cerveau.index.complet()},
                "statuts": [{"valeur": k, "libelle": v.get("libelle", k), "groupe": v.get("groupe", "ouvert")}
                            for k, v in t["statuts"].items()],
                "roles": t["roles"], "profils": liste, "ordre": ordre,
                "actives": self.executions.actives(), "a_trier": len(self.executions.a_trier()),
                "routines_en_pause": bool(self.etat.lire().get("routines_en_pause")),
                "interrompues": len(self.executions.interrompues),
                "telegram": self.telegram.etat()}

    def niveau(self, chemin: str) -> dict:
        n = self.cerveau.niveau(chemin)
        n["taches"] = [self.enrichir(t) for t in n["taches"]]
        n["sous_taches"] = [self.enrichir(t) for t in n["sous_taches"]]
        n["active"] = self.executions.est_active("d:" + n["chemin"])
        n["pilote"] = self.executions.est_pilote({"tache": None})
        infos = self.cerveau.scanner()["niveaux"][n["chemin"]]
        n["documents"], n["documents_total"] = infos["documents"], infos["documents_total"]

        def enrichir_noeud(x):
            x["taches"] = [self.enrichir(t) for t in x["taches"]]
            x["active"] = self.executions.est_active("d:" + x["chemin"])
            for e in x["enfants"]:
                enrichir_noeud(e)
        for x in n["organigramme"]:
            enrichir_noeud(x)
        return n

    def tache(self, ident: str) -> dict:
        t = self.enrichir(self.cerveau.tache(ident))
        cible = "t:" + t["id"]
        t["profil"] = self.executions.meta(cible).get("profil") if cible in self.executions._metas else None
        t["fichiers"] = self.executions.fichiers(cible) if cible in self.executions._metas else []
        t["prochaine"] = (prochaine(t["routine"]).isoformat(timespec="minutes")
                          if t["routine_active"] and prochaine(t["routine"]) else None)
        t["routines_en_pause"] = bool(self.etat.lire().get("routines_en_pause"))
        t["mere"] = self.enrichir(t["mere"]) if t["mere"] else None
        t["filles"] = [self.enrichir(x) for x in t["filles"]]
        return t

    def aujourdhui(self) -> dict:
        taches = [self.enrichir(t) for t in self.cerveau.scanner()["taches"].values()]
        ouvertes = [t for t in taches if t["groupe"] != "clos"]
        attente = self.cfg["taches"]["roles"]["attente_utilisateur"]
        horizon = (date.today() + timedelta(days=7)).isoformat()
        titres = {t["id"]: t["titre"] for t in taches}
        recent = lambda t: t["modifie"]
        return {"attente": sorted((t for t in ouvertes if t["statut"] == attente), key=recent, reverse=True),
                "actives": [t for t in taches if t["active"]],
                "echeances": sorted((t for t in ouvertes if t["echeance"] and t["echeance"] <= horizon),
                                    key=lambda t: t["echeance"]),
                "routines": sorted(({**t, "prochaine": prochaine(t["routine"]).isoformat(timespec="minutes")}
                                    for t in ouvertes if routine_valide(t["routine"]) and prochaine(t["routine"])),
                                   key=lambda t: t["prochaine"]),
                "routines_en_pause": bool(self.etat.lire().get("routines_en_pause")),
                "a_trier": [{**f, "titre": titres.get(f["id"], f["cible"][2:] or "racine")}
                            for f in self.executions.a_trier()],
                "interrompues": [{"i": i, "cible": e["cible"], "texte": e["texte"], "quand": e["quand"],
                                  "origine": e["origine"],
                                  "titre": titres.get(e["cible"][2:]) if e["cible"][0] == "t"
                                  else (e["cible"][2:].split("/")[-1] or "Direction générale")}
                                 for i, e in enumerate(self.executions.interrompues)]}

    def recents(self, closes: bool = False, limite: int = 150) -> dict:
        """Tâches par dernière activité, la plus récente d'abord : pour reprendre le fil du travail."""
        taches = [self.enrichir(t) for t in self.cerveau.scanner()["taches"].values()
                  if closes or t["groupe"] != "clos"]
        taches.sort(key=lambda t: (t["active"], t["activite"]), reverse=True)
        return {"taches": taches[:limite], "total": len(taches)}

    def regler_profils(self, defaut=None, ordre=None, reactiver=None) -> dict:
        connus = {p["id"] for p in harnais.profils(self.cfg, self.etat.lire())[0]}
        for ident in [defaut, reactiver] + list(ordre or []):
            if ident is not None and ident not in connus:
                raise Erreur(f"profil inconnu : {ident}")

        def maj(d):
            if defaut:
                d["defaut"] = defaut
            if ordre:
                d["ordre"] = list(ordre)
            if reactiver:
                (d.get("epuises") or {}).pop(reactiver, None)
        self.etat.modifier(maj)
        self.executions.signaler()
        return self.etat_general()


class Requete(BaseHTTPRequestHandler):
    app: Application
    protocol_version = "HTTP/1.1"
    server_version = "GoldenBrainZero"

    def log_message(self, *a):
        pass

    # --- Garde -----------------------------------------------------------

    def _hotes(self) -> set[str]:
        s = self.app.cfg["serveur"]
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}", f"{s['hote']}:{port}"} | set(s["hotes_autorises"])

    def _garde(self, ecriture: bool):
        hotes = self._hotes()
        if self.headers.get("Host", "") not in hotes:
            raise Interdit("hôte non autorisé")
        origine = self.headers.get("Origin")
        if origine and urlsplit(origine).netloc not in hotes:
            raise Interdit("origine non autorisée")
        if ecriture and self.headers.get("X-GB") != "1":
            raise Interdit("en-tête X-GB requis")

    # --- Réponses --------------------------------------------------------

    def _json(self, donnees, code: int = 200):
        corps = json.dumps(donnees, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        if code >= 400:   # le corps de la requête n'a peut-être pas été lu
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(corps)

    def _fichier(self, p: Path, bac_a_sable: bool):
        donnees = p.read_bytes()
        genre = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if genre.startswith("text/") or genre in ("application/javascript", "application/json"):
            genre += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", genre)
        self.send_header("Content-Length", str(len(donnees)))
        self.send_header("X-Content-Type-Options", "nosniff")
        passif = genre == "application/pdf" or (genre.split("/")[0] in ("image", "audio", "video")
                                                 and "svg" not in genre)
        if bac_a_sable:   # un document du cerveau ne s'exécute jamais dans l'origine de l'application
            if not passif:    # PDF, image, son, vidéo : sans script, lisibles par le navigateur
                self.send_header("Content-Security-Policy", "sandbox")
            self.send_header("Content-Disposition", "inline")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(donnees)

    def _corps(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > TAILLE_MAX:
            raise Erreur("requête trop volumineuse")
        try:
            d = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            raise Erreur("JSON invalide")
        if not isinstance(d, dict):
            raise Erreur("objet JSON attendu")
        return d

    def _traiter(self, methode: str):
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        try:
            self._garde(methode != "GET")
            if not url.path.startswith("/api/"):
                if methode != "GET":
                    raise Erreur("méthode non admise")
                return self._statique(url.path)
            route = url.path[5:]
            if methode == "GET" and route == "flux":
                return self._flux(q.get("cible", "*"))
            if methode == "GET" and route == "apercu":
                source = self.app.cerveau.fichier(q.get("chemin", ""), q.get("source", "cerveau"))
                return self._fichier(apercu.pdf(source, self.app.executions.dossier), True)
            if methode == "GET" and route == "fichier":
                return self._fichier(self.app.cerveau.fichier(q.get("chemin", ""), q.get("source", "cerveau")), True)
            resultat = self._route(methode, route, q, self._corps() if methode != "GET" else {})
            self._json(resultat)
        except Erreur as e:
            self._json({"erreur": str(e)}, e.code)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self.app.executions.journal(f"api {methode} {url.path} : {e!r}")
            self._json({"erreur": f"erreur interne : {e}"}, 500)

    def _route(self, m: str, route: str, q: dict, c: dict):
        app, cer, ex = self.app, self.app.cerveau, self.app.executions
        cle = (m, route)
        if cle == ("GET", "etat"):
            return app.etat_general()
        if cle == ("GET", "arbre"):
            return cer.arbre()
        if cle == ("GET", "niveau"):
            return app.niveau(q.get("chemin", ""))
        if cle == ("GET", "tache"):
            return app.tache(q.get("id", ""))
        if cle == ("POST", "tache"):
            champs = {k: c[k] for k in ("routine", "automatisation", "echeance", "statut", "parent", "priorite")
                      if c.get(k)}
            listes = {k: [str(x) for x in c.get(k) or []][:30] for k in ("fini", "etapes")}
            t = cer.creer_tache(c.get("niveau", ""), c.get("titre", ""), c.get("corps", ""), **listes, **champs)
            ex.signaler()
            return app.enrichir(t)
        if cle == ("PATCH", "tache"):
            ident = cer.id_tache(c.get("id", ""))
            champs = {k: c[k] for k in ("statut", "echeance", "routine", "automatisation", "parent", "priorite",
                                        "occurrence") if k in c}
            if champs or "corps" in c:
                r = cer.modifier_tache(ident, champs, c.get("corps"), c.get("mtime"))
                if r.get("archivee"):       # tâche validée : versée à l'historique, fichier archivé
                    ex.signaler()
                    return r
            if "profil" in c:
                if c["profil"] and c["profil"] not in {p["id"] for p in app.etat_general()["profils"]}:
                    raise Erreur(f"profil inconnu : {c['profil']}")
                ex.meta("t:" + ident)["profil"] = c["profil"] or None
                ex._sauver("t:" + ident)
            ex.signaler()
            return app.tache(ident)
        if cle == ("POST", "case"):
            cer.cocher(c.get("id", ""), c.get("zone", ""), c.get("i", -1), bool(c.get("fait", True)))
            ex.signaler()
            return app.tache(c.get("id", ""))
        if cle == ("PUT", "zone"):
            cer.ecrire_zone(c.get("id", ""), c.get("zone", ""), str(c.get("texte", "")))
            ex.signaler()
            return app.tache(c.get("id", ""))
        if cle == ("POST", "registre"):
            cer.registre(c.get("id", ""), c.get("texte", ""), c.get("auteur") or "moi")
            ex.signaler()
            return {"ok": True}
        if cle == ("GET", "note"):
            return cer.note(q.get("chemin", ""))
        if cle == ("PUT", "note"):
            r = cer.ecrire_note(c.get("chemin", ""), str(c.get("contenu", "")), str(c.get("mtime", "")))
            ex.signaler()
            return r
        if cle == ("POST", "note"):
            r = cer.creer_note(c.get("dossier", ""), c.get("titre", ""), c.get("contenu", ""))
            ex.signaler()
            return r
        if cle == ("GET", "documents"):
            return cer.documents(q.get("chemin", ""), q.get("sous", ""))
        if cle == ("GET", "texte"):
            chemin, source = q.get("chemin", ""), q.get("source", "cerveau")
            return {**apercu.texte(cer.fichier(chemin, source)),
                    "protege": cer.classe(cer.rel_document(chemin, source))["protege"]}
        if cle == ("PUT", "texte"):
            r = cer.ecrire_texte(c.get("chemin", ""), c.get("source", "cerveau"), str(c.get("texte", "")),
                                 str(c.get("mtime", "")), bool(c.get("confirmer")))
            ex.signaler()
            return r
        if cle == ("GET", "bureautique"):
            chemin, source = q.get("chemin", ""), q.get("source", "cerveau")
            return {**bureautique.lire(cer.fichier(chemin, source)),
                    "protege": cer.classe(cer.rel_document(chemin, source))["protege"]}
        if cle == ("PUT", "bureautique"):
            chemin, source = c.get("chemin", ""), c.get("source", "cerveau")
            p = cer.fichier(chemin, source)
            cer.garde_ecriture(chemin, source, bool(c.get("confirmer")))
            if not isinstance(c.get("modifications"), dict):
                raise Erreur("modifications attendues")
            sauvegarde = ex.dossier / "versions" / f"{datetime.now():%Y%m%d-%H%M%S}-{p.name}"
            with cer.verrou:
                r = bureautique.ecrire(p, c["modifications"], str(c.get("mtime", "")), sauvegarde)
            ex.signaler()
            return r
        if cle == ("GET", "conversation"):
            return ex.conversation(q.get("cible", ""))
        if cle == ("POST", "message"):
            return ex.message(c.get("cible", ""), c.get("texte", ""), c.get("profil") or None,
                              modele=c.get("modele"),
                              origine="agent" if c.get("origine") == "agent" else "utilisateur")
        if cle == ("GET", "commandes"):
            profil = q.get("profil") or ex.profil_courant(ex.contexte(q.get("cible", "d:"))["cible"]) or ""
            natives = harnais.commandes(self.app.cfg, profil, ex.dossier, str(cer.racine)) if profil \
                else {"natif": False, "harnais": []}
            return {"application": ex.COMMANDES, "profil": profil, **natives}
        if cle == ("POST", "reprise"):
            return ex.reprendre(int(c.get("i", -1)), c.get("action", ""))
        if cle == ("POST", "occurrence"):       # lancer maintenant une occurrence d'une routine
            ident = cer.id_tache(c.get("id", ""))
            if not routine_valide(cer.scanner()["taches"][ident]["routine"]):
                raise Erreur("cette tâche n'a pas de routine lisible")
            return ex.routine(ident)
        if cle == ("POST", "routines"):
            self.app.etat.modifier(lambda d: d.__setitem__("routines_en_pause", bool(c.get("pause"))))
            ex.signaler()
            return app.etat_general()
        if cle == ("GET", "modeles"):
            return {"modeles": harnais.modeles(self.app.cfg, q.get("profil", ""))}
        if cle == ("POST", "ouvrir"):
            return cer.ouvrir(c.get("chemin", ""), c.get("source", "cerveau"), bool(c.get("editeur")))
        if cle == ("POST", "stop"):
            return ex.stop(c.get("cible", ""))
        if cle == ("POST", "automatisation"):
            return ex.automatiser(cer.id_tache(c.get("id", "")))
        if cle == ("POST", "tri"):
            cible = c.get("cible") or "t:" + c.get("id", "")
            return ex.trier(cible, c.get("chemin", ""), c.get("action", ""))
        if cle == ("GET", "recents"):
            return app.recents(q.get("closes") in ("1", "true", "oui"))
        if cle == ("GET", "aujourdhui"):
            return app.aujourdhui()
        if cle == ("GET", "recherche"):
            r = cer.recherche(q.get("q", ""))
            r["taches"] = [app.enrichir(t) for t in r["taches"]]
            return r
        if cle == ("POST", "profils"):
            return app.regler_profils(c.get("defaut"), c.get("ordre"), c.get("reactiver"))
        if cle == ("POST", "signal"):
            ex.signaler()
            return {"ok": True}
        e = Erreur(f"route inconnue : {m} /api/{route}")
        e.code = 404
        raise e

    def _statique(self, chemin: str):
        nom = "index.html" if chemin in ("/", "") else chemin.lstrip("/")
        p = WEB / nom
        if "/" in nom or nom.startswith(".") or not p.is_file():
            e = Erreur("introuvable")
            e.code = 404
            raise e
        self._fichier(p, False)

    def _flux(self, cible: str):
        ex = self.app.executions
        if cible != "*":
            cible = ex.contexte(cible)["cible"]
        q = ex.abonner(cible)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(b": ouvert\n\n")
            self.wfile.flush()
            while True:
                try:
                    ev = q.get(timeout=20)
                    self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            ex.desabonner(cible, q)

    def do_GET(self):
        self._traiter("GET")

    def do_POST(self):
        self._traiter("POST")

    def do_PUT(self):
        self._traiter("PUT")

    def do_PATCH(self):
        self._traiter("PATCH")


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def creer_serveur(app: Application, port: int | None = None) -> Serveur:
    s = app.cfg["serveur"]
    gestionnaire = type("RequeteLiee", (Requete,), {"app": app})
    return Serveur((s["hote"], s["port"] if port is None else port), gestionnaire)


def servir(app: Application | None = None):
    app = app or Application()
    app.executions.relever_interruptions()
    serveur = creer_serveur(app)
    Ordonnanceur(app.cerveau, app.executions, app.etat).start()
    app.cerveau.index.rafraichir(journal=app.executions.journal, quand_fini=app.executions.signaler)
    if app.telegram.configure():
        app.telegram.start()
    hote, port = serveur.server_address[:2]
    print(f"GoldenBrain Zéro — {app.cfg['cerveau']['nom']} — http://{hote}:{port}", flush=True)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
