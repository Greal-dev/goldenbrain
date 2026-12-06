"""INV-PRUDENCE-1 (prudence des agents) et INV-DEPOT-3 (dossier de travail posé depuis l'interface)."""

import asyncio
import json
import tomllib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, depot, prudence
from orchestrateur.config_distant import ConfigDistant, ConfigExecuteurs
from orchestrateur.harnais.claude import HarnaisClaude
from orchestrateur.harnais.codex import HarnaisCodex
from orchestrateur.moteur import Moteur
from conftest import ecrire

H = {"X-Orchestrateur": "1"}
LOCAL = "http://127.0.0.1:8399"
RACINE_DEPOT = Path(__file__).resolve().parents[1]
DETECTION = prudence.bac_a_sable  # la vraie, avant que `sans_bac` ne la remplace


@pytest.fixture
def client(config, vault, faux, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text("[serveur]\nport = 8399\n", encoding="utf-8")
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=LOCAL) as c:
        yield c


@pytest.fixture(autouse=True)
def sans_bac(monkeypatch):
    """Le résultat ne dépend pas du poste de test : bac à sable absent sauf mention contraire."""
    monkeypatch.setattr(prudence, "bac_a_sable", lambda: False)


# --- arguments effectifs ---------------------------------------------------------------------------
def test_libre_ne_change_rien():
    for nom, args in prudence.LIBRE.items():
        assert prudence.appliquer("libre", nom, {"arguments": args}) == {"arguments": args}


def test_limite_remplace_les_arguments_livres_par_harnais():
    assert prudence.appliquer("limite", "claude", {"arguments": prudence.LIBRE["claude"]})["arguments"] == [
        "--permission-mode", "acceptEdits", "--permission-prompts", "none"]
    codex = prudence.appliquer("limite", "codex", {"arguments": prudence.LIBRE["codex"]})["arguments"]
    assert 'sandbox_mode="workspace-write"' in codex and "--dangerously-bypass-approvals-and-sandbox" not in codex
    assert prudence.appliquer("limite", "claude", {})["arguments"] == prudence.LIMITE["claude"]


def test_harnais_sans_mode_restreint_garde_ses_droits():
    for nom in ("copilot", "agy"):
        conf = {"arguments": prudence.LIBRE[nom]}
        assert prudence.appliquer("limite", nom, conf) == conf
    v = prudence.vue("limite", {}, ["claude", "copilot"])
    assert [(x["nom"], x["limitable"]) for x in v["harnais"]] == [("claude", True), ("copilot", False)]


def test_opencode_limite_retire_auto_et_refuse_par_defaut():
    conf = {"arguments": prudence.LIBRE["opencode"]}
    limite = prudence.appliquer("limite", "opencode", conf)
    assert limite["arguments"] == [] and conf == {"arguments": prudence.LIBRE["opencode"]}
    regles = limite["politique"]["permission"]
    assert regles["*"] == "deny" and regles["external_directory"] == "deny"
    assert not {"bash", "shell", "execute", "webfetch", "task"} & set(regles)  # tout cela retombe sur « * »
    assert regles["edit"]["*.opencode/*"] == "deny"
    assert all(a["permission"] == regles for a in limite["politique"]["agent"].values())
    assert "politique" not in prudence.appliquer("libre", "opencode", conf)
    perso = {"arguments": ["--agent", "plan"]}
    assert prudence.appliquer("limite", "opencode", perso) == perso
    assert prudence.vue("limite", {}, ["opencode"])["harnais"][0]["limitable"] is True


def test_arguments_personnalises_prioritaires():
    conf = {"arguments": ["--permission-mode", "plan"]}
    assert prudence.appliquer("limite", "claude", conf) == conf
    assert prudence.vue("limite", {"claude": conf}, ["claude"])["harnais"][0]["personnalise"] is True


def test_libre_correspond_a_config_exemple():
    """Les arguments que « limité » remplace sont exactement ceux livrés : sinon ils passeraient pour personnalisés."""
    exemple = tomllib.loads((RACINE_DEPOT / "config.exemple.toml").read_text(encoding="utf-8"))["harnais"]
    assert {n: exemple[n]["arguments"] for n in prudence.LIBRE} == prudence.LIBRE


def test_argv_reel_des_adaptateurs_en_limite():
    claude = HarnaisClaude(prudence.appliquer("limite", "claude", {"arguments": prudence.LIBRE["claude"], "distant": {}}))
    claude.distant = {"x": 1}  # pas de résolution de l'exécutable sur le poste de test
    argv = claude._argv(None, False, "")
    assert "--dangerously-skip-permissions" not in argv and argv[1:5] == prudence.LIMITE["claude"]
    codex = HarnaisCodex(prudence.appliquer("limite", "codex", {"arguments": prudence.LIBRE["codex"]}))
    codex.distant = {"x": 1}
    argv = codex._argv("s1", False, "")  # reprise : `--sandbox` y serait refusé, `-c` passe
    assert argv[:3] == ["codex", "exec", "resume"] and "--sandbox" not in argv and 'sandbox_mode="workspace-write"' in argv


def test_claude_limite_avec_bac_a_sable_permet_les_commandes_enfermees(monkeypatch):
    monkeypatch.setattr(prudence, "bac_a_sable", lambda: True)
    args = prudence.appliquer("limite", "claude", {"arguments": prudence.LIBRE["claude"]})["arguments"]
    assert args[:4] == prudence.LIMITE["claude"] and args[4] == "--settings"
    assert json.loads(args[5]) == {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True,
                                               "allowUnsandboxedCommands": False, "network": {"strictAllowlist": True}}}
    assert "--settings" not in prudence.appliquer("limite", "codex", {})["arguments"]
    assert prudence.vue("limite", {}, ["claude", "codex"])["harnais"][0]["bac"] is True


def test_claude_limite_sans_bac_a_sable_garde_les_commandes_refusees():
    assert prudence.appliquer("limite", "claude", {})["arguments"] == prudence.LIMITE["claude"]
    v = prudence.vue("limite", {}, ["claude", "codex"])["harnais"]
    assert (v[0]["bac"], v[1]["bac"]) == (False, None)


def test_arguments_personnalises_priment_sur_le_bac_a_sable(monkeypatch):
    monkeypatch.setattr(prudence, "bac_a_sable", lambda: True)
    conf = {"arguments": ["--permission-mode", "plan"]}
    assert prudence.appliquer("limite", "claude", conf) == conf


@pytest.mark.parametrize("plateforme,outils,attendu", [
    ("linux", {"bwrap", "socat"}, True), ("linux", {"bwrap"}, False), ("linux", set(), False),
    ("win32", {"bwrap", "socat"}, False), ("darwin", {"bwrap", "socat"}, False)])
def test_detection_du_bac_a_sable(monkeypatch, plateforme, outils, attendu):
    monkeypatch.setattr(prudence.sys, "platform", plateforme)
    monkeypatch.setattr(prudence.shutil, "which", lambda c: f"/usr/bin/{c}" if c in outils else None)
    assert DETECTION() is attendu


def test_niveau_inconnu_refuse_au_chargement():
    with pytest.raises(ValueError):
        prudence.ConfigPrudence("tout")


def test_tour_lance_avec_le_niveau_courant_sans_redemarrage(config, vault, faux):
    confs = []
    config.harnais = {"claude": {"arguments": prudence.LIBRE["claude"]}}
    config.moteur.harnais_defaut = "claude"
    m = Moteur(config, vault, {"claude": lambda c: (confs.append(c), faux(c))[1]})

    async def tour():
        m.soumettre("mere", "go")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)

    asyncio.run(tour())
    config.prudence = prudence.ConfigPrudence("limite")
    asyncio.run(tour())
    assert confs[0]["arguments"] == prudence.LIBRE["claude"] and confs[1]["arguments"] == prudence.LIMITE["claude"]
    assert config.harnais["claude"]["arguments"] == prudence.LIBRE["claude"]  # la config n'est pas mutée


# --- route /api/prudence ----------------------------------------------------------------------------
def test_reglage_ecrit_dans_config_et_relu(client, config):
    r = client.put("/api/prudence", json={"niveau": "limite"}, headers=H)
    assert r.status_code == 200 and r.json()["niveau"] == "limite"
    assert tomllib.loads(config.chemin.read_text(encoding="utf-8"))["prudence"]["niveau"] == "limite"
    assert config.prudence.niveau == "limite" and client.get("/api/prudence").json()["niveau"] == "limite"
    assert client.put("/api/prudence", json={"niveau": "tout"}, headers=H).status_code == 400


def test_agent_ne_relache_jamais_la_prudence(client, config):
    config.prudence = prudence.ConfigPrudence("limite")
    for tete in ({"X-Orch-Tache": "mere"}, {"X-Orch-Jeton": "x"}):
        assert client.put("/api/prudence", json={"niveau": "libre"}, headers={**H, **tete}).status_code == 403
        assert client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": "/"},
                          headers={**H, **tete}).status_code == 403
    assert config.prudence.niveau == "limite"


def test_appareil_distant_refuse(config, vault, faux):
    from test_appareils import appairer, ECOUTE
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux})))
    assert tel.get("/api/prudence").status_code == 403
    assert tel.put("/api/prudence", json={"niveau": "libre"}, headers=H).status_code == 403
    assert tel.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": ""}, headers=H).status_code == 403


# --- dossier de travail d'un projet -----------------------------------------------------------------
def test_depot_pose_par_ligne_ciblee_puis_retire(client, racine, tmp_path):
    ctx = racine / "Projets/C1-Alpha/contexte.md"
    avant = ctx.read_text(encoding="utf-8")
    d = tmp_path / "code"
    d.mkdir()
    r = client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": str(d)}, headers=H).json()
    assert r["depot"] == str(d) and r["valide"]
    apres = ctx.read_text(encoding="utf-8")
    ajout = [x for x in apres.splitlines() if x not in avant.splitlines()]
    assert len(ajout) == 1 and ajout[0].startswith("depot: ")  # INV-VAULT-1 : une ligne ajoutée, rien d'autre
    assert "".join(x for x in apres.splitlines(keepends=True) if not x.startswith("depot: ")) == avant
    assert client.get("/api/dossier-travail", params={"conteneur": "Projets/C1-Alpha"}).json()["depot"] == str(d)
    r = client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": ""}, headers=H).json()
    assert r["depot"] == "" and ctx.read_text(encoding="utf-8") == avant


def test_depot_en_tilde_admis_et_suivi_par_les_tours(racine, vault, tmp_path, monkeypatch):
    (tmp_path / "maison" / "code").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(tmp_path / "maison"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "maison"))
    assert depot.poser(vault, "Projets/C1-Alpha", "~/code") is None
    assert depot.dossier_de_travail(vault, "mere")[0] == str(tmp_path / "maison" / "code")


@pytest.mark.parametrize("chemin", ["relatif/x", "/n-existe/pas", "__fichier__"])
def test_chemins_refuses(client, tmp_path, chemin):
    if chemin == "__fichier__":
        (tmp_path / "f.txt").write_text("x", encoding="utf-8")
        chemin = str(tmp_path / "f.txt")
    r = client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": chemin}, headers=H)
    assert r.status_code == 400


def test_racine_et_dossier_personnel_exigent_confirmation(client, racine, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    ctx = racine / "Projets/C1-Alpha/contexte.md"
    avant = ctx.read_text(encoding="utf-8")
    for chemin in (Path(tmp_path).anchor, "~"):
        r = client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": chemin}, headers=H).json()
        assert r["confirmer"] and ctx.read_text(encoding="utf-8") == avant
    r = client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": "~", "confirmer": True}, headers=H)
    assert r.json()["depot"] == "~" and "confirmer" not in r.json()


def test_heritage_affiche_depuis_l_ancetre(client, racine, vault, tmp_path):
    d = tmp_path / "code"
    d.mkdir()
    ecrire(racine, "Projets/C1-Alpha/Sous/contexte.md", "---\ntype: contexte\ncasquette: C1\nnom: Sous\nparent: C1 > C1-Alpha\n---\n")
    vault.cfg.taches.append("Projets/*/*/taches/*.md")
    ecrire(racine, "Projets/C1-Alpha/Sous/taches/fille.md", "---\ntype: tache\nstatut: a-faire\n---\n\n# Fille\n")
    client.put("/api/dossier-travail", json={"conteneur": "Projets/C1-Alpha", "dossier": str(d)}, headers=H)
    v = client.get("/api/dossier-travail", params={"conteneur": "Projets/C1-Alpha/Sous"}).json()
    assert (v["depot"], v["herite"], v["herite_de"]) == ("", str(d), "Projets/C1-Alpha")


def test_conteneur_inconnu_refuse(client):
    assert client.get("/api/dossier-travail", params={"conteneur": "Projets/Nulle-Part"}).status_code == 400
