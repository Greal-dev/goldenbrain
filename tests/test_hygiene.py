"""Hygiène mémoire des agents (INV-HYGIENE-1..5) : dossier temporaire par tâche, purge, garde de /tmp,
corbeille, orphelins, route et commande. Faux /tmp et faux /proc sous tmp_path, arrêt simulé : jamais le
vrai /tmp ni un vrai processus."""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, cli, hygiene
from orchestrateur.harnais import processus
from orchestrateur.moteur import Moteur

H = {"X-Orchestrateur": "1"}
HEURE = 3600.0
pytestmark = pytest.mark.skipif(not hasattr(os, "getuid"), reason="propriétaire des fichiers : POSIX")


class Incidents:
    def __init__(self):
        self.notes = []

    def noter(self, *a):
        self.notes.append(a)


def faux_moteur(config, vault, tours=()):
    return SimpleNamespace(config=config, vault=vault, tours=dict.fromkeys(tours), incidents=Incidents())


def statvfs_a(pct: float):
    return lambda _c: SimpleNamespace(f_blocks=1000, f_frsize=4096, f_bfree=int(1000 * (100 - pct) / 100))


def faux_proc(base: Path, fichiers=(), swap=(1000, 1000), tmp: Path | None = None, genre="tmpfs") -> Path:
    proc = base / "proc"
    proc.mkdir(parents=True, exist_ok=True)
    (proc / "meminfo").write_text(f"SwapTotal: {swap[0]} kB\nSwapFree: {swap[1]} kB\n", encoding="utf-8")
    point = str(tmp).replace(" ", "\\040")  # comme le vrai /proc/mounts : un chemin à espaces y est échappé
    (proc / "mounts").write_text(f"/dev/sda1 / ext4 rw 0 0\n{genre} {point} {genre} rw 0 0\n", encoding="utf-8")
    for pid, cible in fichiers:
        (proc / str(pid) / "fd").mkdir(parents=True, exist_ok=True)
        os.symlink(cible, proc / str(pid) / "fd" / "3")
    return proc


def hyg(config, vault, tmp_path, tours=(), decalage_h=0.0, **k):
    if "proc" not in k:  # setdefault évaluerait faux_proc et réécrirait celui du test
        k["proc"] = faux_proc(tmp_path, tmp=tmp_path / "tmp")
    return hygiene.Hygiene(faux_moteur(config, vault, tours), tmp=tmp_path / "tmp", linux=True,
                           horloge=lambda: time.time() + decalage_h * HEURE, **k)


# --- INV-HYGIENE-1 : TMPDIR posé au lancement ------------------------------------------------
def test_tmpdir_pose_au_lancement_dans_le_dossier_de_la_tache(tmp_path, monkeypatch):
    racine = tmp_path / "donnees" / "tmp"
    assert hygiene.env_tache({"ORCH_TACHE": "t1"}) == {}  # serveur non démarré : rien d'injecté
    monkeypatch.setattr(hygiene, "RACINE", racine)
    assert hygiene.env_tache({}) == {}  # hors tâche : rien
    env = processus.environnement({"ORCH_TACHE": "a/b"})
    attendu = str(racine / "a%2Fb")
    assert env["TMPDIR"] == env["TMP"] == env["TEMP"] == attendu and Path(attendu).is_dir()

    async def lancer():
        p = processus.Processus()
        code = "import json, os, tempfile; print(json.dumps({'t': tempfile.gettempdir()}))"
        return [x async for x in p.lignes([sys.executable, "-c", code], "", str(tmp_path), {"ORCH_TACHE": "t1"})]
    assert asyncio.run(lancer()) == [{"t": str(racine / "t1")}]


def test_demarrer_pose_et_fermer_retire_la_racine(config, vault, tmp_path):
    h = hyg(config, vault, tmp_path)
    h.demarrer()
    assert hygiene.RACINE == config.donnees / "tmp"
    h.fermer()
    assert hygiene.RACINE is None


# --- INV-HYGIENE-2 : purge des dossiers de tâches --------------------------------------------
def _dossier(config, ident):
    d = config.donnees / "tmp" / ident
    (d / "clone").mkdir(parents=True)
    (d / "clone" / "gros").write_bytes(b"x" * 100)
    return d


def test_purge_tache_fermee_apres_delai_et_ouverte_apres_inactivite(config, vault, tmp_path):
    fermee, ouverte = _dossier(config, "fermee"), _dossier(config, "mere")
    assert hyg(config, vault, tmp_path, decalage_h=23).purger() == (0, 0)
    assert hyg(config, vault, tmp_path, decalage_h=25).purger()[0] == 1
    assert not fermee.exists() and ouverte.exists()  # ouverte : 72 h d'inactivité exigées
    assert hyg(config, vault, tmp_path, decalage_h=73).purger()[0] == 1 and not ouverte.exists()


def test_purge_jamais_pendant_un_tour(config, vault, tmp_path):
    d = _dossier(config, "fermee")
    assert hyg(config, vault, tmp_path, tours=["fermee"], decalage_h=100).purger() == (0, 0)
    assert d.exists()


def test_purge_epargne_un_dossier_ouvert_par_un_programme(config, vault, tmp_path):
    d = _dossier(config, "fermee")
    proc = faux_proc(tmp_path, fichiers=[(55, str(d / "clone" / "gros"))], tmp=tmp_path / "tmp")
    assert hyg(config, vault, tmp_path, decalage_h=100, proc=proc).purger() == (0, 0) and d.exists()


def test_purge_jamais_hors_du_dossier_temporaire(config, vault, tmp_path):
    dehors = tmp_path / "precieux"
    (dehors / "a").mkdir(parents=True)
    (config.donnees / "tmp").mkdir(parents=True)
    os.symlink(dehors, config.donnees / "tmp" / "fermee")
    hyg(config, vault, tmp_path, decalage_h=1000).purger()
    assert (dehors / "a").is_dir()


# --- INV-HYGIENE-3 : garde de /tmp -----------------------------------------------------------
@pytest.fixture
def faux_tmp(tmp_path):
    tmp = tmp_path / "tmp"
    for nom in ("vieux", "ouvert", ".X11-unix", "ssh-abc", f"claude-{os.getuid()}", "recent"):
        (tmp / nom).mkdir(parents=True)
        (tmp / nom / "f").write_bytes(b"y" * 10)
    (tmp / "tmp.fichier").write_bytes(b"z" * 5)
    futur = time.time() + 20 * HEURE
    os.utime(tmp / "recent" / "f", (futur, futur))
    precieux = tmp_path / "precieux"
    precieux.mkdir()
    os.symlink(precieux, tmp / "lien")
    os.mkfifo(tmp / "tube")
    return tmp


def test_garde_sous_le_seuil_ne_deplace_rien(config, vault, tmp_path, faux_tmp):
    h = hyg(config, vault, tmp_path, decalage_h=13, statvfs=statvfs_a(40))
    assert h.garder() == (0, 0, "")


def test_garde_au_dela_du_seuil_deplace_les_inactifs_vers_la_corbeille(config, vault, tmp_path, faux_tmp):
    proc = faux_proc(tmp_path, fichiers=[(77, str(faux_tmp / "ouvert" / "f"))], tmp=faux_tmp)
    h = hyg(config, vault, tmp_path, decalage_h=13, statvfs=statvfs_a(60), proc=proc)
    n, octets, ou = h.garder()
    jour = config.donnees / "corbeille-tmp" / dt.date.fromtimestamp(time.time() + 13 * HEURE).isoformat()
    assert (n, ou) == (2, str(jour)) and sorted(p.name for p in jour.iterdir()) == ["tmp.fichier", "vieux"]
    assert (jour / "vieux" / "f").read_bytes() == b"y" * 10 and octets >= 15
    restants = {p.name for p in faux_tmp.iterdir()}
    assert restants == {"ouvert", ".X11-unix", "ssh-abc", f"claude-{os.getuid()}", "recent", "lien", "tube"}
    assert (tmp_path / "precieux").is_dir()  # lien jamais suivi


def test_garde_declenchee_par_l_echange_meme_sans_tmpfs(config, vault, tmp_path, faux_tmp):
    proc = faux_proc(tmp_path, swap=(1000, 100), tmp=faux_tmp, genre="ext4")
    h = hyg(config, vault, tmp_path, decalage_h=13, statvfs=statvfs_a(10), proc=proc)
    assert h.garder()[0] == 3  # vieux, ouvert (aucun processus ici), tmp.fichier


def test_garde_epargne_ce_qui_n_appartient_pas_a_l_utilisateur(config, vault, tmp_path, faux_tmp):
    h = hyg(config, vault, tmp_path, decalage_h=13, statvfs=statvfs_a(90), uid=os.getuid() + 1)
    assert h.garder()[0] == 0


def test_garde_inactive_hors_linux(config, vault, tmp_path, faux_tmp):
    h = hygiene.Hygiene(faux_moteur(config, vault), tmp=faux_tmp, linux=False, statvfs=statvfs_a(99),
                        horloge=lambda: time.time() + 100 * HEURE)
    assert h.garder(force=True) == (0, 0, "") and h.etat_tmp()["type"] == ""


def test_corbeille_videe_apres_sept_jours(config, vault, tmp_path):
    base = config.donnees / "corbeille-tmp"
    aujourdhui = dt.date.today()
    for nom in ((aujourdhui - dt.timedelta(days=8)).isoformat(), (aujourdhui - dt.timedelta(days=2)).isoformat(), "autre"):
        (base / nom / "x").mkdir(parents=True)
    assert hyg(config, vault, tmp_path).vider_corbeille() == 1
    assert sorted(p.name for p in base.iterdir()) == sorted([(aujourdhui - dt.timedelta(days=2)).isoformat(), "autre"])


def test_nettoyer_maintenant_force_et_note_un_incident(config, vault, tmp_path, faux_tmp):
    h = hyg(config, vault, tmp_path, decalage_h=13, statvfs=statvfs_a(5), arret=lambda pids: None)
    r = h.passe(force=True)
    assert r["entrees"] == 3 and h.derniere == r and "Go" in h.m.incidents.notes[0][2]


# --- INV-HYGIENE-4 : orphelins ---------------------------------------------------------------
def _processus(proc: Path, pid: int, tache: str | None, nom="chrome"):
    d = proc / str(pid)
    d.mkdir(parents=True, exist_ok=True)
    env = b"PATH=/bin\0" + (f"ORCH_TACHE={tache}\0".encode() if tache else b"")
    (d / "environ").write_bytes(env)
    (d / "comm").write_text(nom + "\n", encoding="utf-8")
    (d / "statm").write_text("1000 25 0 0 0 0 0\n", encoding="utf-8")


def test_orphelins_detectes_par_environ_arretes_si_tache_fermee(config, vault, tmp_path):
    proc = faux_proc(tmp_path, tmp=tmp_path / "tmp")
    _processus(proc, 101, "fermee")
    _processus(proc, 102, "mere", "node")
    _processus(proc, 103, "enfant")
    _processus(proc, 104, None)
    _processus(proc, os.getpid(), "fermee", "serveur")
    arrets = []
    h = hyg(config, vault, tmp_path, tours=["enfant"], proc=proc, arret=arrets.append)
    vus = {p["pid"]: p["orphelin"] for p in h.processus()}
    assert vus == {101: True, 102: True, 103: False}
    assert h.arreter_orphelins() == [101] and arrets == [[101]]


def test_vue_forme_exacte(config, vault, tmp_path):
    proc = faux_proc(tmp_path, tmp=tmp_path / "tmp")
    _processus(proc, 102, "mere", "node")
    _dossier(config, "mere")
    v = hyg(config, vault, tmp_path, proc=proc, statvfs=statvfs_a(30)).vue()
    assert set(v) == {"tmp", "echange_pct", "taches", "corbeille_o", "derniere_purge"}
    assert set(v["tmp"]) == {"type", "utilise_o", "total_o", "pct"} and v["tmp"]["type"] == "tmpfs"
    (t,) = v["taches"]
    assert set(t) == {"id", "titre", "statut", "disque_o", "rss_o", "processus"}
    assert (t["id"], t["titre"], t["statut"], t["disque_o"] >= 100) == ("mere", "Mère", "a-faire", True)
    assert t["processus"] == [{"pid": 102, "nom": "node", "rss_o": 25 * os.sysconf("SC_PAGE_SIZE"), "orphelin": True}]


# --- INV-HYGIENE-5 : route et commande -------------------------------------------------------
@pytest.fixture
def client(config, vault, faux, tmp_path):
    m = Moteur(config, vault, {"faux": faux})
    app = api.creer_app(config, m)
    m.arrets = []
    m.vigie.hygiene.arret = m.arrets.append
    return TestClient(app, base_url="http://127.0.0.1:8399"), m


def test_route_hygiene_forme(client):
    c, _ = client
    r = c.get("/api/hygiene")
    assert r.status_code == 200 and set(r.json()) == {"tmp", "echange_pct", "taches", "corbeille_o", "derniere_purge"}


def test_nettoyer_admis_a_un_agent_local(client):
    c, _ = client
    r = c.post("/api/hygiene/nettoyer", json={"inactif_h": 2}, headers={**H, "X-Orch-Tache": "mere"})
    assert r.status_code == 200 and set(r.json()) >= {"octets", "entrees", "dossiers", "corbeille", "orphelins"}


def test_fermer_refuse_a_un_agent(client):
    c, m = client
    r = c.post("/api/hygiene/fermer", json={"pid": 4242}, headers={**H, "X-Orch-Tache": "mere"})
    assert r.status_code == 403 and m.arrets == []


def test_fermer_un_processus_non_orphelin_est_refuse(client):
    c, m = client
    r = c.post("/api/hygiene/fermer", json={"pid": 4242}, headers=H)
    assert r.status_code == 400 and m.arrets == []


def test_fermer_un_orphelin_par_l_humain(client, tmp_path):
    c, m = client
    proc = faux_proc(tmp_path / "p2", tmp=tmp_path / "tmp")
    _processus(proc, 4242, "mere")
    m.vigie.hygiene.proc, m.vigie.hygiene.linux = proc, True
    r = c.post("/api/hygiene/fermer", json={"pid": 4242}, headers=H)
    assert r.status_code == 200 and m.arrets == [[4242]]


def test_commande_hygiene_lit_et_nettoie(monkeypatch, capsys):
    appels = []
    reponses = {("GET", "/hygiene"): {"tmp": {"type": "tmpfs", "utilise_o": 2 * 1024 ** 3, "total_o": 8 * 1024 ** 3,
                                              "pct": 25.0}, "echange_pct": 10.0, "corbeille_o": 0, "derniere_purge": None,
                                      "taches": [{"id": "t1", "statut": "fait", "disque_o": 0, "rss_o": 0,
                                                  "processus": [{"pid": 9, "nom": "chrome", "rss_o": 0, "orphelin": True}]}]},
                ("POST", "/hygiene/nettoyer"): {"octets": 3 * 1024 ** 3, "entrees": 4, "dossiers": 1, "orphelins": [],
                                                "corbeille": "/d/corbeille-tmp/2026-12-05"}}

    def faux(methode, chemin, corps=None):
        appels.append((methode, chemin, corps))
        return reponses[(methode, chemin)]
    monkeypatch.setattr(cli, "appeler", faux)
    assert cli.main(["hygiene"]) == 0
    sortie = capsys.readouterr().out
    assert "/tmp : tmpfs 2.0 Go / 8.0 Go (25.0 %)" in sortie and "chrome 9" in sortie
    assert cli.main(["hygiene", "nettoyer", "--inactif-h", "6"]) == 0
    assert appels[-1] == ("POST", "/hygiene/nettoyer", {"inactif_h": 6.0})
    assert "3.0 Go rendus" in capsys.readouterr().out


def test_config_hygiene_par_defaut_et_bornes():
    from orchestrateur.config_hygiene import ConfigHygiene
    c = ConfigHygiene()
    assert (c.delai_h, c.inactif_h, c.tmp_max_pct, c.tmp_inactif_h, c.corbeille_j) == (24, 72, 50, 12, 7)
    with pytest.raises(ValueError):
        ConfigHygiene(tmp_max_pct=150)
    assert json.dumps(c.__dict__)
