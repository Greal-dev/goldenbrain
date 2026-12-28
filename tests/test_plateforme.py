"""Windows et macOS : ce qui diffère, simulé d'ici quand le système réel n'est pas nécessaire."""
import http.client
import importlib.util
import os
import plistlib
import subprocess
import sys
import threading
import time
from pathlib import Path
from xml.dom import minidom

import pytest

from gb import bureau, harnais, liens, plateforme, poste
from gb.cerveau import Erreur, Interdit, slug
from gb.rangement import nom_de_dossier
from outils import GB, programme
from test_executions import GRENIER, appel, textes

RACINE = Path(__file__).resolve().parent.parent


@pytest.fixture
def windows(monkeypatch):
    monkeypatch.setattr(plateforme, "WINDOWS", True)
    monkeypatch.setattr(plateforme, "MACOS", False)


@pytest.fixture
def macos(monkeypatch):
    monkeypatch.setattr(plateforme, "WINDOWS", False)
    monkeypatch.setattr(plateforme, "MACOS", True)


@pytest.fixture
def lances(monkeypatch):
    """Ce qui serait exécuté, sans l'exécuter."""
    recus = []

    def run(commande, **k):
        recus.append((commande, k))
        return subprocess.CompletedProcess(commande, 0, "", "")
    monkeypatch.setattr(plateforme, "run", run)
    return recus


# --- Chemins ---------------------------------------------------------------

def test_antislash_accepte_en_entree_jamais_rendu(app, windows):
    assert app.cerveau.id_tache("Maison\\taches\\grenier.md") == GRENIER
    assert app.cerveau.note("Travail\\note.md")["chemin"] == "Travail/note.md"
    assert all("\\" not in i for i in app.cerveau.scanner()["taches"])


@pytest.mark.parametrize("chemin", ["..\\secret.md", "Maison\\..\\..\\secret.md", "C:\\secret.md", "C:secret.md",
                                    "Travail/note.md::$DATA", "\\\\serveur\\partage\\x.md"])
def test_aucun_chemin_windows_ne_sort_du_cerveau(app, windows, chemin):
    with pytest.raises(Erreur):
        app.cerveau.note(chemin)
    if ":" in chemin:
        with pytest.raises(Interdit):
            app.cerveau.resoudre(chemin)


def test_interface_ne_sert_que_son_dossier(app, serveur, windows):
    for chemin in ("/..\\..\\README.md", "/C:\\Windows\\win.ini", "/app.js::$DATA"):
        c = http.client.HTTPConnection(serveur, timeout=5)
        c.request("GET", chemin)
        assert c.getresponse().status == 404, chemin
        c.close()


def test_secret_masque_quel_que_soit_le_separateur(windows):
    assert poste.masque("Projets\\secrets\\a.txt") and poste.cache("Projets\\.ssh\\config")


def test_chemins_windows_cites_dans_une_tache(windows):
    texte = "Voir `C:\\Users\\moi\\Mes plans\\a.pdf`, ~\\Projets\\x.txt et file:///C:/Users/moi/b.txt"
    assert poste.cites(texte)[0] == "C:\\Users\\moi\\Mes plans\\a.pdf"
    assert any(c.startswith("~\\Projets\\x.txt") for c in poste.cites(texte))
    assert "C:/Users/moi/b.txt" in poste.cites(texte)
    assert "C:/Users/moi/b.txt" in liens._variantes("file:///C:/Users/moi/b.txt")


def test_un_texte_ne_fait_pas_ouvrir_de_session_sur_un_serveur(app, windows, monkeypatch):
    """Windows s'authentifie auprès de tout serveur dont on regarde un partage."""
    vrai = Path.resolve
    monkeypatch.setattr(Path, "resolve", lambda p, *a, **k: pytest.fail(str(p)) if "partage" in str(p) else vrai(p, *a, **k))
    for ref in ("//serveur/partage/a.txt", "file://serveur/partage/a.txt"):
        assert liens.resoudre(app.cerveau, [ref]) == {}


def test_noms_reserves_par_windows(windows):
    assert (slug("Aux"), slug("Auxiliaire"), nom_de_dossier("Con"), nom_de_dossier("nul.x")) \
        == ("aux-1", "auxiliaire", "Con-1", "nul-1.x")


# --- Fichiers --------------------------------------------------------------

def test_fins_de_ligne_windows_conservees(app):
    p = app.cerveau.racine / "Maison/taches/grenier.md"
    p.write_bytes(p.read_bytes().replace(b"\n", b"\r\n") + b"\r\n## Fini quand\r\n\r\n- [ ] Vide\r\n")
    avant = p.read_bytes()
    app.cerveau.cocher("grenier", "fini", 0)
    assert p.read_bytes() == avant.replace(b"- [ ] Vide", b"- [x] Vide")
    app.cerveau.registre("grenier", "Trié")
    app.cerveau.modifier_tache("grenier", {"echeance": "2027-01-01"})
    app.cerveau.ecrire_zone("grenier", "etat", "En cours\nde tri")
    fini = p.read_bytes()
    assert fini.count(b"\n") == fini.count(b"\r\n") and b"echeance: 2027-01-01\r\n" in fini
    c = app.cerveau.racine / "Maison/comptes.csv"
    c.write_bytes(b"a;b\r\n")
    app.cfg["hygiene"]["proteges"] = []
    from gb import apercu
    r = app.cerveau.ecrire_texte("Maison/comptes.csv", "cerveau", "a;b\n1;2\n", apercu.texte(c)["mtime"])
    assert c.read_bytes() == b"a;b\r\n1;2\r\n" and r["mtime"] == apercu.texte(c)["mtime"]


def test_fichier_tenu_un_instant_par_un_autre_programme(app, windows, monkeypatch, tmp_path):
    a, b, vrai, essais = tmp_path / "a", tmp_path / "b", os.replace, []
    a.write_text("neuf", "utf-8")

    def replace(x, y):
        essais.append(x)
        if len(essais) < 3:
            raise PermissionError(13, "occupé")
        vrai(x, y)
    monkeypatch.setattr(plateforme.os, "replace", replace)
    plateforme.remplacer(a, b)
    assert b.read_text("utf-8") == "neuf" and len(essais) == 3


def test_fichier_ouvert_ailleurs_se_dit_clairement(app, serveur, monkeypatch):
    def occupe(*a, **k):
        e = PermissionError(13, "occupé")
        e.winerror = 32
        raise e
    monkeypatch.setattr(app.cerveau, "note", occupe)
    code, r = appel(serveur, "GET", "note?chemin=Travail/note.md")
    assert code == 409 and "autre programme" in r["erreur"]


def test_etat_ecrit_par_plusieurs_a_la_fois(tmp_path):
    """Un nom temporaire commun faisait échouer l'un des deux auteurs, service ou commande `gb`."""
    f, echecs = tmp_path / "etat.json", []

    def ecrire(n):
        try:
            for _ in range(60):
                plateforme.ecrire_atomique(f, str(n) * 2000)
        except OSError as e:
            echecs.append(e)
    fils = [threading.Thread(target=ecrire, args=(n,)) for n in range(4)]
    for x in fils:
        x.start()
    for x in fils:
        x.join(60)
    assert not echecs and len(set(f.read_text("utf-8"))) == 1 and list(tmp_path.iterdir()) == [f]


def test_clic_suivi_meme_si_l_etat_ne_s_enregistre_pas(app, monkeypatch):
    def plein(*a):
        raise OSError(28, "disque plein")
    monkeypatch.setattr(plateforme, "ecrire_atomique", plein)
    bureau.Bureau(app)._ecrire()
    assert "disque plein" in (app.executions.dossier / "journal.log").read_text("utf-8")


def test_verrou_entre_processus(tmp_path):
    """Dix écritures de chacun des quatre processus : aucune ne se perd."""
    f, compte = tmp_path / "verrou", tmp_path / "compte"
    compte.write_text("0", "utf-8")
    code = ("import os, sys\nsys.path.insert(0, sys.argv[1])\nfrom gb import plateforme\n"
            "for _ in range(10):\n"
            "    d = os.open(sys.argv[2], os.O_RDWR | os.O_CREAT)\n"
            "    with plateforme.verrou(d):\n"
            "        n = int(open(sys.argv[3]).read())\n"
            "        with open(sys.argv[3], 'w') as h: h.write(str(n + 1))\n"
            "    os.close(d)\n")
    lot = [subprocess.Popen(programme(code, str(RACINE), str(f), str(compte))) for _ in range(4)]
    assert [p.wait(60) for p in lot] == [0] * 4 and compte.read_text("utf-8") == "40"


# --- Ouverture ---------------------------------------------------------------

@pytest.mark.parametrize("systeme, nom", [("windows", "a.ps1"), ("windows", "a.LNK"), ("windows", "a.hta"),
                                          ("macos", "a.command"), ("macos", "a.terminal")])
def test_aucun_type_execute_par_le_systeme_ne_s_ouvre(app, request, systeme, nom):
    request.getfixturevalue(systeme)
    (app.cerveau.racine / "Maison" / nom).write_text("x", "utf-8")
    with pytest.raises(Interdit):
        app.cerveau.ouvrir("Maison/" + nom)


def test_application_macos_citee_ouvre_son_dossier(app, macos, monkeypatch):
    (app.cerveau.racine / "Maison/Jeu.app").mkdir()
    ouverts = []
    monkeypatch.setattr(app.cerveau, "lancer_ouverture", ouverts.append)
    liens.ouvrir(app.cerveau, "Maison/Jeu.app")
    assert ouverts == [app.cerveau.racine / "Maison"]


def test_ouvrir_par_l_application_associee_sous_windows(app, windows, monkeypatch):
    app.cfg["cerveau"]["ouvrir"], ouverts = plateforme.commandes_du_poste()["ouvrir"], []
    monkeypatch.setattr(plateforme.os, "startfile", ouverts.append, raising=False)
    app.cerveau.ouvrir("Maison/comptes.csv")
    assert ouverts == [str(app.cerveau.racine / "Maison/comptes.csv")]


# --- Processus -----------------------------------------------------------------

def test_arret_atteint_les_processus_lances_par_l_agent(tmp_path):
    temoin, pret = tmp_path / "temoin", tmp_path / "pret"
    petit = f"import time; open({str(pret)!r}, 'w').close(); time.sleep(3); open({str(temoin)!r}, 'w').close()"
    p = plateforme.lancer(programme(f"import subprocess, sys; subprocess.run([sys.executable, '-c', {petit!r}])"))
    fin = time.monotonic() + 20
    while not pret.exists():
        assert time.monotonic() < fin
        time.sleep(0.02)
    plateforme.arreter(p)
    p.wait(20)
    time.sleep(3.5)
    assert not temoin.exists()


def poser_lanceur(d: Path, corps: str) -> Path:
    d.mkdir()
    (d / "cli.js").write_text("", "utf-8")
    (d / "node.exe").write_text("", "utf-8")
    (d / "agent.cmd").write_text(corps, "utf-8")
    return d / "agent.cmd"


def test_lanceur_npm_contourne_pour_garder_le_message_entier(windows, monkeypatch, tmp_path):
    """cmd.exe couperait le message à la première ligne et en exécuterait les « & »."""
    f = poser_lanceur(tmp_path / "npm", '@ECHO off\r\nIF EXIST "%dp0%\\node.exe" (\r\n  SET "_prog=%dp0%\\node.exe"\r\n) ELSE (\r\n'
                      '  SET "_prog=node"\r\n)\r\nendLocal & "%_prog%"  "%dp0%\\cli.js" %*\r\n')
    monkeypatch.setattr(plateforme.shutil, "which", lambda n: str(f) if n == "agent" else None)
    message = 'ligne 1\nligne 2 & calc "%PATH%"'
    assert plateforme._argv(["agent", "-p", message]) == [str(f.parent / "node.exe"), str(f.parent / "cli.js"), "-p", message]


def test_lanceur_inconnu_refuse_un_message_que_cmd_interpreterait(windows, monkeypatch, tmp_path):
    f = poser_lanceur(tmp_path / "autre", "@echo off\r\npython x.py %*\r\n")
    monkeypatch.setattr(plateforme.shutil, "which", lambda n: str(f))
    assert plateforme._argv(["agent", "-p", "simple"]) == [str(f), "-p", "simple"]
    for message in ("a & calc", "a\nb", "%PATH%", 'a "b"'):
        with pytest.raises(OSError):
            plateforme._argv(["agent", "-p", message])


def test_message_trop_long_pour_la_ligne_de_commande(app, windows):
    long = "é" * 40_000
    argv, entree = harnais.par_entree(harnais.definition("codex", app.cfg), ["codex", "exec", "--json", long, "-m", "x"])
    assert argv == ["codex", "exec", "--json", "-", "-m", "x"] and entree.read().decode("utf-8") == long
    entree.close()
    argv, entree = harnais.par_entree(harnais.definition("claude", app.cfg), ["claude", "-p", long, "--verbose"])
    assert argv == ["claude", "-p", "--verbose"]
    entree.close()
    with pytest.raises(Erreur):
        harnais.par_entree(harnais.definition("agy", app.cfg), ["agy", "-p", long])
    assert harnais.par_entree(harnais.definition("codex", app.cfg), ["codex", "exec", "court"]) == (["codex", "exec", "court"], None)


def test_message_tres_long_traite_en_entier(app):
    """40 000 caractères : plus que la ligne de commande de Windows, qui les reçoit par l'entrée standard."""
    app.cfg["harnais"]["faux"]["entree"] = ["-"]
    app.executions.message("t:grenier", "mot " * 10_000 + "CREE:fini.md", attendre=True)
    assert textes(app, "t:" + GRENIER)[-1].startswith("Fait par a.")
    assert (app.cerveau.racine / "Maison/fini.md").is_file()


def test_accents_d_un_sous_programme(tmp_path):
    assert plateforme.run(programme("print('▶ été')"), capture_output=True, text=True,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout.strip() == "▶ été"


def test_automatisation_par_le_shell_du_systeme(windows, monkeypatch):
    monkeypatch.setattr(plateforme.shutil, "which", lambda n: "C:\\Windows\\System32\\bash.exe")    # WSL
    monkeypatch.setattr(plateforme, "_emplacements", lambda n: [])
    assert plateforme.commande_shell("echo été").startswith("cmd /d /s /c")
    monkeypatch.setattr(plateforme.shutil, "which", lambda n: "C:\\Git\\bin\\bash.exe")
    assert plateforme.commande_shell("echo été") == ["C:\\Git\\bin\\bash.exe", "-c", "echo été"]


def test_commande_gb_du_systeme_ecrit_en_utf8():
    env = {**os.environ, "GB_PYTHON": sys.executable}
    r = subprocess.run([GB, "aide"], capture_output=True, env=env, timeout=60)
    assert r.returncode == 0 and "exécution" in r.stdout.decode("utf-8")


def test_agent_sous_windows_trouve_gb(app, windows):
    ex = app.executions
    env = ex._env(ex.contexte("t:grenier"), "a", {})
    dossier = Path(env["PATH"].split(os.pathsep)[0])
    assert (dossier / "gb.cmd").is_file() and (dossier / "gb").is_file() and Path(env["GB_PYTHON"]).is_file()


def test_charge_de_la_machine_lue_sur_ce_systeme():
    assert plateforme.memoire_libre_mo() > 0
    assert (plateforme.charge() is None) == plateforme.WINDOWS


def test_memoire_macos(macos, monkeypatch):
    sortie = ("Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free:   1000.\nPages active:  9.\n"
              "Pages inactive:   63000.\n")
    monkeypatch.setattr(plateforme, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, sortie, ""))
    assert plateforme.memoire_libre_mo() == 1000


def test_deux_services_ne_partagent_pas_un_port(app, serveur):
    from gb.api import creer_serveur
    with pytest.raises(OSError):
        creer_serveur(app, int(serveur.rpartition(":")[2]))


# --- Écran et service --------------------------------------------------------------

PIEGE = 'Payer "l\'eau" & <gaz> $(calc) `x`'


def test_notification_windows_sans_injection(windows, lances):
    assert plateforme.notifier(PIEGE, "Maison\x07", "http://127.0.0.1:1/#/tache/a%20b")
    commande, k = lances[0]
    assert "Payer" not in " ".join(commande)
    xml = minidom.parseString(k["env"]["GB_NOTIFICATION"].encode("utf-8"))
    assert xml.getElementsByTagName("text")[0].firstChild.data == PIEGE
    assert xml.documentElement.getAttribute("launch") == "http://127.0.0.1:1/#/tache/a%20b"


def test_notification_macos_sans_injection(macos, lances):
    assert plateforme.notifier(PIEGE, "Maison", "http://x")
    commande = lances[0][0]
    assert commande[-2:] == [PIEGE, "Maison"] and "--" in commande and not any("Payer" in a for a in commande[:-2])


@pytest.mark.parametrize("systeme, admise", [("windows", True), ("macos", True), ("macos", False)])
def test_notification_native_une_fois_puis_silence(app, request, monkeypatch, systeme, admise):
    request.getfixturevalue(systeme)
    montrees = []
    monkeypatch.setattr(plateforme, "titre_au_premier_plan", lambda: "")
    monkeypatch.setattr(bureau.Bureau, "_xdotool", lambda *a: "")
    monkeypatch.setattr(plateforme, "notifier", lambda *a: montrees.append(a) or admise)
    b = bureau.Bureau(app)
    b.passer()
    app.cerveau.modifier_tache("grenier", {"statut": "attente"})
    b.passer()
    fin = time.monotonic() + 5
    while b.ouvertes and time.monotonic() < fin:
        time.sleep(0.01)
    b.passer()
    assert len(montrees) == 1 and montrees[0][0] == "Ranger le grenier" and montrees[0][2].endswith("grenier.md")
    assert not b.ouvertes and (b.silence > time.time()) == admise


def test_sans_outil_de_notification_le_journal_le_dit(app, macos, monkeypatch):
    monkeypatch.setattr(bureau.shutil, "which", lambda n: None)
    b = bureau.Bureau(app)
    fil = threading.Thread(target=b.run)
    fil.start()
    fil.join(5)
    assert not fil.is_alive() and "osascript est absent" in (app.executions.dossier / "journal.log").read_text("utf-8")


def test_redemarrage_par_le_gestionnaire_du_systeme(windows, lances, monkeypatch):
    monkeypatch.setattr(plateforme.time, "sleep", lambda s: None)
    assert plateforme.redemarrer_service()
    assert [c[:2] for c, _ in lances] == [["schtasks", "/End"], ["schtasks", "/Run"]]
    monkeypatch.setattr(plateforme, "WINDOWS", False)
    monkeypatch.setattr(plateforme.os, "getuid", lambda: 501, raising=False)
    for macos, attendu in ((True, "launchctl"), (False, "systemctl")):
        monkeypatch.setattr(plateforme, "MACOS", macos)
        plateforme.redemarrer_service()
        assert lances[-1][0][0] == attendu


def test_installateurs_visent_le_service_que_gb_redemarre(tmp_path):
    spec = importlib.util.spec_from_file_location("macos", RACINE / "installation/macos.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    d = plistlib.loads(m.fiche("/opt/python3", "/opt/a & b:/usr/bin", tmp_path / "j.log"))
    assert d["Label"] == plateforme.SERVICE and d["ProgramArguments"][1:] == [str(RACINE / "bin/gb"), "servir"]
    assert d["EnvironmentVariables"]["PATH"] == "/opt/a & b:/usr/bin"
    ps1 = (RACINE / "installation/windows.ps1").read_bytes()
    assert ps1.startswith(b"\xef\xbb\xbf") and f"$tache = '{plateforme.TACHE_WINDOWS}'".encode() in ps1
