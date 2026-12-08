"""Registre des connecteurs déclarés dans GoldenBrain (INV-CONN-2) : validation, coffre, routes, traduction.

Tout le poste est factice (`ORCH_ACCUEIL_HOME`) ; le secret est une chaîne de synthèse qui ne doit
apparaître, hors de son fichier du coffre, dans aucune réponse, aucun argv, aucune configuration
générée, aucun journal ni message d'erreur.
"""

import asyncio
import json
import logging
import os
import stat
import tomllib

import pytest

from conftest import Evenement, ecrire
from orchestrateur import api, api_executeurs, connecteurs, connecteurs_registre as registre, connecteurs_traduction as traduction
from orchestrateur.config_distant import ConfigDistant, ConfigExecuteurs
from orchestrateur.harnais import mcp_tour, opencode
from orchestrateur.harnais.claude import HarnaisClaude
from orchestrateur.harnais.opencode import HarnaisOpencode
from orchestrateur.moteur import Moteur
from orchestrateur.vault import Invalide, NonTrouve
from test_connecteurs import H, client, maison, moteur  # noqa: F401  (fixtures du lot 1)

SECRET = "jeton-FACTICE-lot2a-555"
VARIABLE = "GB_MCP_MON_OUTIL_API_TOKEN"


def corps_stdio(**plus) -> dict:
    return {"nom": "mon-outil", "transport": "stdio", "commande": "python3",
            "arguments": ["-m", "serveur_factice", "--option", "a b"],
            "secrets": [{"cle": "API_TOKEN", "valeur": SECRET}], **plus}


def declarer(client, corps, methode="post", chemin="/api/connecteurs/declares"):
    apercu = client.post("/api/connecteurs/apercu", headers=H, json=corps).json()["apercu"]
    return client.request(methode, chemin, headers=H, json={**corps, "confirmation": apercu})


def entree(**plus) -> registre.Entree:
    base = {"nom": "mon-outil", "transport": "stdio", "commande": "python3", "arguments": ["-m", "x"],
            "secrets": ["API_TOKEN"]}
    return registre.valider({**base, **plus})


def partout(*racines, secret=SECRET, sauf=()) -> list[str]:
    """Fichiers (sous `racines`) qui contiennent le secret, hors dossiers `sauf`."""
    trouves = []
    for racine in racines:
        for p in racine.rglob("*"):
            if p.is_file() and not any(s in p.parents for s in sauf) and secret.encode() in p.read_bytes():
                trouves.append(str(p))
    return trouves


# --- validation ---------------------------------------------------------------------------------

@pytest.mark.parametrize("nom", ["", "-x", "--rm", "../x", "a/b", "A", "a.b", "a_b", "a b", "1a", "x" * 33,
                                 "é", "a\n"])
def test_nom_du_connecteur_n_injecte_ni_option_ni_chemin_ni_variable(nom):
    with pytest.raises(Invalide):
        entree(nom=nom)


@pytest.mark.parametrize("cle", ["", "api", "1A", "A-B", "GB_X", "ORCH_TOKEN", "LD_PRELOAD", "PATH", "HOME",
                                 "PYTHONPATH", "NODE_OPTIONS", "ANTHROPIC_API_KEY", "CODEX_HOME", "A" * 41,
                                 "BASH_ENV", "HTTPS_PROXY", "NO_PROXY", "GIT_SSH_COMMAND", "NPM_CONFIG_REGISTRY", "PS4", "RUBYOPT"])
def test_nom_de_variable_secrete_refuse_ce_qui_ecraserait_l_environnement(cle):
    with pytest.raises(Invalide):
        entree(secrets=[cle])
    with pytest.raises(Invalide):
        entree(secrets=["API_TOKEN", "API_TOKEN"])


@pytest.mark.parametrize("plus", [
    {"commande": ""}, {"commande": "-c"}, {"commande": "pg ${HOME}"}, {"commande": "pg\nrm"},
    {"arguments": ["{env:SECRET}"]}, {"arguments": ["{file:/etc/passwd}"]}, {"arguments": "pas une liste"},
    {"arguments": ["x"] * 51}, {"transport": "sse"}, {"transport": None}])
def test_valeurs_declarees_refusent_references_options_et_controles(plus):
    with pytest.raises(Invalide):
        entree(**plus)


@pytest.mark.parametrize("url,secrets,ok", [
    ("https://exemple.invalid/mcp", ["JETON"], True),
    ("http://127.0.0.1:9000/mcp", ["JETON"], True),   # boucle : le secret ne quitte pas le poste
    ("http://exemple.invalid/mcp", [], True),          # sans secret : rien à protéger
    ("http://exemple.invalid/mcp", ["JETON"], False),  # secret en clair sur le réseau
    ("https://moi:mdp@" "exemple.invalid/mcp", [], False),  # identifiants dans l'adresse
    ("ftp://exemple.invalid/mcp", [], False), ("exemple.invalid/mcp", [], False), ("https:///mcp", [], False),
    ("https://exemple.invalid/mcp ?x", [], False), ("https://exemple.invalid/${JETON}", [], False),
    ("https://exemple.invalid/{env:JETON}", [], False), ("", [], False)])
def test_adresse_http_exigee_sure(url, secrets, ok):
    corps = {"nom": "agenda", "transport": "http", "url": url, "secrets": secrets}
    if ok:
        assert registre.valider(corps).url == url
    else:
        with pytest.raises(Invalide):
            registre.valider(corps)


def test_un_message_d_erreur_ne_cite_aucune_valeur_recue():
    for corps in ({"nom": SECRET}, {"nom": "a", "transport": SECRET},
                  {"nom": "a", "transport": "stdio", "commande": SECRET + "${X}"},
                  {"nom": "a", "transport": "stdio", "commande": "x", "secrets": [SECRET]},
                  {"nom": "a", "transport": "http", "url": "http://" + SECRET + ".invalid", "secrets": ["J"]}):
        with pytest.raises(Invalide) as e:
            registre.valider(corps)
        assert SECRET not in str(e.value)


def test_apercu_montre_la_commande_en_entier_et_les_noms_de_variables():
    texte = registre.apercu(entree())
    assert texte.splitlines()[0] == "python3 -m x"
    assert "API_TOKEN" in texte and SECRET not in texte
    assert registre.apercu(entree(arguments=["--option", "a b; rm -rf x"])).splitlines()[0] == \
        "python3 --option 'a b; rm -rf x'"  # une seule chaîne d'argument ne se lit pas comme deux commandes
    assert registre.apercu(registre.valider({"nom": "a", "transport": "http", "url": "https://h.invalid/m"})) \
        == "https://h.invalid/m"


# --- registre et coffre -------------------------------------------------------------------------

def test_registre_ecrit_sans_valeur_secret_au_coffre_en_0600(tmp_path):
    e = entree(arguments=['dit "bonjour"', "a\\b", "é"])
    registre.enregistrer(tmp_path, e, {"API_TOKEN": f"  {SECRET}  "}, creation=True)
    fichier = tmp_path / "etat" / "connecteurs.toml"
    assert SECRET not in fichier.read_text(encoding="utf-8") and "API_TOKEN" in fichier.read_text(encoding="utf-8")
    assert registre.lire(tmp_path) == [e]  # aller-retour exact, guillemets, antislash et accents compris
    secret = registre.fichier_secret(tmp_path, "mon-outil", "API_TOKEN")
    assert secret == tmp_path / "etat" / "connecteurs-secrets" / "mon-outil.API_TOKEN"
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET  # sans les espaces collés
    if os.name != "nt":
        assert stat.S_IMODE(secret.stat().st_mode) == 0o600
        assert stat.S_IMODE(fichier.stat().st_mode) == 0o600
    assert registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN") == \
        {"cle": "API_TOKEN", "secret_present": True, "source": "coffre"}
    assert SECRET not in json.dumps(registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN"))


def test_creation_modification_retrait(tmp_path):
    e = entree()
    with pytest.raises(NonTrouve):
        registre.enregistrer(tmp_path, e, {}, creation=False)
    registre.enregistrer(tmp_path, e, {"API_TOKEN": SECRET}, creation=True)
    with pytest.raises(Invalide):
        registre.enregistrer(tmp_path, e, {}, creation=True)  # le nom est pris
    # cible inchangée, secret non ressaisi : la valeur du coffre est gardée
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": ""}, creation=False)
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET
    # cible changée : le jeton se ressaisit (voir test_connecteurs_cible.py)
    registre.enregistrer(tmp_path, entree(arguments=["-m", "y"]), {"API_TOKEN": SECRET}, creation=False)
    assert registre.lire(tmp_path)[0].arguments == ["-m", "y"]
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET
    # une variable que l'entrée ne déclare plus est effacée du coffre
    registre.enregistrer(tmp_path, entree(secrets=["AUTRE"]), {"AUTRE": "autre-FACTICE"}, creation=False)
    assert not registre.fichier_secret(tmp_path, "mon-outil", "API_TOKEN").exists()
    assert registre.etat_secret(tmp_path, "mon-outil", "AUTRE")["secret_present"]
    assert registre.retirer(tmp_path, "mon-outil") is True and registre.retirer(tmp_path, "mon-outil") is False
    assert registre.lire(tmp_path) == [] and not list((tmp_path / "etat" / "connecteurs-secrets").iterdir())


def test_jetons_usuels_restent_acceptes_malgre_les_noms_reserves():
    for cle in ("GITHUB_TOKEN", "API_TOKEN", "BRAVE_API_KEY", "NOTION_TOKEN", "PERPLEXITY_API_KEY"):
        assert entree(secrets=[cle]).secrets == [cle]


def test_emoji_dans_une_valeur_ne_rend_pas_le_registre_illisible(tmp_path):
    e = entree(arguments=["--titre", "rapport \U0001F600 é"])
    registre.enregistrer(tmp_path, e, {"API_TOKEN": SECRET}, creation=True)
    assert registre.lire(tmp_path, strict=True) == [e]  # une paire de substitution \ud83d\ude00 n'est pas du TOML
    registre.enregistrer(tmp_path, e, {}, creation=False)  # la relecture stricte d'avant écriture passe
    assert tomllib.loads(f"v = {traduction._toml('a \U0001F600 é')}")["v"] == "a \U0001F600 é"  # Codex lit la même chaîne


def test_deux_connecteurs_ne_partagent_jamais_la_meme_variable_gb_mcp(tmp_path):
    registre.enregistrer(tmp_path, entree(nom="a-b", secrets=["C_D"]), {"C_D": "premier-FACTICE"}, creation=True)
    with pytest.raises(Invalide):  # `a` + `B_C_D` donne aussi GB_MCP_A_B_C_D : un secret pour deux connecteurs
        registre.enregistrer(tmp_path, entree(nom="a", secrets=["B_C_D"]), {"B_C_D": "second-FACTICE"}, creation=True)
    assert [x.nom for x in registre.lire(tmp_path)] == ["a-b"]
    assert not registre.fichier_secret(tmp_path, "a", "B_C_D").exists()
    assert registre.valeur_secret(tmp_path, "a-b", "C_D") == "premier-FACTICE"
    registre.enregistrer(tmp_path, entree(nom="a-b", secrets=["C_D"], arguments=["-m", "y"]), {"C_D": "premier-FACTICE"}, creation=False)  # sa propre variable


def test_secret_orphelin_d_un_connecteur_disparu_n_est_pas_herite_par_le_meme_nom(tmp_path):
    registre.enregistrer(tmp_path, entree(nom="mon-outil-bis"), {"API_TOKEN": "voisin-FACTICE"}, creation=True)
    orphelin = registre.fichier_secret(tmp_path, "mon-outil", "API_TOKEN")
    orphelin.write_text("ancien-FACTICE", encoding="utf-8")
    registre.enregistrer(tmp_path, entree(), {}, creation=True)
    assert not orphelin.exists() and registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN")["secret_present"] is False
    assert registre.valeur_secret(tmp_path, "mon-outil-bis", "API_TOKEN") == "voisin-FACTICE"  # un nom voisin déclaré n'est jamais touché


@pytest.mark.parametrize("valeur", ["a\nb", "a\x00b", "a\tb", "x" * 8193, 5])
def test_secret_saisi_d_une_ligne_imprimable_et_borne(tmp_path, valeur):
    with pytest.raises(Invalide):
        registre.enregistrer(tmp_path, entree(), {"API_TOKEN": valeur}, creation=True)
    assert registre.lire(tmp_path) == []


def test_registre_illisible_n_est_jamais_ecrase(tmp_path):
    fichier = tmp_path / "etat" / "connecteurs.toml"
    for contenu in ("[[connecteur]\n", '[[connecteur]]\nnom = "mon-outil"\ntransport = "ftp"\n'):
        ecrire(tmp_path, "etat/connecteurs.toml", contenu)
        assert registre.lire(tmp_path) == [] or contenu.startswith('[[connecteur]]')
        with pytest.raises(Invalide):
            registre.enregistrer(tmp_path, entree(nom="autre"), {}, creation=True)
        assert fichier.read_text(encoding="utf-8") == contenu  # ce que la personne a écrit à la main reste
        with pytest.raises(Invalide):
            registre.retirer(tmp_path, "mon-outil")


def test_lecture_tolerante_ignore_une_section_invalide_sans_la_citer(tmp_path, caplog):
    ecrire(tmp_path, "etat/connecteurs.toml",
           f'[[connecteur]]\nnom = "{SECRET}"\ntransport = "stdio"\ncommande = "x"\n'
           '[[connecteur]]\nnom = "bon"\ntransport = "stdio"\ncommande = "x"\n')
    with caplog.at_level(logging.DEBUG):
        assert [e.nom for e in registre.lire(tmp_path)] == ["bon"]
    assert SECRET not in caplog.text


def test_le_chemin_du_secret_refuse_un_nom_hors_gabarit(tmp_path):
    for nom, cle in (("../x", "A"), ("x", "../A"), ("x", "a"), ("", "A")):
        with pytest.raises(Invalide):
            registre.fichier_secret(tmp_path, nom, cle)


# --- routes -------------------------------------------------------------------------------------

def test_api_declarer_confirmer_modifier_retirer_sans_fuite(client, config, maison, caplog):
    with caplog.at_level(logging.DEBUG):
        corps = corps_stdio()
        # sans la confirmation de l'aperçu, rien ne s'enregistre, et l'erreur ne cite rien
        r = client.post("/api/connecteurs/declares", headers=H, json=corps)
        assert r.status_code == 400 and SECRET not in r.text
        r = client.post("/api/connecteurs/declares", headers=H, json={**corps, "confirmation": "python3"})
        assert r.status_code == 400 and not (config.donnees / "etat" / "connecteurs.toml").exists()
        r = declarer(client, corps)
        assert r.status_code == 200, r.text
        vue = r.json()
        assert vue["pret"] and vue["secrets"] == [{"cle": "API_TOKEN", "secret_present": True, "source": "coffre"}]
        assert vue["apercu"].splitlines()[0] == "python3 -m serveur_factice --option 'a b'"
        reponses = [r.text, client.get("/api/connecteurs/declares", headers=H).text,
                    client.get("/api/connecteurs", headers=H).text,
                    client.post("/api/connecteurs/apercu", headers=H, json=corps).text]
        # modification : l'aperçu confirmé doit être celui de la nouvelle commande
        neuf = corps_stdio(arguments=["-m", "autre"])  # la commande change : le jeton se ressaisit
        r = client.put("/api/connecteurs/declares/mon-outil", headers=H,
                       json={**neuf, "confirmation": vue["apercu"]})
        assert r.status_code == 400  # l'ancien aperçu ne vaut pas pour la nouvelle commande
        r = declarer(client, neuf, "put", "/api/connecteurs/declares/mon-outil")
        assert r.status_code == 200 and r.json()["apercu"].startswith("python3 -m autre")
        reponses.append(r.text)
        assert registre.valeur_secret(config.donnees, "mon-outil", "API_TOKEN") == SECRET
        gardee = corps_stdio(arguments=["-m", "autre"], secrets=[{"cle": "API_TOKEN", "valeur": ""}])  # même cible : gardé
        assert declarer(client, gardee, "put", "/api/connecteurs/declares/mon-outil").status_code == 200
        assert registre.valeur_secret(config.donnees, "mon-outil", "API_TOKEN") == SECRET
        assert client.put("/api/connecteurs/declares/absent", headers=H,
                          json={**neuf, "nom": "absent", "confirmation": "x"}).status_code in (400, 404)
        assert client.delete("/api/connecteurs/declares/mon-outil", headers=H).status_code == 200
        assert client.delete("/api/connecteurs/declares/mon-outil", headers=H).status_code == 404
        assert client.get("/api/connecteurs/declares", headers=H).json() == {"connecteurs": []}
    assert all(SECRET not in t for t in reponses) and SECRET not in caplog.text
    assert not list((config.donnees / "etat" / "connecteurs-secrets").iterdir())  # retrait : coffre vidé
    assert partout(config.donnees, maison, config.vault.racine) == []


def test_api_corps_invalide_ne_renvoie_jamais_la_valeur_du_secret(client, config):
    mauvais = [corps_stdio(nom="../x"), corps_stdio(commande="-rf"), corps_stdio(transport="sse"),
               corps_stdio(secrets=[{"cle": "PATH", "valeur": SECRET}]),
               corps_stdio(secrets=[{"cle": "API_TOKEN", "valeur": SECRET + "\n" + SECRET}]),
               corps_stdio(secrets=[{"cle": "API_TOKEN", "valeur": SECRET * 2000}]),  # trop long : 422
               corps_stdio(secrets=[{"cle": 5, "valeur": SECRET}]), corps_stdio(secrets=SECRET)]
    for corps in mauvais:
        for chemin in ("/api/connecteurs/apercu", "/api/connecteurs/declares"):
            r = client.post(chemin, headers=H, json={**corps, "confirmation": "python3"})
            assert SECRET not in r.text, (chemin, r.text)
            if chemin.endswith("declares"):  # l'aperçu ne lit pas les valeurs : seule l'écriture les contrôle
                assert r.status_code in (400, 422), (chemin, r.text)
    assert not (config.donnees / "etat" / "connecteurs.toml").exists()


def test_api_refuse_un_nom_que_l_assistant_declare_deja(client, config):
    # `alpha` est déjà un serveur de Codex dans la maison factice : deux définitions se mêleraient
    r = declarer(client, corps_stdio(nom="alpha"))
    assert r.status_code == 400 and not (config.donnees / "etat" / "connecteurs.toml").exists()
    assert declarer(client, corps_stdio(nom="navigateur")).status_code == 400  # celui de Claude


def test_api_routes_du_registre_403_agent_executeur_distant_et_sans_en_tete(client, config, vault, faux, maison):
    registre.enregistrer(config.donnees, entree(), {"API_TOKEN": SECRET}, creation=True)
    avant = (config.donnees / "etat" / "connecteurs.toml").read_bytes()
    corps = {**corps_stdio(nom="autre"), "confirmation": "python3"}
    routes = (("get", "/api/connecteurs/declares", None),
              ("post", "/api/connecteurs/apercu", corps),
              ("post", "/api/connecteurs/declares", corps),
              ("put", "/api/connecteurs/declares/mon-outil", corps),
              ("delete", "/api/connecteurs/declares/mon-outil", None))
    for entete in ({"X-Orch-Tache": "mere"}, {api_executeurs.ENTETE: "jeton"}, {}):
        for methode, chemin, contenu in routes:
            if not entete and methode == "get":
                continue  # une lecture du navigateur de la personne n'a pas d'en-tête : c'est le cas normal
            r = client.request(methode, chemin, json=contenu, headers={**(H if entete else {}), **entete})
            assert r.status_code == 403, (methode, chemin, entete)
            assert SECRET not in r.text
    from test_appareils import appairer, ECOUTE
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux})))
    for methode, chemin, contenu in routes:
        assert tel.request(methode, chemin, json=contenu, headers=H).status_code == 403, (methode, chemin)
    assert (config.donnees / "etat" / "connecteurs.toml").read_bytes() == avant  # aucune écriture, aucun retrait
    assert registre.valeur_secret(config.donnees, "mon-outil", "API_TOKEN") == SECRET


def test_inventaire_dit_present_ou_manquant_jamais_la_valeur(client, config, maison):
    registre.enregistrer(config.donnees, entree(), {"API_TOKEN": SECRET}, creation=True)
    registre.enregistrer(config.donnees, entree(nom="sans-secret"), {}, creation=True)
    inv = client.get("/api/connecteurs", headers=H).json()
    par_nom = {c["nom"]: c for c in inv["connecteurs"]}
    pret, manque = par_nom["mon-outil"]["par_harnais"], par_nom["sans-secret"]["par_harnais"]
    for assistant in ("claude", "codex", "opencode"):
        assert pret[assistant]["etat"] == "pret" and pret[assistant]["choisissable"]
        assert manque[assistant]["etat"] == "secret_manquant" and not manque[assistant]["choisissable"]
    for assistant in ("copilot", "agy"):
        assert not pret[assistant]["present"]  # ce que GoldenBrain ne sait pas traduire n'est pas proposé
    # INV-CONN-4 : un connecteur déclaré dans GoldenBrain n'est jamais dit « sans accord »
    assert not any(pret[assistant]["sans_accord"] for assistant in ("claude", "codex", "opencode"))
    assert SECRET not in json.dumps(inv)


def test_api_choix_par_tache_d_un_connecteur_goldenbrain_puis_retrait_du_registre(client, config, vault):
    registre.enregistrer(config.donnees, entree(), {"API_TOKEN": SECRET}, creation=True)
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["mon-outil"]})
    assert r.status_code == 200 and vault.tache("mere").fm["connecteurs"] == ["mon-outil"]
    assert client.delete("/api/connecteurs/declares/mon-outil", headers=H).status_code == 200
    conf = connecteurs.conf_tour("claude", {"mcp": "aucun"}, vault.tache("mere").fm, connecteurs.maison(),
                                 config.donnees)
    assert "mcp_serveurs" not in conf or "mon-outil" not in conf["mcp_serveurs"]  # choix resté, rien ne part


# --- traduction par harnais ---------------------------------------------------------------------

@pytest.fixture
def declare(config):
    registre.enregistrer(config.donnees, entree(), {"API_TOKEN": SECRET}, creation=True)
    registre.memoriser_vus(config.donnees, "mon-outil", ["get_item"])  # sondé : un outil de lecture seul (lot 3)
    registre.enregistrer(config.donnees, registre.valider(
        {"nom": "agenda-web", "transport": "http", "url": "https://agenda.invalid/mcp", "secrets": ["JETON"]}),
        {"JETON": "jeton-FACTICE-http-666"}, creation=True)
    return config.donnees


FM = {"connecteurs": ["mon-outil", "agenda-web"]}
FM_UN = {"connecteurs": ["mon-outil"]}  # le connecteur sondé en lecture seule ; agenda-web (http) est écarté (lot 3)


def test_claude_configuration_a_references_fichier_0600_efface_et_aucun_secret_dans_argv(
        declare, maison, monkeypatch):
    conf = connecteurs.conf_tour("claude", {"commande": "python3", "mcp": "aucun"}, FM, maison, declare)
    assert json.loads(json.dumps(conf["mcp_serveurs"])) == {
        "mon-outil": {"type": "stdio", "command": "python3", "args": ["-m", "x"], "env": {"API_TOKEN": "${" + VARIABLE + "}"}},
        "agenda-web": {"type": "http", "url": "https://agenda.invalid/mcp",
                       "headers": {"Authorization": "Bearer ${GB_MCP_AGENDA_WEB_JETON}"}}}
    assert conf["mcp_secrets"] == {
        VARIABLE: str(declare / "etat" / "connecteurs-secrets" / "mon-outil.API_TOKEN"),
        "GB_MCP_AGENDA_WEB_JETON": str(declare / "etat" / "connecteurs-secrets" / "agenda-web.JETON")}
    assert "FACTICE" not in json.dumps(conf)  # des chemins vers le coffre, jamais une valeur
    vus = {}

    async def tour(self, message, **k):
        argv = self._argv(None, False, "consigne")
        vus.update(argv=argv, fichier=self.mcp_fichier, texte=self.mcp_fichier.read_text(encoding="utf-8"),
                   mode=stat.S_IMODE(os.stat(self.mcp_fichier).st_mode))
        yield Evenement("texte", texte="je lis")
        raise RuntimeError("le tour casse")

    monkeypatch.setattr(HarnaisClaude, "_tour", tour)

    async def jouer():
        async for _ in HarnaisClaude(conf).lancer("m", session=None, deriver=False, consigne="", env={}):
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(jouer())
    assert "${" + VARIABLE + "}" in vus["texte"] and "FACTICE" not in vus["texte"]
    assert "FACTICE" not in " ".join(vus["argv"]) and "--strict-mcp-config" in vus["argv"]
    if os.name != "nt":
        assert vus["mode"] == 0o600
    assert not vus["fichier"].exists()  # effacé même quand le tour casse
    fichier = declare / "etat" / "mcp-tour-orphelin.json"
    fichier.write_text("{}", encoding="utf-8")
    mcp_tour.purger(declare / "etat")
    assert not fichier.exists()  # purgé au démarrage


def test_codex_references_par_nom_de_variable_et_aucune_valeur_dans_les_arguments(declare, maison):
    conf = connecteurs.conf_tour("codex", {}, FM_UN, maison, declare)
    paires = conf["mcp_overrides"]
    assert paires.count("-c") * 2 == len(paires)
    for attendu in ('mcp_servers.mon-outil.command="python3"', 'mcp_servers.mon-outil.args=["-m", "x"]',
                    'mcp_servers.mon-outil.env_vars=["API_TOKEN"]', "mcp_servers.mon-outil.enabled=true",
                    "mcp_servers.alpha.enabled=false"):
        assert attendu in paires
    assert "FACTICE" not in json.dumps(conf)
    # `env_vars` transmet par NOM : Codex a donc aussi le secret sous son nom simple, et lui seul
    assert set(conf["mcp_secrets"]) == {VARIABLE, "API_TOKEN"}
    assert "agenda-web" not in json.dumps(conf)  # http : aucun outil sondé, donc non proposé sur Codex (lot 3)
    assert conf["mcp_secrets"]["API_TOKEN"] == conf["mcp_secrets"][VARIABLE]


def test_codex_deux_connecteurs_de_meme_variable_ne_se_melangent_pas(config, maison, caplog):
    registre.enregistrer(config.donnees, entree(), {"API_TOKEN": "premier-FACTICE"}, creation=True)
    registre.enregistrer(config.donnees, entree(nom="second"), {"API_TOKEN": "second-FACTICE"}, creation=True)
    registre.memoriser_vus(config.donnees, "mon-outil", ["get_item"])
    registre.memoriser_vus(config.donnees, "second", ["get_item"])
    with caplog.at_level(logging.WARNING):
        conf = connecteurs.conf_tour("codex", {}, {"connecteurs": ["mon-outil", "second"]}, maison, config.donnees)
    assert "mcp_servers.mon-outil.enabled=true" in conf["mcp_overrides"]
    assert "mcp_servers.second.enabled=true" not in conf["mcp_overrides"]  # écarté, jamais fourni avec la mauvaise valeur
    assert "FACTICE" not in caplog.text


def test_opencode_definitions_a_references_fusionnees_v1_et_v2(declare, maison, monkeypatch):
    conf = connecteurs.conf_tour("opencode", {}, FM_UN, maison, declare)
    assert conf["opencode_mcp_definitions"] == {
        "mon-outil": {"type": "local", "command": ["python3", "-m", "x"],
                      "environment": {"API_TOKEN": "{env:" + VARIABLE + "}"}}}
    assert "FACTICE" not in json.dumps(conf)
    for v2 in (False, True):
        h = HarnaisOpencode(conf)
        vu = {}
        monkeypatch.setattr(h, "_tete", lambda v2=v2: (["python3"], False, v2))

        async def lignes(argv, entree_, dossier, env):
            vu.update(env)
            h._p.code = 0
            return
            yield {}

        monkeypatch.setattr(h._p, "lignes", lignes)

        async def jouer():
            async for _ in h.lancer("m", session=None, deriver=False, consigne="", env={"AUTRE": "1"}):
                pass

        asyncio.run(jouer())
        contenu = json.loads(vu[opencode.VARIABLE_CONF])
        serveurs = contenu["mcp"]["servers"] if v2 else contenu["mcp"]
        assert serveurs["mon-outil"]["environment"] == {"API_TOKEN": "{env:" + VARIABLE + "}"}
        assert "FACTICE" not in vu[opencode.VARIABLE_CONF] and vu["AUTRE"] == "1"


def test_secret_absent_du_coffre_le_connecteur_n_est_pas_fourni(declare, maison, caplog):
    registre.fichier_secret(declare, "mon-outil", "API_TOKEN").unlink()
    with caplog.at_level(logging.WARNING):
        conf = connecteurs.conf_tour("claude", {"mcp": "aucun"}, {"connecteurs": ["mon-outil"]}, maison, declare)
    assert not conf.get("mcp_serveurs") and not conf.get("mcp_secrets")
    assert connecteurs.non_fournis("claude", ["mon-outil"], maison, declare) == ["mon-outil"]


def test_rien_n_est_fourni_au_codespace(declare, maison):
    for assistant in ("claude", "codex", "opencode"):
        conf = connecteurs.conf_tour(assistant, {"mcp": "aucun", "distant": {"codespace": "x"}}, FM, maison, declare)
        assert not conf.get("mcp_secrets") and "FACTICE" not in json.dumps(conf)
        assert "mon-outil" not in json.dumps(conf)


# --- le tour de bout en bout --------------------------------------------------------------------

def test_tour_factice_recoit_la_variable_et_la_configuration_n_a_pas_la_valeur(config, vault, faux, declare, maison):
    vault.modifier("mere", {"harnais": "claude", "connecteurs": ["mon-outil"]})

    async def scenario():
        m = Moteur(config, vault, {"faux": faux, "claude": faux})
        m.soumettre("mere", "travaille")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        return m

    asyncio.run(scenario())
    env = faux.lances[0]["env"]
    assert env[VARIABLE] == SECRET  # le tour reçoit la valeur par l'environnement, nulle part ailleurs
    assert "ORCH_TACHE" in env and env["ORCH_TACHE"] == "mere"
    assert faux.lances[0]["message"] == "travaille" and SECRET not in faux.lances[0]["consigne"]
    assert not list((config.donnees / "etat").glob("mcp-tour-*.json"))
    assert partout(config.donnees, config.vault.racine, maison, sauf=[config.donnees / "etat" / "connecteurs-secrets"]) == []
    # un tour suivant sans choix ne reçoit plus rien
    vault.modifier("mere", {"connecteurs": None})

    async def suite():
        m = Moteur(config, vault, {"faux": faux, "claude": faux})
        m.soumettre("mere", "encore")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)

    asyncio.run(suite())
    assert VARIABLE not in faux.lances[-1]["env"]
