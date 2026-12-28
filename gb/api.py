"""Façade HTTP : API JSON, flux SSE, fichiers de l'interface. Aucune logique métier ici."""
from __future__ import annotations

import gzip
import json
import mimetypes
import os
import re
import queue
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from . import (apercu, bureau, bureautique, config, distant, harnais, liens, notifications, plateforme, poste, rangement,
               telegram, transcription)
from .cerveau import Cerveau, Erreur, Interdit, Introuvable, adresse_du_lien
from .executions import Executions
from .routines import Ordonnanceur, analyser, prochaine

WEB = Path(__file__).resolve().parent / "web"
TAILLE_MAX = 2_000_000
DEPOT_MAX = 20_000_000
if plateforme.WINDOWS:      # un autre programme peut y avoir déclaré « .js » en texte brut : le navigateur refuserait l'interface
    for _ext, _genre in mimetypes.MimeTypes().types_map[True].items():
        mimetypes.add_type(_genre, _ext)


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
        self.favoris = self.executions.favoris
        self.telegram = telegram.Pont(self)
        self.mots_de_passe: list[str] = []      # documents protégés : en mémoire, oubliés au redémarrage
        self.appareils = distant.Appareils(self.executions.dossier)
        self.notifications = notifications.Notifications(self)
        self.dictees = transcription.Dictees(self.cfg.get("telegram") or {}, self.executions.dossier,
                                             self.executions.journal)
        self.porte_distante = False         # vrai quand la seconde porte écoute

    def enrichir(self, t: dict) -> dict:
        cible = "t:" + t["id"]
        dernier = (self.executions._metas.get(cible) or {}).get("dernier") or ""
        reportee = t["groupe"] != "clos" and t["reporte"] > date.today().isoformat()
        return {**t, "reportee": reportee, "active": self.executions.est_active(cible), "routine_active": routine_valide(t["routine"]),
                "activite": max(t["activite"], dernier),
                "pilote": self.executions.est_pilote({"tache": t["id"]}),
                "a_trier": len(self.executions.meta(cible)["fichiers"]) if cible in self.executions._metas else 0}

    def etat_general(self) -> dict:
        liste, ordre = harnais.profils(self.cfg, self.etat.lire())
        t = self.cfg["taches"]
        # Ce qui attend l'utilisateur : une réponse, ou une validation quand ce statut existe.
        a_moi = {t["roles"]["attente_utilisateur"]} | ({t["roles"]["termine"]} if t["roles"].get("valide") else set())
        return {"a_moi": sum(x["statut"] in a_moi and x["reporte"] <= date.today().isoformat() for x in self.cerveau.scanner()["taches"].values()),
                "cerveau": {"nom": self.cfg["cerveau"]["nom"], "racine": str(self.cerveau.racine),
                            "miroirs": bool(self.cerveau.miroirs) and not self.cerveau.index.complet()},
                "statuts": self.cerveau.statuts(),
                "roles": t["roles"], "capture": t.get("capture", ""), "profils": liste, "ordre": ordre,
                "actives": self.executions.actives(), "a_trier": len(self.executions.a_trier()),
                "routines_en_pause": bool(self.etat.lire().get("routines_en_pause")),
                "interrompues": len(self.executions.interrompues),
                "telegram": self.telegram.etat(), "dictee": self.dictees.disponible(),
                "dictees_en_cours": self.dictees.en_cours(),
                "distant": {"actif": self.porte_distante, "a_distance": False, "appareil": None}}

    def avec_etat(self, t: dict) -> dict:
        """La tâche et sa zone « État » : ce que l'agent attend de l'utilisateur."""
        return {**t, "etat": self.cerveau.etat_de(t["id"])}

    def appareils_du_poste(self) -> dict:
        return {"actif": self.porte_distante, "adresse": self.cfg["distant"].get("nom") or "",
                "appareils": self.appareils.liste(), "annonce": self.appareils.annonce}

    def deposer(self, cible: str, nom: str, contenu: bytes) -> dict:
        """Pièce jointe : rangée avec la conversation, hors du cerveau, effacée avec elle."""
        if not contenu:
            raise Erreur("fichier vide")
        nom = re.sub(r"[^\w .()-]", "_", Path(nom or "").name).strip(" .")[-100:] or "fichier"
        nom = plateforme.nom_admis(nom)
        dossier = self.executions._dossier(self.executions.contexte(cible)["cible"]) / "depots"
        dossier.mkdir(exist_ok=True)
        p, n = dossier / nom, 1
        while True:
            try:
                with open(p, "xb") as f:
                    f.write(contenu)
                return {"nom": nom, "chemin": str(p), "taille": len(contenu)}
            except FileExistsError:
                n += 1
                p = dossier / f"{Path(nom).stem}-{n}{Path(nom).suffix}"

    def niveau(self, chemin: str) -> dict:
        n = self.cerveau.niveau(chemin)
        n["taches"] = [self.enrichir(t) for t in n["taches"]]
        n["sous_taches"] = [self.enrichir(t) for t in n["sous_taches"]]
        n["active"] = self.executions.est_active("d:" + n["chemin"])
        n["pilote"] = self.executions.est_pilote({"tache": None})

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
        taches = [t for t in taches if not t["reportee"] or t["active"]]     # reportées : hors de vue jusqu'à leur date
        ouvertes = [t for t in taches if t["groupe"] != "clos"]
        roles = self.cfg["taches"]["roles"]
        attente = roles["attente_utilisateur"]
        horizon = (date.today() + timedelta(days=7)).isoformat()
        titres = {t["id"]: t["titre"] for t in taches}
        recent = lambda t: t["modifie"]
        choisir = lambda statut: [self.avec_etat(t) for t in sorted(
            (t for t in taches if t["statut"] == statut), key=recent, reverse=True)]
        return {"attente": choisir(attente),
                "a_valider": choisir(roles["termine"]) if roles.get("valide") else [],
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

    def importantes(self) -> dict:
        """Tâches étoilées : échéance la plus proche d'abord, puis dernière activité."""
        taches = [self.enrichir(t) for t in self.cerveau.scanner()["taches"].values() if t["importante"]]
        taches = [t for t in taches if not t["reportee"]]
        taches.sort(key=lambda t: t["activite"], reverse=True)
        taches.sort(key=lambda t: t["echeance"] or "9999")
        return {"taches": taches}

    def recents(self, closes: bool = False, limite: int = 150) -> dict:
        """Tâches par dernière activité, la plus récente d'abord : pour reprendre le fil du travail."""
        taches = [self.enrichir(t) for t in self.cerveau.scanner()["taches"].values()
                  if closes or t["groupe"] != "clos"]
        if not closes:
            taches = [t for t in taches if not t["reportee"] or t["active"]]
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

    def _autoriser(self, methode: str, route: str, q: dict, c: dict):
        """Sur le poste, tout geste est permis ; la porte distante a sa table."""

    def _encore_admis(self) -> bool:
        return True

    ATTENTE_FLUX_S = 20
    ISOLER = False              # conversion refusée si elle ne peut être coupée du réseau
    SUR_PLACE = True
    COMPRESSER = False          # sur le poste, inutile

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

    # Page HTML affichée avec les fichiers voisins qu'elle appelle (styles, images, scripts, polices, médias).
    VOISINS = frozenset("html htm xhtml css js mjs png jpg jpeg gif webp avif svg ico mp4 webm mp3 ogg wav m4a woff woff2 ttf otf".split())
    # « active » : scripts permis dans une origine opaque, sans lecture de l'application ni des services du poste.
    BACS = {"fixe": "sandbox", "active": "sandbox allow-scripts; connect-src https: data: blob:"}

    _politique: str | None = None       # l'interface ne charge et n'exécute que ses propres fichiers

    def end_headers(self):
        politique, self._politique = self._politique, None
        if politique:
            self.send_header("Content-Security-Policy", politique)
            self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "SAMEORIGIN")
        super().end_headers()

    def _propre(self, donnees):
        return donnees

    def _json(self, donnees, code: int = 200):
        corps = json.dumps(self._propre(donnees), ensure_ascii=False).encode()
        compresse = self.COMPRESSER and len(corps) > 2000 and "gzip" in self.headers.get("Accept-Encoding", "")
        if compresse:
            corps = gzip.compress(corps, 5)
        self.send_response(code)
        if compresse:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        if code >= 400:   # le corps de la requête n'a peut-être pas été lu
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(corps)

    def _image(self, png: bytes):
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(png)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(png)

    def _page_web(self, chemin: str):
        """`<mode>/<source>/<chemin>` : l'adresse suit l'arborescence, les liens relatifs aboutissent."""
        mode, _, reste = chemin.partition("/")
        source, _, rel = (unquote(x) for x in reste.partition("/"))
        if mode not in self.BACS:
            raise Introuvable("mode d'affichage inconnu")
        if rel.rsplit(".", 1)[-1].lower() not in self.VOISINS:
            raise Interdit("ce type de fichier n'est pas servi à une page")
        self._fichier(self.app.cerveau.fichier(rel, source), True, self.BACS[mode])

    def _fichier(self, p: Path, bac_a_sable: bool, bac: str = "sandbox"):
        genre = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if genre.startswith("text/") or genre in ("application/javascript", "application/json"):
            genre += "; charset=utf-8"
        with open(p, "rb") as f:
            self._envoyer(f, genre, bac_a_sable, bac)

    def _envoyer(self, f, genre: str, bac_a_sable: bool, bac: str = "sandbox"):
        """Par blocs : une vidéo ne tient pas en mémoire. Une plage demandée est servie seule."""
        taille = os.fstat(f.fileno()).st_size
        debut, fin = 0, taille - 1
        m = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", self.headers.get("Range", "")) if bac_a_sable else None
        if m and (m[1] or m[2]) and taille:
            if m[1]:
                debut, fin = int(m[1]), min(int(m[2] or fin), fin)
            else:
                debut = max(0, taille - int(m[2]))
            if debut > fin:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{taille}")
                self.send_header("Content-Length", "0")
                return self.end_headers()
        self.send_response(206 if m and (m[1] or m[2]) and taille else 200)
        if m and (m[1] or m[2]) and taille:
            self.send_header("Content-Range", f"bytes {debut}-{fin}/{taille}")
        self.send_header("Content-Type", genre)
        self.send_header("Content-Length", str(fin - debut + 1))
        if bac_a_sable:
            self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        passif = genre == "application/pdf" or (genre.split("/")[0] in ("image", "audio", "video")
                                                 and "svg" not in genre)
        if bac_a_sable:   # un document du cerveau ne s'exécute jamais dans l'origine de l'application
            if not passif:    # PDF, image, son, vidéo : sans script, lisibles par le navigateur
                self.send_header("Content-Security-Policy", bac)
            self.send_header("Content-Disposition", "inline")
            self.send_header("Cache-Control", "no-store")
        else:
            self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        f.seek(debut)
        reste = fin - debut + 1
        while reste > 0:
            bloc = f.read(min(256 * 1024, reste))
            if not bloc:                    # fichier raccourci entre-temps : la longueur annoncée ne tient plus
                self.close_connection = True
                break
            self.wfile.write(bloc)
            reste -= len(bloc)

    def _brut(self, maximum: int, delai: float | None = None) -> bytes:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or self.headers.get("Transfer-Encoding"):
            raise Erreur("longueur de la requête attendue")
        if n > maximum:
            raise Erreur(f"trop volumineux : {maximum // 1_000_000 or 1} Mo au plus")
        if delai is None:
            return self.rfile.read(n)
        limite, recu = time.monotonic() + delai, b""        # goutte à goutte compris
        self.connection.settimeout(delai)
        while len(recu) < n and time.monotonic() < limite:
            try:
                bloc = self.rfile.read1(n - len(recu))
            except TimeoutError:
                break
            if not bloc:
                break
            recu += bloc
        if len(recu) < n:
            raise Erreur("requête incomplète")
        self.connection.settimeout(self.timeout)
        return recu

    def _corps(self, maximum: int = TAILLE_MAX, delai: float | None = None) -> dict:
        try:
            d = json.loads(self._brut(maximum, delai) or b"{}")
        except ValueError:
            raise Erreur("JSON invalide")
        if not isinstance(d, dict):
            raise Erreur("objet JSON attendu")
        return d

    def _adresse(self):
        try:
            return urlsplit(self.path)
        except ValueError:
            self._json({"erreur": "adresse invalide"}, 400)

    def _traiter(self, methode: str):
        url = self._adresse()
        if url is None:
            return
        try:
            q = {k: v[0] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
            self._garde(methode != "GET")
            if not url.path.startswith("/api/"):
                if methode != "GET":
                    raise Erreur("méthode non admise")
                return self._statique(url.path)
            route = url.path[5:]
            if methode == "POST" and route in ("depot", "dictee"):
                self._autoriser(methode, route, q, {})
                contenu = self._brut(DEPOT_MAX)
                return self._json(self.app.dictees.lancer(contenu) if route == "dictee" else
                                  self.app.deposer(q.get("cible", ""), q.get("nom", ""), contenu))
            corps = self._corps() if methode != "GET" else {}
            self._autoriser(methode, route, q, corps)
            if methode == "GET" and route == "flux":
                return self._flux(q.get("cible", "*"))
            if methode == "GET" and route == "apercu":
                source = self.app.cerveau.fichier(q.get("chemin", ""), q.get("source", "cerveau"))
                if bureautique.est_protege(source):
                    raise bureautique.Verrouille("document protégé par un mot de passe")
                return self._fichier(apercu.pdf(source, self.app.executions.dossier, isole=self.ISOLER), True)
            if methode == "GET" and route == "fichier":
                return self._fichier(self.app.cerveau.fichier(q.get("chemin", ""), q.get("source", "cerveau")), True)
            if methode == "GET" and route.startswith("page-web/"):
                return self._page_web(route[9:])
            if methode == "GET" and route == "page":
                source = self.app.cerveau.fichier(q.get("chemin", ""), q.get("source", "cerveau"))
                n = int(q["n"]) if q.get("n", "").isdecimal() else 1
                return self._image(apercu.page(source, n, self.app.executions.dossier, self.ISOLER))
            resultat = self._route(methode, route, q, corps)
            self._json(resultat)
        except Erreur as e:
            self._json({"erreur": str(e)}, e.code)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as e:
            self.app.executions.journal(f"api {methode} {url.path} : {e!r}")
            if plateforme.fichier_occupe(e):
                return self._json({"erreur": "fichier ouvert dans un autre programme : fermez-le, puis recommencez"}, 409)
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
            champs = {k: c[k] for k in ("routine", "automatisation", "echeance", "statut", "parent", "priorite",
                                        "occurrence") if c.get(k)}
            listes = {k: [str(x) for x in c.get(k) or []][:30] for k in ("fini", "etapes")}
            t = cer.creer_tache(c.get("niveau", ""), c.get("titre", ""), c.get("corps", ""), **listes, **champs)
            ex.signaler()
            return app.enrichir(t)
        if cle == ("PATCH", "tache"):
            ident = cer.id_tache(c.get("id", ""))
            champs = {k: c[k] for k in ("statut", "echeance", "reporte", "routine", "automatisation", "parent", "priorite",
                                        "importante", "occurrence") if k in c}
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
        if cle == ("POST", "suppression"):
            if "chemin" in c:
                return ex.supprimer_fichier(str(c["chemin"]), str(c.get("source") or "cerveau"), c.get("confirmer") is True)
            return ex.supprimer_tache(c.get("id", ""))
        if cle == ("POST", "deplacement"):
            if "chemin" not in c:
                return ex.deplacer_tache(c.get("id", ""), str(c.get("niveau") or ""))
            lieu = {k: str(c[k]) for k in ("niveau", "dossier", "vers") if c.get(k) is not None}
            if not {"niveau", "dossier"} & set(lieu):
                raise Erreur("destination requise")
            return ex.deplacer_fichier(str(c["chemin"]), str(c.get("source") or "cerveau"), **lieu,
                                       confirmer=c.get("confirmer") is True)
        if cle == ("POST", "projet"):
            r = rangement.creer_projet(cer, str(c.get("niveau") or ""), str(c.get("nom") or ""), str(c.get("objectif") or ""))
            ex.signaler()
            return r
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
        if cle == ("POST", "site"):
            r = cer.creer_lien(str(c.get("dossier") or ""), str(c.get("titre") or ""), str(c.get("adresse") or ""))
            ex.signaler()
            return r
        if cle == ("GET", "documents"):
            return cer.documents(q.get("chemin", ""), q.get("sous", ""))
        if cle == ("GET", "texte"):
            chemin, source = q.get("chemin", ""), q.get("source", "cerveau")
            p = cer.fichier(chemin, source)
            return {**apercu.texte(p), **({"lien": adresse_du_lien(p)} if p.suffix.lower() == ".url" else {}),
                    "protege": cer.classe(cer.rel_document(chemin, source))["protege"]}
        if cle == ("GET", "pages"):
            source = cer.fichier(q.get("chemin", ""), q.get("source", "cerveau"))
            return {"pages": apercu.pages(source, ex.dossier, self.ISOLER)[1]}
        if cle == ("PUT", "texte"):
            r = cer.ecrire_texte(c.get("chemin", ""), c.get("source", "cerveau"), str(c.get("texte", "")),
                                 str(c.get("mtime", "")), bool(c.get("confirmer")))
            ex.signaler()
            return r
        if cle == ("GET", "bureautique"):
            chemin, source = q.get("chemin", ""), q.get("source", "cerveau")
            return {**bureautique.lire(cer.fichier(chemin, source)),
                    "protege": cer.classe(cer.rel_document(chemin, source))["protege"]}
        if cle == ("POST", "deverrouiller"):
            source = cer.fichier(c.get("chemin", ""), c.get("source", "cerveau"))
            return bureautique.deverrouiller(source, str(c.get("mot_de_passe", "")), self.app.mots_de_passe)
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
        if cle == ("POST", "liens"):            # lecture seule : ce que désignent les chemins cités
            refs, attente = c.get("refs"), []
            trouves = liens.resoudre(cer, refs if isinstance(refs, list) else [], str(c.get("base") or ""), attente)
            return {"liens": trouves, "attente": attente}
        if cle == ("POST", "lien"):
            return liens.ouvrir(cer, str(c.get("ref") or ""), str(c.get("base") or ""))
        if cle == ("POST", "stop"):
            return ex.stop(c.get("cible", ""))
        if cle == ("POST", "automatisation"):
            return ex.automatiser(cer.id_tache(c.get("id", "")))
        if cle == ("POST", "tri"):
            cible = c.get("cible") or "t:" + c.get("id", "")
            return ex.trier(cible, c.get("chemin", ""), c.get("action", ""))
        if cle == ("GET", "importantes"):
            return app.importantes()
        if cle == ("GET", "favoris"):
            return app.favoris.liste()
        if cle == ("POST", "favori"):
            r = app.favoris.marquer(str(c.get("chemin") or ""), str(c.get("source") or "cerveau"), c.get("favori") is True)
            ex.signaler()
            return r
        if cle == ("GET", "recents"):
            limite = int(q["limite"]) if re.fullmatch(r"[1-9]\d{0,3}", q.get("limite", "")) else 150
            return app.recents(q.get("closes") in ("1", "true", "oui"), limite)
        if cle == ("GET", "aujourdhui"):
            return app.aujourdhui()
        if cle == ("GET", "recherche"):
            r = cer.recherche(q.get("q", ""))
            r["taches"] = [app.enrichir(t) for t in r["taches"]]
            return r
        if cle == ("POST", "profils"):
            return app.regler_profils(c.get("defaut"), c.get("ordre"), c.get("reactiver"))
        if cle == ("GET", "poste"):
            return cer.poste.lister(q.get("chemin", ""))
        if cle == ("GET", "poste/recherche"):
            return cer.poste.rechercher(q.get("q", ""))
        if cle == ("GET", "dictee"):
            return app.dictees.lire(q.get("id", ""))
        if cle == ("GET", "appareils"):
            return app.appareils_du_poste()
        if cle == ("POST", "appareils"):
            if not app.porte_distante:
                raise Erreur("l'accès distant est fermé : activez [distant] dans la configuration")
            return app.appareils.creer_code(c.get("nom", ""), app.cfg["distant"]["nom"])
        if cle == ("POST", "appareils/revoquer"):
            app.appareils.revoquer(str(c.get("nom") or ""), c.get("tous") is True)
            ex.signaler()
            return app.appareils_du_poste()
        if cle == ("POST", "signal"):
            ex.signaler()
            return {"ok": True}
        e = Erreur(f"route inconnue : {m} /api/{route}")
        e.code = 404
        raise e

    def _statique(self, chemin: str):
        nom = "index.html" if chemin in ("/", "") else chemin.lstrip("/")
        p = WEB / nom
        if plateforme.recu(nom) != nom or "/" in nom or nom.startswith(".") or not p.is_file():
            e = Erreur("introuvable")
            e.code = 404
            raise e
        self._politique = distant.POLITIQUE
        self._fichier(p, False)

    def _flux(self, cible: str):
        ex = self.app.executions
        if cible != "*":
            cible = ex.contexte(cible)["cible"]
        q = ex.abonner(cible)
        q.page = self.SUR_PLACE         # une page du poste, à l'écran : elle peut suivre une notification
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(b": ouvert\n\n")
            self.wfile.flush()
            muet = 0.0
            while self._encore_admis():
                try:
                    ev = q.get(timeout=self.ATTENTE_FLUX_S)
                    if not self._encore_admis():
                        break
                    self.wfile.write(f"data: {json.dumps(self._propre(ev), ensure_ascii=False)}\n\n".encode())
                except queue.Empty:
                    muet += self.ATTENTE_FLUX_S
                    if muet < 20:
                        continue
                    muet = 0.0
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


class RequeteDistante(Requete):
    """Toute requête reçue par cette porte est distante, quels que soient ses en-têtes."""
    appareil: dict | None = None
    timeout = 30                # une connexion muette ne retient pas un fil indéfiniment
    COMPRESSER = True           # « aujourd'hui » pèse 300 ko sur un cerveau réel : trop pour un réseau mobile
    ATTENTE_FLUX_S = 1          # une révocation coupe le flux ouvert dans la seconde
    ISOLER = True
    SUR_PLACE = False

    def _propre(self, donnees):
        """Toute réponse et tout événement : une clé écrite dans une tâche ou une discussion ne sort pas."""
        return poste.caviarder(donnees)

    def _hotes(self) -> set[str]:
        return {self.app.cfg["distant"]["nom"], self.app.cfg["distant"]["nom"] + ":443"}

    def _traiter(self, methode: str):
        self.appareil = self._politique = self._temoin = None
        url = self._adresse()
        if url is None:
            return
        try:
            if self.headers.get("Transfer-Encoding") or (methode == "GET" and self.headers.get("Content-Length", "0") != "0"):
                raise Erreur("requête refusée")     # corps non lu : il passerait pour la requête suivante du relais
            self._garde(methode != "GET")
            compte = self.headers.get("Tailscale-User-Login", "")
            if compte.lower() != self.app.cfg["distant"]["compte"].lower():
                raise Interdit("compte non autorisé")
            if methode == "GET" and url.path.lstrip("/") in distant.PUBLICS:
                return self._statique(url.path)
            if methode == "POST" and url.path == "/api/association":
                return self._associer()
            try:
                self.appareil = self.app.appareils.verifier(self._jeton())
            except distant.NonAssocie:
                if methode == "GET" and not url.path.startswith("/api/"):
                    return self._page_association()
                raise
        except Erreur as e:
            return self._json({"erreur": str(e)}, e.code)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except Exception as e:
            self.app.executions.journal(f"porte distante {methode} {url.path[:80]} : {e!r}")
            return self._json({"erreur": "erreur interne"}, 500)
        super()._traiter(methode)

    def _jeton(self) -> str | None:
        for morceau in self.headers.get("Cookie", "").split(";"):
            nom, _, valeur = morceau.strip().partition("=")
            if nom == distant.COOKIE:
                return valeur
        return None

    def _associer(self):
        if not self.server.associations.acquire(blocking=False):
            raise distant.Occupe("trop d'associations en cours : réessayez dans quelques secondes")
        try:
            c = self._corps(2000, delai=5)
        finally:
            self.server.associations.release()
        jeton, nom = self.app.appareils.associer(c.get("code"), c.get("nom"))
        self.app.executions.signaler()
        self._json({"ok": True, "nom": nom}, temoin=f"{jeton}; Max-Age={400 * 86400}")

    def _json(self, donnees, code: int = 200, temoin: str | None = None):
        if temoin is not None:
            self._temoin = f"{distant.COOKIE}={temoin}; Path=/; Secure; HttpOnly; SameSite=Strict"
        super()._json(donnees, code)

    def send_response(self, code, message=None):
        super().send_response(code, message)
        temoin, self._temoin = getattr(self, "_temoin", None), None
        if temoin:
            self.send_header("Set-Cookie", temoin)

    def _page_association(self):
        self._politique = distant.POLITIQUE
        corps = (WEB / "associer.html").read_bytes()
        self.send_response(401)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def _encore_admis(self) -> bool:
        return bool(self.appareil) and self.app.appareils.associe(self.appareil["empreinte"])

    def _autoriser(self, methode: str, route: str, q: dict, c: dict):
        distant.autoriser(self.app, methode, route, q, c)

    def _route(self, m: str, route: str, q: dict, c: dict):
        app, a = self.app, self.appareil
        cle = (m, route)
        if cle == ("POST", "dissociation"):
            app.appareils.revoquer(a["nom"])
            app.executions.signaler()
            self._temoin = f"{distant.COOKIE}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict"
            return {"ok": True}
        if cle == ("GET", "notifications"):
            return {"cle": app.notifications.cle(), "abonne": bool(a.get("abonnement"))}
        if cle == ("POST", "notifications"):
            abonnement = c.get("abonnement")
            app.appareils.modifier(a["empreinte"],
                                   abonnement=notifications.valider(abonnement) if abonnement else None)
            return {"ok": True, "abonne": bool(abonnement)}
        if cle == ("POST", "message"):
            c = {**c, "origine": "utilisateur"}
        r = distant.filtrer(app, m, route, super()._route(m, route, q, c))
        if cle == ("POST", "message"):
            cible = app.executions.contexte(c.get("cible", ""))["cible"]
            if app.executions.est_active(cible):
                app.notifications.suivre(cible)
                app.appareils.journal(f"message envoyé par {a['nom']} : {cible}")
        if isinstance(r, dict) and "distant" in r:
            r["distant"] = {"actif": True, "a_distance": True, "appareil": a["nom"]}
        return r


class Serveur(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not plateforme.WINDOWS    # là-bas, deux services se partageraient le même port sans erreur


class ServeurDistant(Serveur):
    """Connexions plafonnées : un appareil non associé ne prive pas le poste de ses descripteurs."""
    CONNEXIONS_MAX = 64
    ASSOCIATIONS_MAX = 8        # seule attente possible sans jeton : elle ne prend pas la place d'un appareil associé

    def __init__(self, *a):
        self._places = threading.BoundedSemaphore(self.CONNEXIONS_MAX)
        self.associations = threading.BoundedSemaphore(self.ASSOCIATIONS_MAX)
        super().__init__(*a)

    def process_request(self, request, client_address):
        if not self._places.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._places.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._places.release()

    def handle_error(self, request, client_address):
        pass                    # coupure ou délai dépassé : rien à écrire


def creer_serveur(app: Application, port: int | None = None) -> Serveur:
    s = app.cfg["serveur"]
    gestionnaire = type("RequeteLiee", (Requete,), {"app": app})
    return Serveur((s["hote"], s["port"] if port is None else port), gestionnaire)


def creer_porte_distante(app: Application, port: int | None = None) -> Serveur | None:
    """La seconde porte, sur la boucle locale seulement ; None si la configuration ne l'active pas."""
    d = distant.reglage(app.cfg)
    if not d:
        return None
    gestionnaire = type("RequeteDistanteLiee", (RequeteDistante,), {"app": app})
    porte = ServeurDistant((d["hote"], d["port"] if port is None else port), gestionnaire)
    app.porte_distante = True
    return porte


def ouvrir_porte_distante(app: Application):
    """Une porte distante mal réglée reste fermée ; l'usage sur le poste continue."""
    try:
        porte = creer_porte_distante(app)
    except (Erreur, OSError, ValueError, TypeError) as e:
        app.executions.journal(f"porte distante fermée : {e}")
        print(f"Porte distante fermée : {e}", flush=True)
        return
    if porte:
        threading.Thread(target=porte.serve_forever, daemon=True, name="porte-distante").start()
        app.notifications.start()


def servir(app: Application | None = None):
    app = app or Application()
    app.executions.relever_interruptions()
    serveur = creer_serveur(app)
    Ordonnanceur(app.cerveau, app.executions, app.etat).start()
    app.cerveau.index.rafraichir(journal=app.executions.journal, quand_fini=app.executions.signaler)
    if app.telegram.configure():
        app.telegram.start()
    if app.cfg["bureau"]["actif"]:
        bureau.Bureau(app).start()
    ouvrir_porte_distante(app)
    hote, port = serveur.server_address[:2]
    print(f"GoldenBrain Zéro — {app.cfg['cerveau']['nom']} — http://{hote}:{port}", flush=True)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
