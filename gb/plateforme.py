"""Ce qui change d'un système à l'autre. Le reste du code n'y pense pas : il appelle ces fonctions.

Linux est la référence : chaque fonction y fait exactement ce que faisait l'appel direct qu'elle remplace.
Les drapeaux sont lus à l'appel, jamais à l'import, pour que les tests puissent simuler un système.
"""
from __future__ import annotations

import contextlib
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

WINDOWS = os.name == "nt"
MACOS = sys.platform == "darwin"

_SANS_FENETRE = 0x08000000      # CREATE_NO_WINDOW : le service n'a pas de console, chaque commande en ouvrirait une
_NOUVEAU_GROUPE = 0x00000200    # CREATE_NEW_PROCESS_GROUP
SERVICE = "goldenbrain-zero"
TACHE_WINDOWS = "GoldenBrainZero"

# Types que le système exécute à l'ouverture, en plus de `Cerveau.EXECUTABLES`.
_EXECUTABLES_WINDOWS = tuple(
    ".com .scr .pif .cpl .msi .msp .mst .msix .appx .appinstaller .application .appref-ms .gadget .hta .inf .reg .scf "
    ".lnk .vb .vbs .vbe .js .jse .mjs .ws .wsf .wsh .wsc .sct .ps1 .psm1 .ps1xml .psc1 .msc .chm .hlp .diagcab .pyw .pyz "
    ".pyzw .xll .wll .library-ms .search-ms .searchconnector-ms .settingcontent-ms .website .rdp .iso .img .vhd .vhdx".split())
_EXECUTABLES_MACOS = (".app", ".command", ".tool", ".terminal", ".workflow", ".action", ".scpt", ".scptd", ".applescript",
                      ".pkg", ".mpkg", ".dmg", ".prefpane", ".inetloc", ".fileloc", ".webloc")
_RESERVES = re.compile(r"(?i)(?:con|prn|aux|nul|com\d|lpt\d)")


def executables() -> tuple[str, ...]:
    return _EXECUTABLES_WINDOWS if WINDOWS else _EXECUTABLES_MACOS if MACOS else ()


# --- Chemins ---------------------------------------------------------------

def barres(chemin: str) -> str:
    """Les identifiants de l'application s'écrivent avec « / ». Sous Linux, « \\ » est un caractère ordinaire."""
    return chemin.replace("\\", "/") if WINDOWS else chemin


def relatif(p, base) -> str:
    return barres(os.path.relpath(p, base))


def normaliser(chemin: str) -> str:
    return barres(os.path.normpath(chemin))


def recu(rel: str) -> str | None:
    """Chemin relatif reçu de l'extérieur ; None s'il nomme un lecteur ou un flux NTFS (`cle.pem::$DATA`)."""
    rel = barres(rel)
    return None if WINDOWS and ":" in rel else rel


def partage_reseau(p) -> bool:
    """Regarder un chemin `\\\\serveur\\partage` ouvre une session sur ce serveur : jamais sur la foi d'un texte."""
    return WINDOWS and barres(str(p)).startswith("//")


def nom_admis(nom: str) -> str:
    """Windows réserve quelques noms à ses périphériques (AUX, CON…), même suivis d'une extension."""
    base, point, suite = nom.partition(".")
    return f"{base}-1{point}{suite}" if WINDOWS and _RESERVES.fullmatch(base) else nom


# --- Fichiers tenus par un autre programme ----------------------------------

def _insister(geste):
    """Windows refuse de remplacer ou de renommer un fichier ouvert ailleurs, souvent pour un instant."""
    for attente in (0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8) if WINDOWS else ():
        try:
            return geste()
        except PermissionError:
            time.sleep(attente)
    return geste()


def lire(p: Path) -> str:
    return _insister(lambda: p.read_text("utf-8"))


def remplacer(source: Path, cible: Path):
    _insister(lambda: os.replace(source, cible))


def ecrire_atomique(cible: Path, texte: str):
    """Le service et la commande `gb` écrivent les mêmes fichiers d'état : un nom temporaire commun ferait échouer l'un des deux."""
    tmp = cible.with_name(f"{cible.stem}-{secrets.token_hex(6)}.tmp")
    try:
        tmp.write_text(texte, "utf-8")
        remplacer(tmp, cible)
    finally:
        tmp.unlink(missing_ok=True)


def renommer(source: Path, cible: Path):
    _insister(lambda: os.rename(source, cible))


def fichier_occupe(e: BaseException) -> bool:
    """32 : partage refusé, 33 : zone verrouillée. Tout autre refus est une vraie question de droits."""
    return isinstance(e, PermissionError) and getattr(e, "winerror", None) in (32, 33)


@contextlib.contextmanager
def verrou(descripteur: int):
    """Verrou exclusif entre processus."""
    if not WINDOWS:
        import fcntl
        fcntl.flock(descripteur, fcntl.LOCK_EX)     # rendu à la fermeture du descripteur
        yield
        return
    import msvcrt
    fin = time.monotonic() + 20
    while True:
        os.lseek(descripteur, 0, os.SEEK_SET)
        try:
            msvcrt.locking(descripteur, msvcrt.LK_NBLCK, 1)     # LK_LOCK n'essaie qu'une fois par seconde
            break
        except OSError:
            if time.monotonic() > fin:
                raise
            time.sleep(0.005)
    try:
        yield
    finally:
        os.lseek(descripteur, 0, os.SEEK_SET)
        msvcrt.locking(descripteur, msvcrt.LK_UNLCK, 1)


# --- Programmes ------------------------------------------------------------

def _emplacements(nom: str) -> list[Path]:
    """Programmes que leur installation ne met pas dans le PATH."""
    if MACOS:
        return [Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")] if nom == "soffice" else []
    suite = {"soffice": "LibreOffice/program/soffice.exe", "openssl": "Git/usr/bin/openssl.exe",
             "bash": "Git/bin/bash.exe"}.get(nom)
    if not WINDOWS or not suite:
        return []
    bases = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             os.environ.get("LOCALAPPDATA") and os.path.join(os.environ["LOCALAPPDATA"], "Programs")]
    return [Path(b) / suite for b in bases if b]


def trouver(nom: str) -> str | None:
    trouve = shutil.which(nom)
    if WINDOWS and nom == "bash" and trouve and re.search(r"(?i)system32|sysnative|windowsapps", trouve):
        trouve = None           # celui de WSL : un autre système, avec d'autres chemins
    return trouve or next((str(p) for p in _emplacements(nom) if p.is_file()), None)


def _sous_lanceur(lanceur: Path) -> list[str] | None:
    """Ce que lance un `.cmd` posé par npm. cmd.exe couperait un prompt à la première ligne et l'interpréterait."""
    texte = lanceur.read_text("utf-8", errors="replace")
    m = re.search(r'"%(?:dp0%|~dp0)\\?([^"%]+)"\s+%\*', texte)
    cible = lanceur.parent / m[1].replace("\\", "/") if m else None
    if not cible or not cible.is_file():
        return None
    if cible.suffix.lower() == ".exe":
        return [str(cible)]
    m = re.search(r'(?i)SET "_prog=([\w.-]+)"', texte)
    nom = m[1] if m else "node" if cible.suffix.lower() in (".js", ".cjs", ".mjs") else ""
    voisin = lanceur.parent / f"{nom}.exe"
    programme = str(voisin) if nom and voisin.is_file() else nom and shutil.which(nom)
    return [programme, str(cible)] if programme else None


def _argv(commande):
    if isinstance(commande, str) or not (WINDOWS or MACOS):
        return commande
    programme = trouver(commande[0]) or commande[0]
    if WINDOWS and programme.lower().endswith((".cmd", ".bat")):
        direct = _sous_lanceur(Path(programme))
        if direct:
            return [*direct, *commande[1:]]
        if any(re.search(r'[%"&|<>^!\r\n]', a) for a in commande[1:]):
            raise OSError(f"{commande[0]} passe par un fichier .cmd qui déformerait ce message : installez sa version .exe")
    return [programme, *commande[1:]]


def _utf8(env: dict | None = None) -> dict:
    """Un programme Python écrit en cp1252 quand sa sortie est redirigée ; elle est lue ici en UTF-8."""
    return {"PYTHONUTF8": "1", **(os.environ if env is None else env)}


def run(commande, **k) -> subprocess.CompletedProcess:
    """`subprocess.run`, dont le texte est de l'UTF-8 sur tout système."""
    if k.get("text"):
        k.setdefault("encoding", "utf-8")
        k.setdefault("errors", "replace")
    if WINDOWS:
        k.update(creationflags=_SANS_FENETRE, env=_utf8(k.get("env")))
    return subprocess.run(_argv(commande), **k)


def lancer(commande, **k) -> subprocess.Popen:
    """Processus à la tête de son propre groupe : `arreter` atteint aussi ceux qu'il a lancés."""
    if WINDOWS:
        k.update(creationflags=_SANS_FENETRE | _NOUVEAU_GROUPE, env=_utf8(k.get("env")))
    else:
        k["start_new_session"] = True
    return subprocess.Popen(_argv(commande), **k)


def arreter(proc: subprocess.Popen, forcer: bool = False):
    """Arrête un processus de `lancer` et sa descendance. Windows n'a pas d'arrêt poli pour un programme sans fenêtre."""
    if not WINDOWS:
        os.killpg(proc.pid, signal.SIGKILL if forcer else signal.SIGTERM)
        return
    try:
        run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if proc.poll() is None:
        proc.kill()


def commande_shell(texte: str):
    """Commande d'une automatisation. Sous Windows : Git Bash s'il est installé, comme ailleurs, sinon cmd."""
    if not WINDOWS:
        return ["bash", "-c", texte]
    bash = trouver("bash")
    return [bash, "-c", texte] if bash else f'cmd /d /s /c "chcp 65001>nul & {texte}"'


def commandes_du_poste() -> dict:
    """Défauts de la configuration : ouvrir un fichier (vide : l'application associée), lire un secret."""
    if WINDOWS:
        return {"ouvrir": [], "secret": ["secret-lire", "{cle}"]}
    if MACOS:
        return {"ouvrir": ["open", "{chemin}"], "secret": ["security", "find-generic-password", "-s", "{cle}", "-w"]}
    return {"ouvrir": ["xdg-open", "{chemin}"], "secret": ["secret-lire", "{cle}"]}


def ouvrir_associe(cible: str):
    os.startfile(cible)


def python_du_venv(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if WINDOWS else "bin/python")


# --- La commande `gb` donnée aux agents --------------------------------------

def dossier_commande(bin_: Path) -> Path:
    return bin_ / "windows" if WINDOWS else bin_


def env_agent() -> dict:
    """Le service tourne sous pythonw.exe, muet : la commande `gb` a besoin de l'interpréteur qui écrit."""
    if not WINDOWS:
        return {}
    console = Path(sys.executable).with_name("python.exe")
    return {"GB_PYTHON": str(console if console.is_file() else sys.executable)}


def console_utf8():
    """Redirigée, la sortie d'un programme Windows est en cp1252 : « ▶ » ferait échouer la commande."""
    if WINDOWS:
        for flux in (sys.stdin, sys.stdout, sys.stderr):
            if hasattr(flux, "reconfigure"):
                flux.reconfigure(encoding="utf-8", errors="replace")


# --- Charge de la machine ----------------------------------------------------

def memoire_libre_mo() -> int | None:
    """Mémoire disponible, ou None si le système ne la dit pas."""
    try:
        if WINDOWS:
            return _memoire_windows()
        if MACOS:
            r = run(["vm_stat"], capture_output=True, text=True, timeout=5)
            page = int(re.search(r"page size of (\d+)", r.stdout)[1])
            pages = sum(int(re.search(rf"Pages {n}:\s+(\d+)", r.stdout)[1]) for n in ("free", "inactive"))
            return pages * page // 1024 ** 2
        with open("/proc/meminfo", encoding="ascii") as f:
            return next(int(l.split()[1]) // 1024 for l in f if l.startswith("MemAvailable"))
    except (OSError, StopIteration, ValueError, TypeError, subprocess.TimeoutExpired):
        return None


def _memoire_windows() -> int | None:
    import ctypes

    class Etat(ctypes.Structure):       # MEMORYSTATUSEX
        _fields_ = [("taille", ctypes.c_ulong), ("occupation", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "libre", "total_page", "libre_page", "total_virtuel",
                                              "libre_virtuel", "etendu")]
    e = Etat(taille=ctypes.sizeof(Etat))
    return e.libre // 1024 ** 2 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e)) else None


def charge() -> float | None:
    """Charge moyenne par processeur ; Windows n'en tient pas."""
    try:
        return os.getloadavg()[0] / (os.cpu_count() or 1)
    except (AttributeError, OSError):
        return None


# --- Écran -------------------------------------------------------------------

_TOAST = r"""$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime]
$x = New-Object Windows.Data.Xml.Dom.XmlDocument
$x.LoadXml($env:GB_NOTIFICATION)
$app = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
$n = New-Object Windows.UI.Notifications.ToastNotification $x
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show($n)"""


def outil_de_notification() -> str:
    return "powershell" if WINDOWS else "osascript" if MACOS else "notify-send"


def notifier(titre: str, corps: str, adresse: str) -> bool:
    """Notification native de Windows ou de macOS. Le texte vient d'une tâche : il n'entre jamais dans un script."""
    titre, corps = (re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", t) for t in (titre, corps))
    env = None
    if WINDOWS:         # « reminder » : elle reste à l'écran jusqu'au clic, qui ouvre l'adresse dans le navigateur
        lien = quoteattr(adresse)
        env = {**os.environ, "GB_NOTIFICATION":
               f'<toast scenario="reminder" activationType="protocol" launch={lien}><visual><binding template="ToastGeneric">'
               f"<text>{escape(titre)}</text><text>{escape(corps)}</text></binding></visual><actions>"
               f'<action content="Ouvrir" activationType="protocol" arguments={lien}/>'
               '<action content="Ignorer" activationType="system" arguments="dismiss"/></actions></toast>'}
        commande = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _TOAST]
    else:
        commande = ["osascript", "-e", "on run argv", "-e",
                    "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", "--", titre, corps]
    try:
        return run(commande, capture_output=True, stdin=subprocess.DEVNULL, timeout=30, env=env).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def titre_au_premier_plan() -> str:
    """Titre de la fenêtre active, sous Windows. macOS ne le donne qu'avec le droit d'observer l'écran."""
    if not WINDOWS:
        return ""
    import ctypes
    tampon = ctypes.create_unicode_buffer(512)
    ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), tampon, 512)
    return tampon.value


# --- Service -------------------------------------------------------------------

def redemarrer_service() -> bool:
    if WINDOWS:
        run(["schtasks", "/End", "/TN", TACHE_WINDOWS], capture_output=True)
        time.sleep(2)           # une tâche encore marquée « en cours » refuserait de repartir
        return run(["schtasks", "/Run", "/TN", TACHE_WINDOWS], capture_output=True).returncode == 0
    if MACOS:
        return run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{SERVICE}"], check=False).returncode == 0
    return run(["systemctl", "--user", "restart", SERVICE], check=False).returncode == 0
