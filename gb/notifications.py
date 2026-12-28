"""Notifications sans contenu : le transporteur ne voit que l'heure et l'appareil (Web Push, RFC 8030 et 8292)."""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from . import bureau, plateforme
from .cerveau import Erreur

# seuls transporteurs admis : l'adresse d'abonnement vient du téléphone, le poste ne doit pas appeler n'importe où
TRANSPORTEURS = ("fcm.googleapis.com", "push.services.mozilla.com", "push.apple.com", "notify.windows.com")
REPOS_S = 3


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _brute(der: bytes) -> bytes:
    """Signature ECDSA DER (SEQUENCE de deux INTEGER) vers r || s, 64 octets."""
    if len(der) < 8 or der[0] != 0x30 or der[1] != len(der) - 2:
        raise Erreur("signature inattendue")
    sortie, i = b"", 2
    for _ in range(2):
        if der[i] != 0x02:
            raise Erreur("signature inattendue")
        n = der[i + 1]
        sortie += der[i + 2:i + 2 + n].lstrip(b"\0").rjust(32, b"\0")
        i += 2 + n
    if len(sortie) != 64:
        raise Erreur("signature inattendue")
    return sortie


def valider(abonnement) -> dict:
    """Ne garde que l'adresse : sans contenu, les clés de chiffrement ne servent pas."""
    adresse = abonnement.get("endpoint") if isinstance(abonnement, dict) else None
    try:
        u = urlsplit(adresse or "")
        hote, port = u.hostname or "", u.port
    except ValueError:
        hote, port, u = "", None, None
    if not u or not re.fullmatch(r"[!-~]+", adresse) or u.scheme != "https" or port not in (None, 443) or u.username or len(adresse) > 1000 \
            or not any(hote == t or hote.endswith("." + t) for t in TRANSPORTEURS):
        raise Erreur("service de notification non reconnu")
    return {"endpoint": adresse}


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Notifications(threading.Thread):
    """Prévient les appareils abonnés quand une tâche se met à attendre l'utilisateur."""

    def __init__(self, app):
        super().__init__(daemon=True, name="notifications")
        self.app = app
        self.fichier = Path(app.executions.dossier) / "notifications.pem"
        self._verrou = threading.Lock()
        self._suivies: set[str] = set()         # confiées depuis un appareil : leur fin se signale
        self._ouvrir = urllib.request.build_opener(_SansRedirection).open

    # --- Signature -----------------------------------------------------------

    def _openssl(self, *args, entree: bytes = b"") -> bytes:
        try:
            r = plateforme.run(["openssl", *args], input=entree, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            raise Erreur("la commande openssl est absente : notifications indisponibles")
        if r.returncode:
            raise Erreur("openssl a refusé la signature")
        return r.stdout

    def _cle_privee(self) -> Path:
        with self._verrou:
            if not self.fichier.exists():
                pem = self._openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout")
                tmp = self.fichier.with_suffix(".tmp")
                tmp.unlink(missing_ok=True)
                with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
                    f.write(pem)
                plateforme.remplacer(tmp, self.fichier)
        return self.fichier

    def cle(self) -> str:
        der = self._openssl("ec", "-in", str(self._cle_privee()), "-pubout", "-outform", "DER")
        point = der[-65:]
        if point[:1] != b"\x04":
            raise Erreur("clé publique inattendue")
        return _b64(point)

    def _jeton(self, origine: str) -> str:
        cfg = self.app.cfg["distant"]
        corps = {"aud": origine, "exp": int(time.time()) + 12 * 3600, "sub": f"https://{cfg.get('nom') or 'localhost'}"}
        clair = ".".join(_b64(json.dumps(x, separators=(",", ":")).encode())
                         for x in ({"typ": "JWT", "alg": "ES256"}, corps))
        der = self._openssl("dgst", "-sha256", "-sign", str(self._cle_privee()), entree=clair.encode())
        return f"{clair}.{_b64(_brute(der))}"

    # --- Envoi ---------------------------------------------------------------

    def prevenir(self) -> int:
        """Une notification vide à chaque appareil abonné ; un abonnement éteint est effacé."""
        envoyes, cle = 0, None
        for a in self.app.appareils.abonnes():
            adresse = a["abonnement"]["endpoint"]
            try:
                valider(a["abonnement"])
                cle = cle or self.cle()
                u = urlsplit(adresse)
                r = urllib.request.Request(adresse, data=b"", method="POST", headers={
                    "TTL": "86400", "Urgency": "high", "Topic": "goldenbrain", "Content-Length": "0",
                    "Authorization": f"vapid t={self._jeton(f'{u.scheme}://{u.netloc}')}, k={cle}"})
                with self._ouvrir(r, timeout=20):
                    envoyes += 1
            except urllib.error.HTTPError as e:
                if e.code in (404, 410):
                    self.app.appareils.modifier(a["empreinte"], abonnement=None)
                self.app.executions.journal(f"notification refusée ({e.code})")
            except Exception as e:      # l'échec d'un appareil ne prive pas les suivants
                self.app.executions.journal(f"notification non envoyée : {type(e).__name__}")
        return envoyes

    # --- Veille --------------------------------------------------------------

    def suivre(self, cible: str):
        self._suivies.add(cible)

    def _attente(self) -> set[str]:
        return bureau.en_attente(self.app)

    def nouveautes(self, avant: set[str]) -> tuple[bool, set[str]]:
        """(faut-il prévenir, tâches en attente)."""
        apres = self._attente()
        finies = {c for c in self._suivies if not self.app.executions.est_active(c)}
        self._suivies -= finies
        return bool(apres - avant or finies), apres

    def run(self):
        ex = self.app.executions
        q, avant = ex.abonner("*"), self._attente()
        while True:
            q.get()
            time.sleep(REPOS_S)             # plusieurs changements de suite : une seule notification
            while not q.empty():
                q.get_nowait()
            try:
                prevenir, avant = self.nouveautes(avant)
                if prevenir:
                    self.prevenir()
            except Exception as e:          # le fil doit survivre
                ex.journal(f"notifications : {type(e).__name__}")
