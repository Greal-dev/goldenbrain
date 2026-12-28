"""Accès distant : appareils associés, table des gestes, confinement de ce qui se lit à distance.

Écrire à un agent équivaut à exécuter des commandes sur le poste : la barrière est l'association.
Toute requête reçue par la porte distante passe par `verifier` puis `autoriser` ; une route absente
de la table est refusée.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import bureautique, plateforme, qr
from .cerveau import Confirmation, Erreur, Interdit, Introuvable
from .poste import SOURCE, cache, caviarder, masque, refuser_secret

COOKIE = "__Host-gb"
PUBLICS = {"associer.html", "associer.js", "associer.css", "manifest.webmanifest",
           "icone-192.png", "icone-512.png", "icone-masque-512.png"}
POLITIQUE = ("default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
             "frame-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'self'")
DUREE_CODE_S = 120
ESSAIS_MAX = 5
BLOCAGE_S = 60
INACTIVITE_J = 30
JOURNAL_MAX = 150
REFUS_MAX = 50              # gardés à part : une rafale de refus n'efface pas la trace d'une association
# seuls documents du cerveau modifiables à distance : un script ou une configuration peut lancer une commande
ECRIVABLES = {".md", ".txt", ".csv", ".tsv", ".tex", ".bib", ".rst", ".org", ".beancount", ".ledger"}
APPAREILS_MAX = 10
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # sans I, L, O, 0, 1


class NonAssocie(Erreur):
    code = 401


class Occupe(Erreur):
    code = 503


def _empreinte(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


class Appareils:
    """Appareils associés : le poste ne garde que l'empreinte des jetons, hors du cerveau, droits 600.

    Le fichier est relu à chaque requête : une révocation faite par la commande vaut aussitôt.
    """

    def __init__(self, dossier: Path):
        self.fichier = dossier / "appareils.json"
        self.fichier_journal = dossier / "appareils.log"
        self._verrou = threading.RLock()
        self._tenu = False
        self._code: dict | None = None
        self._echecs = 0
        self._bloque = 0.0
        self.annonce: dict | None = None

    @contextlib.contextmanager
    def _seul(self):
        """Lecture et réécriture d'un seul tenant, entre fils et entre processus (service et commande `gb`)."""
        with self._verrou:
            if self._tenu:              # déjà pris par ce fil : un second descripteur s'attendrait lui-même
                yield
                return
            f = os.open(self.fichier.with_suffix(".verrou"), os.O_RDWR | os.O_CREAT, 0o600)
            try:
                with plateforme.verrou(f):
                    self._tenu = True
                    yield
            finally:
                self._tenu = False
                os.close(f)

    def _lire(self) -> list[dict]:
        try:
            return json.loads(plateforme.lire(self.fichier))
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            return []           # illisible : personne n'est associé

    def _ecrire(self, liste: list[dict]):
        tmp = self.fichier.with_name(f"appareils-{secrets.token_hex(6)}.tmp")
        with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
            json.dump(liste, f, ensure_ascii=False, indent=1)
        plateforme.remplacer(tmp, self.fichier)

    def journal(self, fait: str):
        try:
            with self._seul():
                try:
                    lignes = self.fichier_journal.read_text("utf-8").splitlines()
                except OSError:
                    lignes = []
                lignes.append(f"{datetime.now():%Y-%m-%d %H:%M:%S} {' '.join(fait.split())[:200]}")
                refus = [i for i, l in enumerate(lignes) if l[20:].startswith("refus")]
                faits = [i for i, l in enumerate(lignes) if not l[20:].startswith("refus")]
                gardes = sorted(refus[-REFUS_MAX:] + faits[-JOURNAL_MAX:])
                with os.fdopen(os.open(self.fichier_journal, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600),
                               "w", encoding="utf-8") as f:
                    f.write("\n".join(lignes[i] for i in gardes) + "\n")
        except OSError:
            pass

    @staticmethod
    def _nom(nom: str) -> str:
        nom = " ".join(re.sub(r"[^\w .'’()-]", " ", str(nom or "")).split())[:40]
        return nom or "Téléphone"

    def liste(self) -> list[dict]:
        return [{k: a.get(k) for k in ("nom", "cree", "vu")} for a in self._valides()]

    def _valides(self) -> list[dict]:
        limite = (date.today() - timedelta(days=INACTIVITE_J)).isoformat()
        return [a for a in self._lire() if (a.get("vu") or a.get("cree") or "") >= limite]

    # --- Association -------------------------------------------------------

    def creer_code(self, nom: str, adresse: str) -> dict:
        """Sur le poste seulement. Un seul code en cours ; le nouveau remplace l'ancien."""
        with self._verrou:
            if len(self._valides()) >= APPAREILS_MAX:
                raise Erreur(f"{APPAREILS_MAX} appareils au plus : révoquez-en un d'abord")
            long = secrets.token_urlsafe(16)
            court = "".join(secrets.choice(_ALPHABET) for _ in range(10))
            self._code = {"nom": self._nom(nom), "codes": (_empreinte(long), _empreinte(court)),
                          "fin": time.monotonic() + DUREE_CODE_S}
            self._echecs = 0
        lien = f"https://{adresse}/associer.html#{long}"
        return {"code": f"{court[:5]}-{court[5:]}", "adresse": lien, "qr": qr.svg(lien), "expire_s": DUREE_CODE_S}

    def associer(self, code: str, nom: str) -> tuple[str, str]:
        """Échange un code contre un jeton : (jeton, nom retenu). Un code sert une fois."""
        code = str(code or "").strip()[:100]
        court = re.sub(r"[\s-]", "", code).upper()
        with self._seul():
            maintenant = time.monotonic()
            if maintenant < self._bloque:
                raise NonAssocie("trop d'essais : attendez une minute, puis demandez un nouveau code")
            attendu = self._code
            if attendu and maintenant > attendu["fin"]:
                attendu = self._code = None
            justes = attendu and [hmac.compare_digest(_empreinte(code), attendu["codes"][0]),
                                  hmac.compare_digest(_empreinte(court), attendu["codes"][1])]
            if not justes or not any(justes):
                self._echecs += 1
                self.journal("refus d'association : code faux ou expiré")
                if self._echecs >= ESSAIS_MAX:
                    self._code, self._echecs, self._bloque = None, 0, maintenant + BLOCAGE_S
                raise NonAssocie("code faux ou expiré : demandez-en un nouveau sur l'ordinateur")
            self._code, self._echecs = None, 0
            liste = self._valides()
            base = self._nom(nom) if str(nom or "").strip() else attendu["nom"]
            retenu, n = base, 1
            while retenu in {a["nom"] for a in liste}:
                n += 1
                retenu = f"{base} {n}"
            jeton, jour = secrets.token_urlsafe(32), date.today().isoformat()
            self._ecrire(liste + [{"nom": retenu, "empreinte": _empreinte(jeton), "cree": jour, "vu": jour}])
            self.annonce = {"nom": retenu, "quand": datetime.now().isoformat(timespec="seconds")}
            self.journal(f"associé : {retenu}")
            return jeton, retenu

    def verifier(self, jeton: str | None) -> dict:
        """L'appareil porteur du jeton, ou une erreur 401."""
        if jeton and len(jeton) < 200:
            e = _empreinte(jeton)
            for a in self._valides():
                if hmac.compare_digest(e, a["empreinte"]):
                    self._passage(a)
                    return a
        raise NonAssocie("appareil non associé")

    def _passage(self, a: dict):
        jour = date.today().isoformat()
        if a.get("vu") == jour:
            return
        with self._seul():
            liste = self._lire()
            for x in liste:
                if x["empreinte"] == a["empreinte"]:
                    x["vu"] = jour
                    self._ecrire(liste)
                    break
            else:
                return
        self.journal(f"premier passage du jour : {a['nom']}")

    def associe(self, empreinte: str) -> bool:
        return any(a["empreinte"] == empreinte for a in self._valides())

    def revoquer(self, nom: str = "", tous: bool = False) -> int:
        with self._seul():
            liste = self._lire()
            restent = [] if tous else [a for a in liste if a["nom"] != nom]
            if not tous and len(restent) == len(liste):
                raise Introuvable(f"appareil inconnu : {nom}")
            self._ecrire(restent)
            if tous:
                self._code = None
        self.journal("révoqué : " + ", ".join(a["nom"] for a in liste if a not in restent))
        return len(liste) - len(restent)

    def modifier(self, empreinte: str, **champs):
        """Complète la fiche d'un appareil (abonnement aux notifications) ; None retire le champ."""
        with self._seul():
            liste = self._lire()
            for a in liste:
                if a["empreinte"] == empreinte:
                    a.update(champs)
                    for k in [k for k, v in a.items() if v is None]:
                        del a[k]
                    self._ecrire(liste)
                    break

    def abonnes(self) -> list[dict]:
        return [a for a in self._valides() if a.get("abonnement")]


# --- Table des gestes ------------------------------------------------------

LIBRES = {
    ("GET", r) for r in (
        "etat", "arbre", "niveau", "tache", "note", "documents", "texte", "bureautique", "conversation", "commandes",
        "modeles", "recents", "importantes", "favoris", "aujourdhui", "recherche", "flux", "apercu", "fichier", "pages", "page", "poste", "poste/recherche",
        "dictee", "notifications")
} | {
    ("POST", r) for r in ("message", "case", "registre", "note", "tache", "liens", "depot", "dictee", "notifications",
                          "dissociation", "tri", "stop", "reprise", "deplacement", "favori")
} | {("PUT", "zone"), ("PUT", "note"), ("PUT", "texte"), ("PUT", "bureautique"), ("PATCH", "tache")}
CONFIRMES = {
    ("POST", "stop"): "Arrêter ce travail ?",
    ("POST", "suppression"): "Supprimer cette tâche ? Elle ira à la corbeille de l'ordinateur.",
    ("POST", "automatisation"): "Lancer cette automatisation ?",
    ("POST", "occurrence"): "Lancer cette routine maintenant ?",
    ("POST", "routines"): "Suspendre ou reprendre toutes les routines ?",
    ("POST", "profils"): "Changer le réglage des harnais ?",
}
_CHEMINS = ("chemin", "dossier", "niveau", "sous", "base", "id", "cible", "parent")


def _autorise_tache(app, m: str, c: dict) -> str | None:
    """Rend la confirmation à demander ; refuse d'écrire la commande d'une automatisation."""
    if "automatisation" in c:
        raise Interdit("la commande d'une automatisation ne s'écrit que sur l'ordinateur")
    if str(c.get("corps") or "").lstrip().startswith("---"):
        raise Interdit("les propriétés d'une tâche ne s'écrivent pas dans son texte")
    if m != "PATCH":
        return None
    # comparé après nettoyage, comme le cœur l'écrira
    if c.get("statut") and app.cerveau.statut_canonique(str(c["statut"]).strip()) == app.cfg["taches"]["roles"].get("valide"):
        return "Valider cette tâche ? Elle sera archivée."
    if c.get("routine"):
        t = app.cerveau.scanner()["taches"].get(app.cerveau.id_tache(c.get("id", "")))
        if t and t["automatisation"]:
            return "Cette routine lancera une automatisation : la programmer ?"
    return None


def _garde_note(app, m: str, c: dict):
    """Une note ne devient pas une tâche : elle y gagnerait une automatisation."""
    cer = app.cerveau
    if m == "POST":
        rel = cer.rel(cer.resoudre(str(c.get("dossier") or "")))
        if cer.dans_dossier_de_taches(rel + "/x.md"):
            raise Interdit("une note ne se crée pas dans un dossier de tâches")
    elif cer.dans_dossier_de_taches(cer.rel(cer.resoudre(str(c.get("chemin") or "")))):
        raise Interdit("le fichier d'une tâche ne se modifie que par sa fiche")


def autoriser(app, m: str, route: str, q: dict, c: dict):
    """Refuse ce qui est réservé au poste ; exige la confirmation des gestes sensibles."""
    cle = (m, route)
    if cle not in LIBRES and cle not in CONFIRMES:
        raise Interdit("ce geste se fait sur l'ordinateur")
    for d in (q, c):
        for k in _CHEMINS:
            v = d.get(k)
            if isinstance(v, str) and cache(v.removeprefix("t:").removeprefix("d:")):
                raise Introuvable(f"introuvable : {v}")
    demande = CONFIRMES.get(cle)
    if route == "tache" and m != "GET":
        demande = _autorise_tache(app, m, c)
    elif route == "note" and m != "GET":
        _garde_note(app, m, c)
    elif cle == ("POST", "deplacement") and "chemin" in c:
        raise Interdit("ranger une note ou un document se fait sur l'ordinateur")
    elif cle == ("POST", "suppression") and "chemin" in c:
        demande = ("Fichier de données protégé : le supprimer peut casser ce qui le cite." if app.cerveau.classe(str(c["chemin"]))["protege"]
                   else "Supprimer ce fichier ? Il ira à la corbeille.")
    elif cle == ("POST", "tri") and c.get("action") == "supprimer":
        demande = "Supprimer ce fichier ? Il ira à la corbeille."
    elif cle == ("POST", "message"):
        mot = str(c.get("texte") or "").strip().split(" ", 1)[0].lower()
        demande = "Arrêter ce travail ?" if mot == "/stop" else None
    if demande and c.get("confirmer") is not True:
        raise Confirmation(demande)
    cer = app.cerveau
    if route in ("texte", "bureautique", "apercu", "fichier", "pages", "page"):
        d = c if m == "PUT" else q
        lisible(cer, str(d.get("chemin") or ""), str(d.get("source") or "cerveau"), ecriture=m == "PUT")
    elif route == "suppression" and "chemin" in c:
        lisible(cer, str(c["chemin"]), str(c.get("source") or "cerveau"))
    elif route == "favori" and c.get("favori") is True:
        lisible(cer, str(c.get("chemin") or ""), str(c.get("source") or "cerveau"))
    elif route == "note" and m != "POST":
        chemin = str((c if m == "PUT" else q).get("chemin") or "")
        lisible(cer, chemin, "cerveau", ecriture=m == "PUT")
        if m == "PUT" and cer.classe(cer.rel(cer.resoudre(chemin)))["protege"] and c.get("confirmer") is not True:
            raise Confirmation("Ce fichier est protégé : l'enregistrer ?")
    elif cle in (("GET", "tache"), ("PATCH", "tache"), ("POST", "case"), ("PUT", "zone"), ("POST", "registre")):
        # son nom ne la masque pas, son contenu si ; l'écrire la rendrait
        refuser_secret(cer.racine / cer.id_tache((q if m == "GET" else c).get("id", "")))
    elif route in ("documents", "niveau"):
        lieu = f"{q.get('chemin') or ''}/{q.get('sous') or ''}"
        if masque(cer.rel(cer.resoudre(lieu)), dossier=True) or masque(lieu, dossier=True):
            raise Introuvable("introuvable")


def lisible(cer, chemin: str, source: str, ecriture: bool = False):
    """Un document masqué est introuvable ; seuls les textes s'écrivent, jamais le fichier d'une tâche."""
    p = cer.fichier(chemin, source)             # dossier cité : confinement et secrets déjà contrôlés
    rel = chemin if source == SOURCE else cer.rel_document(chemin, source)
    if source != SOURCE:
        if masque(rel) or masque(chemin):
            raise Introuvable(f"introuvable : {chemin}")
        refuser_secret(p)
    if ecriture:
        if cer.dans_dossier_de_taches(rel):
            raise Interdit("le fichier d'une tâche ne se modifie que par sa fiche")
        if p.suffix.lower() not in ECRIVABLES | set(bureautique.FORMATS) or cer.executable(p, droits=source == "cerveau"):
            raise Interdit("ce type de fichier ne se modifie que sur l'ordinateur")


def filtrer(app, m: str, route: str, r):
    """Retire des listes les documents masqués, en les comptant ; ne garde que les liens lisibles à distance."""
    if (m, route) == ("POST", "liens"):
        poste, gardes = app.cerveau.poste, {}
        for ref, lien in r["liens"].items():
            if lien["type"] in ("poste", "dossier"):
                try:
                    lien = {**lien, "chemin": poste.rel(poste.visible(lien["absolu"])), "source": SOURCE}
                except Introuvable:
                    continue
            elif lien["type"] in ("document", "note") and masque(lien["chemin"]):
                continue
            gardes[ref] = lien
        return {**r, "liens": gardes}
    if (m, route) == ("GET", "documents"):
        docs = [d for d in r["documents"] if not masque(d["chemin"])]
        dossiers = [d for d in r["dossiers"] if not masque(d["nom"], dossier=True)]
        n = len(r["documents"]) - len(docs) + len(r["dossiers"]) - len(dossiers)
        return {**r, "documents": docs, "dossiers": dossiers, "masques": n}
    if (m, route) == ("GET", "favoris"):
        return {"fichiers": [f for f in r["fichiers"] if not masque(f["chemin"])]}
    if (m, route) == ("GET", "niveau"):
        return {**r, "notes": [n for n in r["notes"] if not masque(n["chemin"])]}
    if (m, route) == ("GET", "recherche"):      # trouver une note par son secret le ferait deviner lettre à lettre
        return {**r, "notes": [n for n in r["notes"] if not masque(n["chemin"]) and _sans_secret(app, n["chemin"])],
                "taches": [t for t in r["taches"] if caviarder(t["titre"]) == t["titre"]]}
    if m == "GET" and route in ("tache", "note", "texte", "bureautique") and caviarder(r) != r:
        # caviardé, il s'enregistrerait ainsi : ce qui se modifie se refuse en entier
        raise Interdit("ce document contient une clé ou un jeton : il ne se lit que sur l'ordinateur")
    return r


def _sans_secret(app, chemin: str) -> bool:
    try:
        refuser_secret(app.cerveau.racine / chemin)
        return True
    except (Interdit, OSError):
        return False


# --- Porte -----------------------------------------------------------------

def reglage(cfg: dict) -> dict | None:
    """Réglage contrôlé de la porte distante ; None si elle est éteinte."""
    d = cfg["distant"]
    if d.get("actif") is not True:
        return None
    if d.get("hote") != "127.0.0.1":
        raise Erreur("[distant] hote : 127.0.0.1 seulement, le réseau privé passe par `tailscale serve`")
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", str(d.get("nom") or "")):
        raise Erreur("[distant] nom : nom complet du poste dans le réseau privé attendu")
    if not str(d.get("compte") or "").strip():
        raise Erreur("[distant] compte : compte du réseau privé attendu")
    if int(d.get("port") or 0) == int(cfg["serveur"]["port"]) != 0:
        raise Erreur("[distant] port : il doit différer de celui du serveur")
    return d
