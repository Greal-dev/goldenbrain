"""Pont Telegram : parler à la direction du second cerveau depuis un bot.

Seules les conversations autorisées (identifiants de chat configurés) sont écoutées ; tout autre
message est ignoré. Le jeton est lu par la commande de secrets, jamais écrit. Un message reçu vaut
un message saisi dans l'interface : il part à la cible courante (la direction générale par défaut).
Un vocal est transcrit par une commande externe configurée, puis traité comme un message saisi.
"""
from __future__ import annotations

import json
import os
import queue
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .cerveau import Erreur

AIDE = ("Vous parlez à la direction de votre second cerveau.\n"
        "/aujourdhui — ce qui attend, tourne, arrive à échéance\n"
        "/niveau <chemin> — parler au responsable d'un niveau (/niveau . pour la direction générale)\n"
        "/tache <id> — parler à l'exécutant d'une tâche\n"
        "/ou — à qui je parle\n"
        "/harnais, /model, /nouveau, /stop — comme dans l'application\n"
        "Tout autre message, écrit ou vocal, est transmis à l'interlocuteur courant.")

TAILLE_MAX = 20 * 1024 * 1024      # au-delà, Telegram refuse le téléchargement à un bot
TROP_GROS = "Audio trop volumineux : Telegram limite les bots à 20 Mo. Envoyez-le en plusieurs parties."
TYPES = {"photo": "les photos", "video": "les vidéos", "video_note": "les messages vidéo", "sticker": "les autocollants",
         "animation": "les animations", "document": "les documents", "location": "les positions",
         "contact": "les contacts", "poll": "les sondages"}


def _audio(message: dict) -> dict | None:
    """La pièce audio d'un message : vocal, musique, ou document de type audio."""
    piece = message.get("voice") or message.get("audio")
    document = message.get("document") or {}
    return piece or (document if str(document.get("mime_type", "")).startswith("audio/") else None)


class Pont(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True, name="telegram")
        self.app = app
        self.cfg = app.cfg.get("telegram") or {}
        self.api = (self.cfg.get("api") or "https://api.telegram.org").rstrip("/")
        self.jeton = ""
        self.chats: set[str] = set()
        self.cibles: dict[str, str] = {}       # chat -> cible courante
        self.erreur = ""
        self.actif = False
        self.arret = threading.Event()
        self._verrous: dict[str, threading.Lock] = {}     # un message ordinaire à la fois par conversation
        self._vocaux: queue.Queue = queue.Queue()         # transcrits un par un, dans l'ordre d'arrivée
        self._fil_vocaux: threading.Thread | None = None

    # --- Configuration -----------------------------------------------------

    def configure(self) -> bool:
        return bool(self.cfg.get("secret_jeton") and (self.cfg.get("chats") or self.cfg.get("secret_chat")))

    def etat(self) -> dict:
        return {"configure": self.configure(), "actif": self.actif, "erreur": self.erreur,
                "vocaux": self._vocaux.unfinished_tasks}

    def _secret(self, cle: str) -> str:
        commande = [a.replace("{cle}", cle) for a in self.app.cfg["execution"]["secret"]]
        r = subprocess.run(commande, capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or not r.stdout.strip():
            raise Erreur(f"secret « {cle} » introuvable")
        return r.stdout.strip()

    def preparer(self):
        self.jeton = self._secret(self.cfg["secret_jeton"])
        self.chats = {str(c) for c in self.cfg.get("chats", [])}
        if self.cfg.get("secret_chat"):
            self.chats.add(self._secret(self.cfg["secret_chat"]))
        if not self.chats:
            raise Erreur("aucune conversation Telegram autorisée")

    # --- Appels ------------------------------------------------------------

    def _appel(self, methode: str, delai: float = 20, **params):
        donnees = urllib.parse.urlencode(params).encode()
        try:
            with urllib.request.urlopen(f"{self.api}/bot{self.jeton}/{methode}", data=donnees, timeout=delai) as r:
                d = json.loads(r.read())
        except urllib.error.HTTPError as e:
            raise Erreur(f"Telegram a répondu {e.code}")      # sans l'URL : elle contient le jeton
        except (OSError, ValueError) as e:
            raise Erreur(f"Telegram injoignable ({type(e).__name__})")
        if not d.get("ok"):
            raise Erreur(f"Telegram : {d.get('description', 'refus')}")
        return d["result"]

    def envoyer(self, chat: str, texte: str):
        texte = texte.strip() or "(vide)"
        for i in range(0, len(texte), 4000):
            try:
                self._appel("sendMessage", chat_id=chat, text=texte[i:i + 4000])
            except Erreur as e:
                self.app.executions.journal(f"telegram, envoi : {e}")
                return

    # --- Vocaux --------------------------------------------------------------

    def _telecharger(self, piece: dict, destination: Path):
        if (piece.get("file_size") or 0) > TAILLE_MAX:
            raise Erreur(TROP_GROS)
        chemin = self._appel("getFile", file_id=piece["file_id"]).get("file_path") or ""
        adresse = f"{self.api}/file/bot{self.jeton}/{urllib.parse.quote(chemin)}"
        try:
            with urllib.request.urlopen(adresse, timeout=60) as r:
                contenu = r.read(TAILLE_MAX + 1)
        except urllib.error.HTTPError as e:
            raise Erreur(f"téléchargement refusé par Telegram ({e.code})") from None    # sans l'URL : jeton
        except (OSError, ValueError) as e:
            raise Erreur(f"téléchargement interrompu ({type(e).__name__})") from None
        if len(contenu) > TAILLE_MAX:
            raise Erreur(TROP_GROS)
        destination.write_bytes(contenu)

    def _transcrire(self, piece: dict) -> str:
        commande = self.cfg.get("transcrire")
        if not commande:
            raise Erreur("aucun moteur de transcription n'est configuré.")
        minutes = self.cfg.get("transcrire_max_minutes", 30)
        with tempfile.TemporaryDirectory(prefix="vocal-", dir=self.app.executions.dossier) as d:
            fichier = Path(d) / "audio"
            self._telecharger(piece, fichier)
            try:
                r = subprocess.run([os.path.expanduser(a).replace("{fichier}", str(fichier)) for a in commande],
                                   capture_output=True, text=True, timeout=minutes * 60)
            except subprocess.TimeoutExpired:
                raise Erreur(f"la transcription a dépassé {minutes} minutes.")
            except OSError:
                raise Erreur("le moteur de transcription est introuvable sur le poste.")
        if r.returncode:
            detail = (r.stderr.strip().splitlines() or ["sans message"])[-1][:300]
            self.app.executions.journal(f"telegram, transcription : code {r.returncode}, {detail}")
            raise Erreur("le moteur de transcription a échoué (détail au journal).")
        if not r.stdout.strip():
            raise Erreur("aucune parole reconnue.")
        return r.stdout.strip()

    def _suivre_vocaux(self):
        while True:
            chat, message, piece = self._vocaux.get()
            try:
                if (piece.get("duration") or 0) >= 15:     # la transcription prend un temps voisin de la durée
                    self.envoyer(chat, "Vocal reçu : je le transcris.")
                texte = self._transcrire(piece)
                self.envoyer(chat, f"🎙 « {texte} »")
                if message.get("caption"):
                    texte = message["caption"] + "\n\n" + texte
                self._en_fil(self.traiter, chat, texte)
            except Erreur as e:
                self.envoyer(chat, f"Vocal non traité : {e}")
            except Exception as e:      # le fil doit survivre : les vocaux suivants en dépendent
                self.app.executions.journal(f"telegram, vocal : {type(e).__name__}")
                self.envoyer(chat, "Vocal non traité : erreur interne.")
            finally:
                self._vocaux.task_done()

    def _recevoir(self, chat: str, message: dict):
        """Oriente un message d'une conversation autorisée ; aucun ne reste sans réponse."""
        if message.get("text"):
            return self._en_fil(self.traiter, chat, message["text"])
        piece = _audio(message)
        if piece:
            self._vocaux.put((chat, message, piece))
            if not self._fil_vocaux:
                self._fil_vocaux = self._en_fil(self._suivre_vocaux)
            return
        nom = next((TYPES[t] for t in TYPES if t in message), "ce type de message")
        self._en_fil(self.envoyer, chat, f"Je ne sais pas traiter {nom}. Envoyez un message écrit ou vocal.")

    @staticmethod
    def _en_fil(fonction, *args) -> threading.Thread:
        fil = threading.Thread(target=fonction, args=args, daemon=True, name="telegram-message")
        fil.start()
        return fil

    # --- Traitement ----------------------------------------------------------

    def traiter(self, chat: str, texte: str):
        """Un message d'une conversation autorisée."""
        ex = self.app.executions
        texte = (texte or "").strip()
        if not texte:
            return
        cible = self.cibles.get(chat, "d:")
        nom, _, arg = texte.partition(" ")
        nom, arg = nom.lower().split("@")[0], arg.strip()
        try:
            if nom in ("/start", "/aide", "/help"):
                return self.envoyer(chat, AIDE)
            if nom == "/ou":
                return self.envoyer(chat, f"Vous parlez à : {self._nom(cible)}")
            if nom == "/aujourdhui":
                return self.envoyer(chat, self._aujourdhui())
            if nom == "/niveau":
                ctx = ex.contexte("d:" + ("" if arg in ("", ".", "/") else arg))
                self.cibles[chat] = ctx["cible"]
                return self.envoyer(chat, f"Vous parlez à : {self._nom(ctx['cible'])}")
            if nom == "/tache":
                ctx = ex.contexte("t:" + arg)
                self.cibles[chat] = ctx["cible"]
                return self.envoyer(chat, f"Vous parlez à : {self._nom(ctx['cible'])}")
            cible = ex.contexte(cible)["cible"]
            if texte.startswith("/"):       # commande : immédiate, même pendant une exécution (/stop)
                reponse = ex.message(cible, texte, origine="telegram")
                if reponse.get("commande") or not reponse.get("profil"):
                    return self.envoyer(chat, reponse.get("message") or "Fait.")
            if not texte.startswith("/") and ex.est_active(cible):
                # un traitement est en cours : le message attend son tour, le relais en place portera la réponse
                reponse = ex.message(cible, texte, origine="telegram")
                if reponse.get("en_attente"):
                    return self.envoyer(chat, "Reçu : je le traite dès la fin du traitement en cours.")
            with self._verrous.setdefault(chat, threading.Lock()):
                file = ex.abonner(cible)
                try:
                    if not texte.startswith("/") and not ex.est_active(cible):
                        ex.message(cible, texte, origine="telegram")
                    self._relayer(chat, file)
                finally:
                    ex.desabonner(cible, file)
        except Erreur as e:
            self.envoyer(chat, f"Impossible : {e}")

    def _relayer(self, chat: str, file: queue.Queue):
        limite = time.time() + self.app.cfg["execution"]["duree_max_minutes"] * 60
        while time.time() < limite:
            try:
                ev = file.get(timeout=30)
            except queue.Empty:
                continue
            if ev["t"] == "texte":
                self.envoyer(chat, ev["texte"])
            elif ev["t"] == "erreur" or (ev["t"] == "systeme" and ev.get("alerte")):
                self.envoyer(chat, "⚠ " + ev["texte"])
            elif ev["t"] == "fin":
                if ev.get("code"):
                    self.envoyer(chat, ev.get("texte") or "Fin en erreur.")
                if not ev.get("suite"):      # des messages attendaient : leur réponse suit
                    return

    def _nom(self, cible: str) -> str:
        if cible[0] == "t":
            return "l'exécutant de « " + self.app.cerveau.tache(cible[2:])["titre"] + " »"
        return "la direction générale" if cible == "d:" else f"le responsable de {cible[2:]}"

    def _aujourdhui(self) -> str:
        a = self.app.aujourdhui()
        lignes = []
        for cle, titre in (("attente", "Attend ma réponse"), ("actives", "En cours d'exécution"),
                           ("echeances", "Échéances")):
            if a[cle]:
                lignes.append(f"{titre} ({len(a[cle])})")
                lignes += [f"• {t['titre']}" + (f" — {t['echeance']}" if t["echeance"] else "") for t in a[cle][:12]]
        if a["a_trier"]:
            lignes.append(f"Fichiers à trier : {len(a['a_trier'])}")
        if a["routines_en_pause"]:
            lignes.append("Routines en pause.")
        return "\n".join(lignes) or "Rien n'attend."

    # --- Boucle ----------------------------------------------------------------

    def tour(self, decalage: int, attente: int = 50) -> int:
        """Lit les messages en attente, les traite, rend le décalage suivant."""
        for maj in self._appel("getUpdates", delai=attente + 15, offset=decalage, timeout=attente):
            decalage = max(decalage, maj["update_id"] + 1)
            message = maj.get("message") or {}
            chat = str((message.get("chat") or {}).get("id", ""))
            if chat in self.chats:                        # conversation non autorisée : ignorée, sans réponse
                self._recevoir(chat, message)
        return decalage

    def run(self):
        try:
            self.preparer()
        except (Erreur, OSError, subprocess.SubprocessError) as e:
            self.erreur = str(e)
            return
        decalage, self.actif = 0, True
        while not self.arret.is_set():
            try:
                decalage = self.tour(decalage)
                self.erreur = ""
            except Erreur as e:
                self.erreur = str(e)
                self.arret.wait(30)
        self.actif = False
