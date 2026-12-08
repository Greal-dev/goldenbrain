"""Synchronisation de configuration côté API et exécuteur (INV-SYNCCFG-1, INV-SYNCCFG-2) : chaque état d'accès
(dépôt nu local, faux `git`, faux `gh` et faux gestionnaire d'identifiants par PATH), jeton jamais réécrit ni
renvoyé, refus à un agent, branchement et réglage persistés, exécuteur distant (git présent ou absent)."""

import asyncio
import logging
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import PORT, ecrire
from goldenbrain import api, config_cles, executeur, synchro_config
from goldenbrain.config_synchro import ConfigSynchro
from goldenbrain.moteur import Moteur

H = {"X-Orchestrateur": "1"}
R = "/api/consignes/synchro"
JETON = "github_pat_" + "Zx9" * 10  # construit : aucun motif de jeton en clair dans le dépôt (INV-PUB-1)
PRIVE = "https://exemple.invalid/prive.git"


def script(dossier: Path, nom: str, corps: str) -> None:
    p = dossier / nom
    p.write_text("#!/bin/sh\n" + corps, encoding="utf-8")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


@pytest.fixture
def poste(tmp_path, monkeypatch):
    """PATH : faux `git` (dépôt privé sans connexion), faux `gh`, faux gestionnaire d'identifiants ; git isolé."""
    if os.name == "nt":
        pytest.skip("scripts shell")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    vrai = shutil.which("git")
    script(bin_, "git", f'for a in "$@"; do [ "$a" = "{PRIVE}" ] && {{ echo "fatal: could not read Username: '
                        f'terminal prompts disabled" >&2; exit 128; }}; done\nexec "{vrai}" "$@"\n')
    script(bin_, "gh", f'if [ "$1 $2" = "auth setup-git" ]; then touch "{tmp_path}/setup-git"; exit 0; fi\n'
                       'echo "! First copy your one-time code: ABCD-1234"\n'
                       'echo "Press Enter to open github.com in your browser..."\nread x\nexit 0\n')
    script(bin_, "git-credential-faux", f'cat > "{tmp_path}/coffre/recu"\n')
    (tmp_path / "coffre").mkdir()
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    cfg = tmp_path / "gitconfig"
    cfg.write_text("[user]\n\tname = Essai\n\temail = essai@example.org\n[init]\n\tdefaultBranch = main\n",
                   encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    maison = tmp_path / "maison"
    ecrire(maison, ".claude/CLAUDE.md", "# Global\n")
    ecrire(maison, ".claude/rules/style.md", "Style.\n")
    monkeypatch.setenv("ORCH_ACCUEIL_HOME", str(maison))
    return tmp_path


@pytest.fixture
def client(config, vault, faux, poste):
    config.chemin = config.donnees / "config.toml"
    config.chemin.parent.mkdir(parents=True, exist_ok=True)
    config.chemin.write_text("[serveur]\nport = 8300\n", encoding="utf-8")
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as c:
        yield c
    synchro_config.installer(None)


def nu(tmp_path, nom="distant.git", plein=False):
    d = tmp_path / nom
    subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(d)], check=True)
    if plein:
        w = tmp_path / f"{nom}-w"
        subprocess.run(["git", "clone", "--quiet", str(d), str(w)], check=True, capture_output=True)
        ecrire(w, "x.md", "x\n")
        for a in (["add", "."], ["commit", "--quiet", "-m", "x"], ["push", "--quiet", "origin", "HEAD:main"]):
            subprocess.run(["git", "-C", str(w), *a], check=True)
    return d


def test_chaque_etat_d_acces(client, poste):
    acces = lambda depot: client.post(f"{R}/acces", headers=H, json={"depot": depot}).json()["acces"]  # noqa: E731
    assert acces(str(nu(poste))) == "vide"
    assert acces(str(nu(poste, "plein.git", plein=True))) == "accessible"
    assert acces(str(poste / "absent.git")) == "introuvable"
    assert acces(PRIVE) == "connexion_requise"
    assert client.post(f"{R}/acces", headers=H, json={"depot": "--upload-pack=x"}).status_code == 400


def test_refuse_a_un_agent_le_jeton_et_les_conflits(client):
    for methode, chemin, corps in (("post", f"{R}/jeton", {"depot": PRIVE, "jeton": JETON}),
                                   ("post", f"{R}/connexion-gh", None), ("get", f"{R}/conflit", None),
                                   ("post", f"{R}/revenir", {})):
        r = getattr(client, methode)(chemin, headers={**H, "X-Orch-Tache": "t"}, **({"json": corps} if corps else {}))
        assert r.status_code == 403 and JETON not in r.text


def test_agent_local_branche_et_synchronise(client, poste):
    # INV-SYNCCFG-3 : un agent local lit l'état, vérifie l'accès, branche ; un exécuteur distant, non.
    agent = {**H, "X-Orch-Tache": "t"}
    assert client.get(R, headers=agent).status_code == 200
    assert client.post(f"{R}/acces", headers=agent, json={"depot": str(nu(poste))}).json()["acces"] == "vide"
    assert client.post(f"{R}/brancher", headers={**agent, "X-Orch-Jeton": "j"},
                       json={"depot": PRIVE}).status_code == 403


def test_agent_ne_change_pas_l_adresse_enregistree(client, poste):
    # INV-SYNCCFG-3 : premier branchement libre, puis la même adresse seulement.
    agent = {**H, "X-Orch-Tache": "t"}
    depot = str(nu(poste))
    assert client.post(f"{R}/brancher", headers=agent, json={"depot": depot}).status_code == 200
    assert client.post(f"{R}/debrancher", headers=agent).status_code == 200
    assert client.post(f"{R}/brancher", headers=agent, json={"depot": PRIVE}).status_code == 403
    assert client.post(f"{R}/brancher", headers=agent, json={"depot": depot}).status_code == 200
    assert client.post(f"{R}/debrancher", headers=H).status_code == 200
    assert client.post(f"{R}/brancher", headers=H, json={"depot": str(nu(poste, "autre.git"))}).status_code == 200


def test_connexion_github_par_gh(client, poste):
    r = client.post(f"{R}/connexion-gh", headers=H).json()
    assert r["code"] == "ABCD-1234"
    fin = time.monotonic() + 10
    while client.get(f"{R}/connexion-gh", headers=H).json()["etape"] != "fait" and time.monotonic() < fin:
        time.sleep(0.05)
    assert (poste / "setup-git").exists()


def test_jeton_remis_au_gestionnaire_jamais_ecrit_ni_renvoye(client, poste, config, caplog, monkeypatch):
    caplog.set_level(logging.DEBUG)
    r = client.post(f"{R}/jeton", headers=H, json={"depot": PRIVE, "jeton": JETON})
    assert r.status_code == 409 and JETON not in r.text  # aucun gestionnaire configuré : refus clair
    subprocess.run(["git", "config", "--global", "credential.helper", "store"], check=True)
    r = client.post(f"{R}/jeton", headers=H, json={"depot": PRIVE, "jeton": JETON})
    assert r.status_code == 409 and JETON not in r.text  # stockage en clair : refus aussi
    subprocess.run(["git", "config", "--global", "credential.helper", "faux"], check=True)
    r = client.post(f"{R}/jeton", headers=H, json={"depot": PRIVE, "jeton": JETON})
    assert r.status_code == 200 and JETON not in r.text
    assert f"password={JETON}" in (poste / "coffre" / "recu").read_text(encoding="utf-8")
    r = client.post(f"{R}/jeton", headers=H, json={"depot": PRIVE, "jeton": JETON + "\n"})
    assert r.status_code == 409 and JETON not in r.text
    assert JETON not in caplog.text
    for f in poste.rglob("*"):
        if f.is_file() and f != poste / "coffre" / "recu":
            assert JETON.encode() not in f.read_bytes(), f


def test_brancher_par_l_api_persiste_le_reglage(client, poste, config):
    depot = str(nu(poste))
    r = client.post(f"{R}/brancher", headers=H, json={"depot": depot})
    assert r.status_code == 200 and r.json()["etat"] == "a_jour" and r.json()["branche"]
    ecrit = config_cles.lire(config.chemin)  # section neuve écrite en anglais (INV-CONFIG-1)
    assert ecrit["synchro_config"]["actif"] is True and ecrit["synchro_config"]["depot"] == depot
    regle = poste / "maison" / ".claude" / "rules" / "style.md"
    v = client.get(f"{R}/versions", headers=H, params={"chemin": str(regle)}).json()
    assert v["chemin"] == "claude/rules/style.md" and len(v["versions"]) == 1
    inv = client.get("/api/consignes", headers=H).json()
    assert any(a["id"] == "synchro" for a in inv["assistants"])  # consignes communes éditables à l'écran
    assert client.get(f"{R}/conflit", headers=H, params={"chemin": "x"}).status_code == 404
    r = client.post(f"{R}/debrancher", headers=H).json()
    assert r["etat"] == "a_brancher" or r["etat"] == "desactive"
    assert config_cles.lire(config.chemin)["synchro_config"]["actif"] is False


def test_executeur_suit_la_synchro_du_chef(poste, monkeypatch):
    depot = nu(poste)
    monkeypatch.setattr(executeur, "SYNCHRO", poste / "exe")
    (poste / "exe").mkdir()
    (poste / "exe" / "brancher").write_text("1\n", encoding="utf-8")

    async def http(methode, chemin, corps=None, delai=40):
        return 200, {"intervalle": 10, "synchro_config": {"depot": str(depot)}}
    e = executeur.Executeur("http://127.0.0.1:1", "j", poste / "depots", 1, http=http, disponibles=[])
    asyncio.run(e.annoncer())
    asyncio.run(e.synchroniser_config())
    assert e.synchro_etat["etat"] == "a_jour"
    assert (poste / "maison" / ".claude" / "rules").is_symlink()
    monkeypatch.setattr(executeur.shutil, "which", lambda _: None)
    e.synchro_a = 0.0
    asyncio.run(e.synchroniser_config())
    assert e.synchro_etat == {"etat": "sans_git"}  # signalé au chef par l'annonce suivante


def test_chef_transmet_le_depot_et_garde_l_etat_de_l_executeur(config, vault, faux):
    config.synchro_config = ConfigSynchro(depot="https://example.org/config.git", actif=True)
    m = Moteur(config, vault, {"faux": faux})
    r = m.executeurs.annoncer("pc2", {"harnais": [], "synchro": {"etat": "sans_git"}})
    assert r["synchro_config"] == {"depot": "https://example.org/config.git"}
    assert next(x for x in m.executeurs.public() if x["nom"] == "pc2")["synchro"] == {"etat": "sans_git"}
