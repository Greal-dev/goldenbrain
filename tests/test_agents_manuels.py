"""Sessions lancées à la main (INV-MANUELS-1..3) : détection sur un faux /proc, états, rattachement, refus d'un agent."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api
from orchestrateur.agents_manuels import Detecteur, harnais_de, session_de
from orchestrateur.moteur import Moteur

H = {"X-Orchestrateur": "1"}
BASE = "http://127.0.0.1:8399"
SERVEUR = 900


def processus(racine: Path, pid: int, argv: list[str], ppid: int = 1, etat: str = "S", ticks: int = 0,
              rss: int = 1000, tty: int = 0, premier_plan: bool = False, env: dict | None = None,
              cwd: str = "/projets/x", debut: int = 100) -> None:
    """Écrit un processus factice : stat, cmdline, environ, cwd. Le pid est chef de son groupe."""
    d = racine / str(pid)
    d.mkdir(parents=True)
    tpgid = pid if premier_plan else -1
    (d / "stat").write_text(f"{pid} (x) {etat} {ppid} {pid} {pid} {tty} {tpgid} 0 0 0 0 0 {ticks} 0 0 0 20 0 1 0 "
                            f"{debut} 0 {rss}\n", encoding="utf-8")
    (d / "cmdline").write_bytes("\0".join(argv).encode() + b"\0")
    (d / "environ").write_bytes(b"\0".join(f"{k}={v}".encode() for k, v in (env or {"HOME": "/h"}).items()))
    os.symlink(cwd, d / "cwd")


@pytest.fixture
def proc(tmp_path: Path) -> Path:
    # Le faux /proc repose sur des liens symboliques et la détection ne vaut que sous Linux (INV-MANUELS-1).
    if sys.platform != "linux":
        pytest.skip("faux /proc : Linux seul (INV-MANUELS-1)")
    r = tmp_path / "proc"
    r.mkdir()
    (r / "stat").write_text("cpu 0 0 0\nbtime 1764900000\n", encoding="utf-8")
    processus(r, SERVEUR, ["python", "serveur.py"])
    return r


class Horloge:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def detecteur(h=None):
    return Detecteur(serveur=SERVEUR, horloge=h or Horloge(), attendre=lambda s: None)


def test_detecte_une_session_claude_lancee_a_la_main(proc):
    processus(proc, 10, ["bash"])
    processus(proc, 11, ["claude", "--resume", "sessionfactice01"], ppid=10, rss=2000,
              cwd="/projets/alpha")
    [s] = detecteur().releve(proc)
    assert s["pid"] == 11 and s["harnais"] == "claude" and s["dossier"] == "/projets/alpha"
    assert s["session"] == "sessionfactice01"
    assert s["rss_o"] == 2000 * os.sysconf("SC_PAGE_SIZE")
    assert s["depuis"].startswith("2025-12-05") and "tache" not in s


def test_exclut_une_session_lancee_par_goldenbrain(proc):
    processus(proc, 20, ["claude", "-p"], env={"ORCH_TACHE": "mere"})
    processus(proc, 21, ["codex"], ppid=SERVEUR)  # enfant du serveur, même sans la variable
    assert detecteur().releve(proc) == []


def test_exclut_demon_reserve_et_serveurs_de_l_appli_chatgpt(proc):
    processus(proc, 30, ["/opt/outils/claude", "daemon", "run"])
    processus(proc, 31, ["claude", "bg-pty-host", "--bg-pty-host", "/tmp/s"])
    processus(proc, 32, ["claude", "bg-spare", "--bg-spare", "/tmp/c"], ppid=31)
    processus(proc, 33, ["/usr/lib/chatgpt/resources/codex", "-c", "x=1", "app-server"])
    processus(proc, 34, ["/usr/lib/chatgpt/resources/codex", "exec-server", "--remote", "u"])
    assert detecteur().releve(proc) == []


def test_garde_la_racine_seule_et_compte_la_memoire_de_l_arbre(proc):
    processus(proc, 40, ["node", "/usr/lib/node_modules/@openai/codex/bin/codex.js"], rss=100)
    processus(proc, 41, ["/usr/lib/node_modules/@openai/codex/vendor/codex"], ppid=40, rss=300)
    processus(proc, 42, ["node", "mcp/cli.js"], ppid=41, rss=50)
    [s] = detecteur().releve(proc)
    assert s["pid"] == 40 and s["harnais"] == "codex"
    assert s["rss_o"] == 450 * os.sysconf("SC_PAGE_SIZE")


def test_etats_occupe_en_attente_inactif(proc):
    h = Horloge()
    d = detecteur(h)
    processus(proc, 50, ["claude"], tty=34816, premier_plan=True)     # terminal au premier plan
    processus(proc, 51, ["opencode"], tty=0)                          # sans terminal
    processus(proc, 52, ["agy"], tty=34817, premier_plan=True)
    processus(proc, 53, ["sleep"], ppid=52, etat="R")                 # enfant actif
    etats = {s["pid"]: s["etat"] for s in d.releve(proc)}
    assert etats == {50: "attente", 51: "inactif", 52: "occupe"}
    # 50 consomme 1 s de processeur en 2 s : occupé sur la fenêtre
    (proc / "50" / "stat").write_text((proc / "50" / "stat").read_text(encoding="utf-8").replace(" 0 0 0 0 0 0 0 0 0 20", " 0 0 0 0 0 100 0 0 0 20"),
                                      encoding="utf-8")
    h.t += 2
    etats = {s["pid"]: s["etat"] for s in d.releve(proc)}
    assert etats[50] == "occupe" and etats[51] == "inactif"


def test_harnais_et_session_lus_dans_la_ligne_de_commande():
    assert harnais_de(["node", "/x/@anthropic-ai/claude-code/cli.js"]) == "claude"
    assert harnais_de(["node", "/x/.claude/scripts/mcp/cli.js"]) is None
    assert harnais_de(["C:\\outils\\claude.exe"]) == "claude"
    assert session_de(["codex", "resume", "sessionfactice02"]) == "sessionfactice02"
    assert session_de(["claude", "--resume=abc"]) is None  # trop court pour un identifiant


@pytest.fixture
def client(config, vault, faux, proc, monkeypatch):
    monkeypatch.setenv("ORCH_MANUELS_PROC", str(proc))
    processus(proc, 60, ["claude"], cwd="/projets/beta")
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE) as c:
        yield c


def test_api_liste_puis_rattachement_persistant(client, config):
    [s] = client.get("/api/agents-manuels", headers=H).json()["sessions"]
    assert s["pid"] == 60 and s["etat"] == "inactif" and "tache" not in s
    r = client.post("/api/agents-manuels/60/rattacher", json={"tache": "mere"}, headers=H)
    assert r.status_code == 200 and r.json()["tache"] == "mere"
    assert (config.donnees / "etat" / "sessions_manuelles.json").is_file()
    [s] = client.get("/api/agents-manuels", headers=H).json()["sessions"]
    assert s["tache"] == "mere"
    assert not any("sessions_manuelles" in p.name for p in config.vault.racine.rglob("*"))


def test_rattachement_refuse_a_un_agent(client):
    r = client.post("/api/agents-manuels/60/rattacher", json={"tache": "mere"}, headers={**H, "X-Orch-Tache": "enfant"})
    assert r.status_code == 403


def test_rattachement_d_une_session_disparue_ou_d_une_tache_inconnue(client):
    assert client.post("/api/agents-manuels/61/rattacher", json={"tache": "mere"}, headers=H).status_code == 404
    assert client.post("/api/agents-manuels/60/rattacher", json={"tache": "nulle"}, headers=H).status_code == 404


def test_un_pid_reutilise_n_herite_pas_du_rattachement(client, proc):
    client.post("/api/agents-manuels/60/rattacher", json={"tache": "mere"}, headers=H)
    stat = proc / "60" / "stat"
    stat.write_text(stat.read_text(encoding="utf-8").replace(" 100 0 1000", " 999 0 1000"), encoding="utf-8")
    [s] = client.get("/api/agents-manuels", headers=H).json()["sessions"]
    assert "tache" not in s
