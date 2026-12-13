"""Connecteurs des assistants (INV-CONN-1) : inventaire sans secret, choix par tâche, gardes des routes.

Tout le poste est factice (`ORCH_ACCUEIL_HOME`) ; les secrets sont de synthèse et ne doivent sortir nulle part.
"""

import asyncio
import hashlib
import json
import logging
import os
import stat

import pytest
from fastapi.testclient import TestClient

from conftest import PORT, Evenement, ecrire
from goldenbrain import api, api_executeurs, connecteurs, fiches
from goldenbrain.config_distant import ConfigDistant, ConfigExecuteurs
from goldenbrain.harnais import mcp_tour, opencode
from goldenbrain.harnais.claude import HarnaisClaude
from goldenbrain.harnais.codex import HarnaisCodex
from goldenbrain.harnais.opencode import HarnaisOpencode
from goldenbrain.moteur import Moteur

H = {"X-Orchestrateur": "1"}
BASE = f"http://127.0.0.1:{PORT}"
SECRETS = ("cle-FACTICE-argument-000", "env-FACTICE-valeur-111", "faux-jeton", "token=secret",
           "motdepasse-factice", "ABCdef0123456789chemin", "codex-FACTICE-222", "credentials-FACTICE-333",
           "ligne-FACTICE-444")


def _json(base, relatif, contenu):
    ecrire(base, relatif, json.dumps(contenu))


@pytest.fixture
def maison(tmp_path, monkeypatch):
    base = tmp_path / "maison"
    _json(base, ".claude.json", {"mcpServers": {
        "navigateur": {"command": "/opt/outils/npx", "args": ["@playwright/mcp", "--api-key", SECRETS[0]],
                       "env": {"CLE": SECRETS[1]}},
        "distant": {"type": "http", "headers": {"Authorization": "Bearer faux-jeton"},
                    "url": f"https://moi:{SECRETS[4]}@exemple.invalid:8443/mcp/{SECRETS[5]}?token=secret"},
        "ligne": {"command": f"outil --jeton {SECRETS[8]} " + "x" * 400},
    }, "claudeAiMcpEverConnected": ["claude.ai Agenda"]})
    _json(base, ".claude/settings.json", {"enabledPlugins": {"outil@marche": True}})
    _json(base, ".claude/.credentials.json", {"accessToken": SECRETS[7]})
    ecrire(base, ".codex/config.toml",
           f'[mcp_servers.alpha]\ncommand = "true"\n[mcp_servers.alpha.env]\nCLE = "{SECRETS[6]}"\n'
           '[mcp_servers.beta]\ncommand = "true"\n[mcp_servers."avec.point"]\ncommand = "true"\n'
           '[plugins."extension@marche"]\nenabled = false\n')
    _json(base, ".codex/plugins/cache/m/p/1/.app.json",
          {"apps": {"agenda": {}, "connector_0123456789abcdef": {}}})
    ecrire(base, ".config/opencode/opencode.json",
           '{\n // commentaire\n "mcp": {"alpha": {"type": "local", "command": ["true"], "enabled": true},\n'
           ' "beta": {"type": "remote", "url": "https://beta.invalid/mcp"},\n },\n}\n')
    _json(base, ".copilot/mcp-config.json", {"mcpServers": {"alpha": {"command": "true"}}})
    _json(base, ".gemini/config/mcp_config.json",
          {"mcpServers": {"gem": {"serverUrl": "https://gem.invalid/mcp"}}})
    monkeypatch.setenv("ORCH_ACCUEIL_HOME", str(base))
    monkeypatch.delenv("OPENCODE_CONFIG_CONTENT", raising=False)
    return base


@pytest.fixture
def moteur(config, vault, faux):
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur, maison):
    with TestClient(api.creer_app(config, moteur), base_url=BASE) as c:
        yield c


def _empreintes(base) -> dict:
    return {str(p.relative_to(base)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(base.rglob("*")) if p.is_file()}


def test_inventaire_cinq_harnais_et_zero_fuite_secret(client, maison, config, caplog):
    config.harnais["claude"] = {"commande": "assistant-absent-du-poste"}
    config.harnais["codex"] = {"mcp": "aucun"}
    avant = _empreintes(maison)
    with caplog.at_level(logging.DEBUG):
        r = client.get("/api/connecteurs")
        for assistant, nom in (("claude", "navigateur"), ("claude", "ligne"), ("claude", "claude.ai Agenda")):
            assert client.post("/api/connecteurs/tester", headers=H,
                               json={"harnais": assistant, "nom": nom}).status_code == 200
    assert r.status_code == 200
    for secret in SECRETS:
        assert secret not in r.text, secret
        assert secret not in caplog.text, secret
    inv = r.json()
    assistants = {h["nom"]: h for h in inv["harnais"]}
    assert list(assistants) == ["claude", "codex", "opencode", "copilot", "agy"]
    assert assistants["claude"]["disponible"] is False
    assert (assistants["claude"]["isolation"], assistants["claude"]["defaut"]) == ("par_tache", "aucun")
    assert assistants["codex"]["defaut"] == "aucun" and assistants["opencode"]["defaut"] == "heritage"
    assert assistants["copilot"]["isolation"] == "config_seule" and assistants["agy"]["defaut"] == "heritage"
    assert assistants["claude"]["config"] == "~/.claude.json"
    par_nom = {c["nom"]: c for c in inv["connecteurs"]}
    assert par_nom["navigateur"]["cible"] == "npx" and par_nom["navigateur"]["lourd"] is True
    assert par_nom["distant"]["cible"] == "https://exemple.invalid:8443"
    assert par_nom["ligne"]["cible"] == "outil"
    assert par_nom["gem"]["par_harnais"]["agy"]["transport"] == "http"
    assert par_nom["alpha"]["par_harnais"]["opencode"]["present"] is True
    # INV-CONN-4 : seul Claude Code a la demande d'accord ; ce que l'assistant déclare lui-même agit sans elle
    assert [assistants[a]["accord"] for a in ("claude", "codex", "opencode")] == [True, False, False]
    assert par_nom["alpha"]["par_harnais"]["opencode"]["sans_accord"] is True
    assert par_nom["alpha"]["par_harnais"]["copilot"]["choisissable"] is False
    assert par_nom["alpha"]["par_harnais"]["claude"] == {"present": False, "etat": "absent"}
    assert par_nom["avec.point"]["par_harnais"]["codex"]["choisissable"] is False
    assert par_nom["agenda"]["source"] == "editeur" and "connector_0123456789abcdef" not in par_nom
    assert par_nom["claude.ai Agenda"]["source"] == "editeur"
    assert par_nom["extension@marche"]["par_harnais"]["codex"]["etat"] == "desactive"
    assert par_nom["github-mcp-server"]["par_harnais"]["copilot"]["present"] is True
    assert _empreintes(maison) == avant


def test_configuration_illisible_ignoree_sans_citer_son_contenu(maison, caplog):
    ecrire(maison, ".claude.json", '{"mcpServers": {"x": {"env": {"CLE": "env-FACTICE-valeur-111"}}')
    with caplog.at_level(logging.WARNING):
        inv = connecteurs.inventaire(maison, None)
    assert ".claude.json" in caplog.text and "env-FACTICE" not in caplog.text
    assert not any(c["nom"] == "navigateur" for c in inv["connecteurs"])


def test_claude_selection_par_tache_et_nettoyage_tmp(maison, tmp_path, monkeypatch):
    donnees = tmp_path / "donnees"
    fm = {"connecteurs": ["navigateur", "inconnu", "claude.ai Agenda"]}
    conf = connecteurs.conf_tour("claude", {"commande": "python3", "mcp": "heritage"}, fm, maison, donnees)
    assert conf["mcp"] == "aucun" and list(conf["mcp_serveurs"]) == ["navigateur"]
    vus = {}

    async def tour(self, message, **k):
        argv = self._argv(None, False, "consigne")
        fichier = argv[argv.index("--mcp-config") + 1]
        vus["argv"], vus["fichier"] = argv, self.mcp_fichier
        vus["contenu"] = json.loads(self.mcp_fichier.read_text(encoding="utf-8"))
        vus["mode"] = stat.S_IMODE(os.stat(fichier).st_mode)
        yield Evenement("texte", texte="je lis")
        raise RuntimeError("le tour casse")

    monkeypatch.setattr(HarnaisClaude, "_tour", tour)

    async def jouer(h):
        async for _ in h.lancer("m", session=None, deriver=False, consigne="", env={}):
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(jouer(HarnaisClaude(conf)))
    assert "--strict-mcp-config" in vus["argv"] and list(vus["contenu"]["mcpServers"]) == ["navigateur"]
    assert vus["fichier"].parent == donnees / "etat"
    if os.name != "nt":
        assert vus["mode"] == 0o600
    assert not vus["fichier"].exists()  # effacé même quand le tour casse

    async def abandonner(h):
        flux = h.lancer("m", session=None, deriver=False, consigne="", env={})
        await anext(flux)
        assert vus["fichier"].exists()
        await flux.aclose()

    asyncio.run(abandonner(HarnaisClaude(conf)))
    assert not vus["fichier"].exists()


def test_claude_sans_choix_ou_au_codespace_ne_copie_aucune_definition(maison, tmp_path):
    conf = {"mcp": "aucun"}
    assert connecteurs.conf_tour("claude", conf, {}, maison, tmp_path) is conf
    distant = connecteurs.conf_tour("claude", {"distant": {"codespace": "x"}},
                                    {"connecteurs": ["navigateur"]}, maison, tmp_path)
    assert distant["mcp"] == "aucun" and "mcp_serveurs" not in distant


def test_mcp_tour_purge_les_orphelins_au_demarrage(config, moteur, maison):
    dossier = config.donnees / "etat"
    reste = mcp_tour.ecrire(dossier, {"x": {"command": "true"}})
    autre = dossier / "etat.json"
    autre.write_text("{}", encoding="utf-8")
    api.creer_app(config, moteur)
    assert not reste.exists() and autre.exists()


def test_codex_coupure_par_defaut_et_selection_sans_ecriture_config(maison):
    avant = hashlib.sha256((maison / ".codex/config.toml").read_bytes()).hexdigest()
    conf = {"mcp": "aucun"}
    coupe = connecteurs.conf_tour("codex", conf, {}, maison)["mcp_overrides"]
    assert coupe == ["-c", "mcp_servers.alpha.enabled=false", "-c", "mcp_servers.beta.enabled=false",
                     "-c", "features.apps=false"]  # `avec.point` ne se désigne pas : jamais cité
    choisi = connecteurs.conf_tour("codex", {}, {"connecteurs": ["beta"]}, maison)["mcp_overrides"]
    assert "mcp_servers.alpha.enabled=false" in choisi and "mcp_servers.beta.enabled=true" in choisi
    assert "features.apps=false" in choisi
    avec_app = connecteurs.conf_tour("codex", {}, {"connecteurs": "agenda"}, maison)["mcp_overrides"]
    assert "features.apps=false" not in avec_app
    a_la_main = connecteurs.conf_tour(
        "codex", {"mcp": "aucun", "arguments": ["-c", "mcp_servers.alpha.enabled=true"]}, {}, maison)
    assert "mcp_servers.alpha.enabled=false" not in a_la_main["mcp_overrides"]
    distant = connecteurs.conf_tour("codex", {"mcp": "aucun", "distant": {"codespace": "x"}}, {}, maison)
    assert distant["mcp_overrides"] == ["-c", "features.apps=false"]
    sans_choix: dict = {}
    assert connecteurs.conf_tour("codex", sans_choix, {}, maison) is sans_choix  # défaut inchangé
    h = HarnaisCodex({"commande": "python3", "mcp_overrides": coupe})
    for argv in (h._argv(None, False, ""), h._argv("s-1", False, "modele")):
        assert "mcp_servers.alpha.enabled=false" in argv and "features.apps=false" in argv
    assert hashlib.sha256((maison / ".codex/config.toml").read_bytes()).hexdigest() == avant


def test_opencode_injection_env_v1_et_v2(maison, monkeypatch):
    fm = {"connecteurs": ["alpha"]}
    v1 = connecteurs.conf_tour("opencode", {}, fm, maison)["opencode_mcp_env"]
    assert v1 == {"mcp": {"alpha": {"enabled": True}, "beta": {"enabled": False}}}
    _json(maison, ".config/opencode/opencode.json",
          {"mcp": {"servers": {"alpha": {"type": "local", "command": ["true"]},
                               "beta": {"type": "local", "command": ["true"], "disabled": True}}}})
    v2 = connecteurs.conf_tour("opencode", {"mcp": "aucun"}, {}, maison)["opencode_mcp_env"]
    assert v2 == {"mcp": {"servers": {"alpha": {"disabled": True}, "beta": {"disabled": True}}}}
    sans_choix: dict = {}
    assert connecteurs.conf_tour("opencode", sans_choix, {}, maison) is sans_choix

    vu = {}
    h = HarnaisOpencode({"commande": "python3", "opencode_mcp_env": v1})

    async def lignes(argv, entree, dossier, env):
        vu.update(env)
        h._p.code = 0
        return
        yield {}

    monkeypatch.setattr(h._p, "lignes", lignes)
    deja = json.dumps({"theme": "sombre", "mcp": {"beta": {"enabled": True, "timeout": 5}}})

    async def jouer():
        async for _ in h.lancer("m", session=None, deriver=False, consigne="",
                                env={opencode.VARIABLE_CONF: deja, "AUTRE": "1"}):
            pass

    asyncio.run(jouer())
    assert vu["AUTRE"] == "1"
    assert json.loads(vu[opencode.VARIABLE_CONF]) == {
        "theme": "sombre", "mcp": {"alpha": {"enabled": True}, "beta": {"enabled": False, "timeout": 5}}}


def test_retrocompatibilite_mcp_heritage(maison, tmp_path):
    fm = {"mcp": "heritage", "connecteurs": ["navigateur"]}
    for assistant in connecteurs.ASSISTANTS:
        conf = {"mcp": "heritage"}
        assert connecteurs.conf_tour(assistant, conf, fm, maison, tmp_path) is conf
    for assistant in ("copilot", "agy"):
        conf = {"mcp": "aucun"}
        assert connecteurs.conf_tour(assistant, conf, {"connecteurs": ["alpha"]}, maison) is conf
    assert "--strict-mcp-config" not in HarnaisClaude({"commande": "python3", "mcp": "heritage"})._argv(
        None, False, "")


def test_connecteurs_non_fournis_signales(maison, caplog):
    assert connecteurs.non_fournis("copilot", ["alpha"], maison) == ["alpha"]
    assert connecteurs.non_fournis("claude", ["navigateur", "claude.ai Agenda"], maison) == ["claude.ai Agenda"]
    with caplog.at_level(logging.WARNING):
        connecteurs.conf_tour("codex", {}, {"connecteurs": ["navigateur"]}, maison)
    assert "navigateur" in caplog.text


def test_api_gardes_403_agent_et_distant_et_409_occupee(client, config, vault, faux, maison):
    routes = (("get", "/api/connecteurs", None),
              ("post", "/api/connecteurs/tester", {"harnais": "claude", "nom": "navigateur"}),
              ("put", "/api/taches/mere/connecteurs", {"connecteurs": ["navigateur"]}))
    for entete in ({"X-Orch-Tache": "mere"}, {api_executeurs.ENTETE: "jeton"}):
        for methode, chemin, corps in routes:
            r = client.request(methode, chemin, json=corps, headers={**H, **entete})
            assert r.status_code == 403, (chemin, entete)
    assert "connecteurs" not in vault.tache("mere").fm
    assert client.put("/api/taches/mere/connecteurs", json={"connecteurs": []}).status_code == 403  # sans en-tête

    faux.scenario = [Evenement("session", session="s-1"), "attendre"]
    assert client.post("/api/taches/mere/messages", headers=H, json={"texte": "x"}).status_code == 202
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"]})
    assert r.status_code == 409 and r.json()["detail"]
    assert "connecteurs" not in vault.tache("mere").fm
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"], "forcer": True})
    assert r.status_code == 200 and vault.tache("mere").fm["connecteurs"] == ["navigateur"]
    assert client.get("/api/connecteurs", headers=H).json()["assistant_defaut"] == config.moteur.harnais_defaut
    client.post("/api/taches/mere/arret", headers=H)


def test_api_appareil_distant_refuse_403(config, vault, faux, maison):
    from test_appareils import appairer, ECOUTE
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux})))
    assert tel.get("/api/connecteurs").status_code == 403
    assert tel.post("/api/connecteurs/tester", headers=H,
                    json={"harnais": "claude", "nom": "navigateur"}).status_code == 403
    assert tel.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": []}).status_code == 403


def test_api_choix_ecrit_puis_retire(client, vault):
    r = client.put("/api/taches/mere/connecteurs", headers=H,
                   json={"connecteurs": ["navigateur", " navigateur ", "outil@marche", ""]})
    assert r.status_code == 200 and r.json()["connecteurs"] == ["navigateur", "outil@marche"]
    assert vault.tache("mere").fm["connecteurs"] == ["navigateur", "outil@marche"]
    assert client.get("/api/taches/mere").json()["connecteurs"] == ["navigateur", "outil@marche"]
    assert client.put("/api/taches/mere/connecteurs", headers=H,
                      json={"connecteurs": []}).json()["connecteurs"] == []
    assert "connecteurs" not in vault.tache("mere").fm
    for mauvais in (["a\nstatut: fait"], ["x" * 201], ["n"] * 51):
        assert client.put("/api/taches/mere/connecteurs", headers=H,
                          json={"connecteurs": mauvais}).status_code == 400, mauvais[:1]
    assert client.put("/api/taches/inconnue/connecteurs", headers=H,
                      json={"connecteurs": []}).status_code == 404


@pytest.mark.parametrize("fin", ["\n", "\r\n"])
def test_ecriture_frontmatter_connecteurs_inv_vault_1(client, racine, fin):
    lignes = ["---", "type: tache", "# commentaire de l'utilisateur", "statut: a-faire",
              "cle_inconnue:   'valeur  espacée'   # note", "liste:", "  - un", "tags: []", "---", "",
              "# Fiche", "", "Corps intact.", ""]
    fichier = racine / "_meta/taches/octets.md"
    fichier.write_bytes(fin.join(lignes).encode("utf-8"))
    assert client.put("/api/taches/octets/connecteurs", headers=H,
                      json={"connecteurs": ["navigateur", "a: b, c"]}).status_code == 200
    apres = fiches.write_synthesis(fichier.read_bytes().decode("utf-8"), [])  # hors bloc N1 géré
    ajoutees = [ligne for ligne in apres.split(fin) if ligne.startswith(("connecteurs:", "updated:"))]
    assert len(ajoutees) == 2
    assert fin.join(ligne for ligne in apres.split(fin) if ligne not in ajoutees) == fin.join(lignes)
    assert client.get("/api/taches/octets").json()["connecteurs"] == ["navigateur", "a: b, c"]
    assert client.put("/api/taches/octets/connecteurs", headers=H, json={"connecteurs": []}).status_code == 200
    apres = fiches.write_synthesis(fichier.read_bytes().decode("utf-8"), [])  # hors bloc N1 géré
    assert "connecteurs:" not in apres
    assert fin.join(ligne for ligne in apres.split(fin) if not ligne.startswith("updated:")) == fin.join(lignes)


def test_sonde_tester_stdio_et_refus_inconnu_404(client, maison, monkeypatch):
    _json(maison, ".claude.json", {"mcpServers": {
        "present": {"command": "python3", "args": ["-c", "raise SystemExit(1)"]},
        "absent": {"command": "programme-qui-n-existe-pas"},
        "muet": {"url": "http://127.0.0.1:9/mcp"}}})

    def tester(assistant, nom):
        return client.post("/api/connecteurs/tester", headers=H, json={"harnais": assistant, "nom": nom})

    r = tester("claude", "present")
    assert r.status_code == 200 and r.json()["ok"] is True and set(r.json()) == {"ok", "detail", "duree_ms"}
    assert "python3" in r.json()["detail"]
    assert tester("claude", "absent").json()["ok"] is False
    assert tester("claude", "muet").json()["ok"] is False
    for assistant, nom in (("claude", "inconnu"), ("codex", "present"), ("inconnu", "present")):
        assert tester(assistant, nom).status_code == 404, (assistant, nom)


@pytest.mark.parametrize("liste", [
    ["connecteurs:", "- alpha", "# commentaire au milieu", "- beta"],
    ["connecteurs:", "- alpha", "", "- beta"],
    ["connecteurs: [", "  alpha,", "]"],
    ["tags:", "- t", "connecteurs:", "- alpha", "# note", "- beta"],
])
def test_liste_manuscrite_coupee_n_abime_pas_la_fiche(client, racine, liste):
    fichier = racine / "_meta/taches/octets.md"
    avant = "\n".join(["---", "type: tache", "statut: a-faire", *liste, "---", "", "# Fiche", ""]).encode("utf-8")
    fichier.write_bytes(avant)
    for choix in (["gamma"], []):
        r = client.put("/api/taches/octets/connecteurs", headers=H, json={"connecteurs": choix})
        assert r.status_code == 400, r.json()
    assert fichier.read_bytes() == avant


def test_seules_les_chaines_imprimables_sont_des_noms():
    fm = {"connecteurs": [None, True, 3, {"a": "b"}, "", "  ", "faux\nWARNING forgé", " alpha ", "alpha"]}
    assert connecteurs.demandes(fm) == ["alpha"]


def test_fichier_de_tour_ecrit_a_moitie_efface(tmp_path):
    with pytest.raises(TypeError):
        mcp_tour.ecrire(tmp_path, {"alpha": {"env": {"CLE": SECRETS[1]}, "objet": object()}})
    assert not list(tmp_path.glob(f"{mcp_tour.PREFIXE}*"))
    (tmp_path / f"{mcp_tour.PREFIXE}dossier.json").mkdir()
    mcp_tour.purger(tmp_path)  # un effacement refusé n'empêche pas le démarrage


def test_opencode_trois_fichiers_globaux_fusionnes(maison):
    _json(maison, ".config/opencode/config.json", {"mcp": {"ancien": {"type": "local", "command": ["true"]}}})
    ecrire(maison, ".config/opencode/opencode.jsonc",
           '{ "mcp": {"recent": {"type": "local", "command": ["true"]}, } } // note')
    conf = connecteurs.conf_tour("opencode", {}, {"connecteurs": ["alpha"]}, maison)
    assert conf["opencode_mcp_env"]["mcp"] == {n: {"enabled": n == "alpha"} for n in ("ancien", "alpha", "beta", "recent")}
