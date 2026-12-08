"""Sonde « Lister les outils » d'un connecteur stdio déclaré (INV-CONN-3), contre un faux serveur MCP.

Le secret est une chaîne de synthèse : le faux serveur la reçoit (il le consigne), mais elle ne doit figurer dans
aucune réponse ni aucun journal. Les descriptions d'outils, les textes d'erreur du serveur et son stderr sont des
marqueurs `SENTINELLE-*` qu'on ne doit jamais retrouver non plus.
"""

import hashlib
import json
import logging
import sys
import time
from pathlib import Path

import pytest

from orchestrateur import api, api_executeurs, connecteurs_registre as registre, connecteurs_sonde as sonde
from orchestrateur.config_distant import ConfigDistant, ConfigExecuteurs
from orchestrateur.moteur import Moteur
from test_connecteurs import H, client, maison, moteur  # noqa: F401  (fixtures du lot 1)

SECRET = "jeton-FACTICE-lot2b-777"
SERVEUR = Path(__file__).with_name("faux_serveur_mcp.py")
LINUX = pytest.mark.skipif(sys.platform != "linux", reason="état d'un processus lu dans /proc")


def declarer(config, tmp_path, mode="ok", nom="faux-mcp", **plus) -> Path:
    """Déclare le faux serveur au registre ; rend son dossier de trace."""
    trace = tmp_path / f"trace-{mode}"
    trace.mkdir(exist_ok=True)
    e = registre.valider({"nom": nom, "transport": "stdio", "commande": sys.executable,
                          "arguments": [str(SERVEUR), mode, str(trace)], "secrets": ["API_TOKEN"], **plus})
    registre.enregistrer(config.donnees, e, {"API_TOKEN": SECRET}, creation=True)
    return trace


def sonder(client, nom="faux-mcp", **entetes):
    return client.post(f"/api/connecteurs/declares/{nom}/outils", headers={**H, **entetes})


def vivant(pid: int) -> bool:
    try:
        etat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()[0]
    except OSError:
        return False
    return etat != "Z"


def attendre_mort(pids, delai=5.0) -> list[int]:
    fin = time.monotonic() + delai
    while time.monotonic() < fin and any(vivant(p) for p in pids):
        time.sleep(0.05)
    return [p for p in pids if vivant(p)]


def empreintes(racine: Path) -> dict:
    return {p.relative_to(racine).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(racine.rglob("*")) if p.is_file()}


def pids_de(trace: Path) -> list[int]:
    return [int(p) for f in ("pid.txt", "pids.txt") if (trace / f).exists() for p in (trace / f).read_text(encoding="utf-8").split()]


# --- succès : des noms, rien d'autre --------------------------------------------------------------

def sans_classes(reponse: dict) -> dict:
    """La réponse sans le classement (couvert par test_connecteurs_classement)."""
    return {k: v for k, v in reponse.items() if k != "classes"}


def test_sonde_rend_les_noms_d_outils_et_aucun_autre_champ(client, config, tmp_path):
    declarer(config, tmp_path)
    r = sonder(client)
    assert r.status_code == 200
    assert sans_classes(r.json()) == {"ok": True, "noms": ["lire_note", "ecrire_note"], "ecartes": 0, "tronque": False}
    for texte in ("SENTINELLE", "onerror", "inputSchema", "description"):
        assert texte not in r.text


def test_sonde_suit_la_pagination_par_curseur(client, config, tmp_path):
    trace = declarer(config, tmp_path, "pagine")
    assert sans_classes(sonder(client).json()) == {"ok": True, "noms": ["p1a", "p1b", "p2a", "p3a"], "ecartes": 0, "tronque": False}
    assert json.loads((trace / "curseur.txt").read_text(encoding="utf-8")) == "c3"  # le dernier appel portait le curseur de la page 2


def test_sonde_ignore_notifications_et_requetes_du_serveur_et_son_stderr(client, config, tmp_path, caplog):
    declarer(config, tmp_path, "bruyant")
    with caplog.at_level(logging.DEBUG):
        r = sonder(client)
    assert r.json()["noms"] == ["lire_note", "ecrire_note"]
    assert "SENTINELLE" not in r.text and "SENTINELLE" not in caplog.text and SECRET not in caplog.text


# --- noms hostiles : écartés, comptés, jamais rendus ----------------------------------------------

def test_noms_hostiles_sont_ecartes_et_comptes(client, config, tmp_path):
    declarer(config, tmp_path, "hostiles")
    r = sonder(client)
    assert sans_classes(r.json()) == {"ok": True, "noms": ["ok_outil", "b.c:d-e"], "ecartes": 7, "tronque": False}
    assert "<img" not in r.text and "onerror" not in r.text and "a" * 65 not in r.text


def test_noms_bornes_a_deux_cents(client, config, tmp_path):
    declarer(config, tmp_path, "beaucoup")
    r = sonder(client).json()
    assert len(r["noms"]) == sonde.NOMS_MAX == 200 and r["tronque"] is True and r["ecartes"] == 0


def test_pagination_sans_fin_s_arrete_et_se_dit_partielle(client, config, tmp_path):
    declarer(config, tmp_path, "sans-fin")
    r = sonder(client).json()
    assert len(r["noms"]) == sonde.PAGES_MAX and r["tronque"] is True


# --- erreurs distinctes et sobres -------------------------------------------------------------------

@pytest.mark.parametrize("mode, code", [("pas-json", "invalide"), ("profond", "invalide"), ("erreur", "invalide"),
                                        ("sortie", "muet")])
def test_reponse_inutilisable_donne_une_erreur_distincte_sans_reprise_du_texte_serveur(client, config, tmp_path, caplog, mode, code):
    trace = declarer(config, tmp_path, mode)
    with caplog.at_level(logging.DEBUG):
        r = sonder(client)
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["erreur"] == code
    assert set(r.json()) == {"ok", "erreur", "message"}
    for texte in ("SENTINELLE", "token=abc", "ceci n'est pas", SECRET):
        assert texte not in r.text and texte not in caplog.text
    if sys.platform == "linux":
        assert attendre_mort(pids_de(trace)) == []


def test_serveur_muet_depasse_le_delai_puis_est_tue(client, config, tmp_path, monkeypatch):
    monkeypatch.setattr(sonde, "DELAI", 1.0)
    trace = declarer(config, tmp_path, "muet")
    debut = time.monotonic()
    r = sonder(client)
    assert r.json()["ok"] is False and r.json()["erreur"] == "delai" and time.monotonic() - debut < 6
    if sys.platform == "linux":
        assert attendre_mort(pids_de(trace)) == []


def test_delai_de_la_sonde_est_de_dix_secondes():
    assert sonde.DELAI == 10.0


def test_ligne_enorme_est_refusee_puis_le_serveur_est_tue(client, config, tmp_path, monkeypatch):
    monkeypatch.setattr(sonde, "LIGNE_MAX", 64 * 1024)
    trace = declarer(config, tmp_path, "ligne-enorme")
    r = sonder(client).json()
    assert r["ok"] is False and r["erreur"] == "trop_gros"
    if sys.platform == "linux":
        assert attendre_mort(pids_de(trace)) == []


def test_sortie_bavarde_est_bornee_au_total(client, config, tmp_path, monkeypatch):
    monkeypatch.setattr(sonde, "TOTAL_MAX", 256 * 1024)
    declarer(config, tmp_path, "bavard")
    r = sonder(client)
    assert r.json()["erreur"] == "trop_gros" and "SENTINELLE" not in r.text


def test_commande_introuvable(client, config, tmp_path):
    declarer(config, tmp_path, commande="commande-absente-du-poste-lot2b", arguments=["x"])
    r = sonder(client).json()
    assert r["ok"] is False and r["erreur"] == "introuvable"


def test_commande_non_executable(client, config, tmp_path):
    fichier = tmp_path / "pas-un-programme"
    fichier.write_text("x", encoding="utf-8")
    fichier.chmod(0o600)
    declarer(config, tmp_path, commande=str(fichier), arguments=[])
    r = sonder(client).json()
    assert r["ok"] is False and r["erreur"] in ("introuvable", "lancement")


def test_serveur_http_n_a_pas_de_sonde_et_rien_n_est_lance(client, config, monkeypatch):
    registre.enregistrer(config.donnees, registre.valider({"nom": "en-ligne", "transport": "http", "url": "https://exemple.invalid/mcp"}),
                         {}, creation=True)
    monkeypatch.setattr(sonde.processus, "resoudre", lambda *_: pytest.fail("aucun programme ne doit être lancé"))
    r = sonder(client, "en-ligne")
    assert r.status_code == 200 and r.json()["ok"] is False and r.json()["erreur"] == "http"
    assert "http" in r.json()["message"]


# --- arbre de processus ------------------------------------------------------------------------------

@LINUX
@pytest.mark.parametrize("mode", ["petits-fils", "petits-fils-muet"])
def test_petits_fils_vivants_sont_tues_apres_succes_comme_apres_delai(client, config, tmp_path, monkeypatch, mode):
    monkeypatch.setattr(sonde, "DELAI", 2.0)
    trace = declarer(config, tmp_path, mode)
    r = sonder(client).json()
    assert r["ok"] is (mode == "petits-fils")
    pids = pids_de(trace)
    assert len(pids) == 3, "le serveur et ses deux petits-fils (même groupe, session à part)"
    assert attendre_mort(pids) == [], "un processus de l'arbre a survécu à la sonde"


@LINUX
@pytest.mark.parametrize("mode", ["pere-sort", "pere-sort-setsid"])
def test_copie_du_serveur_dont_le_pere_est_sorti_est_tuee_meme_dans_une_autre_session(client, config, tmp_path, mode):
    """Le fils direct a quitté avant la fin de la sonde : `arreter_arbre` ne tue rien, la marque et le groupe si."""
    trace = declarer(config, tmp_path, mode)
    r = sonder(client).json()
    assert r["ok"] is True and r["noms"] == ["lire_note", "ecrire_note"]
    pids = pids_de(trace)
    assert len(pids) == 2, "le père (sorti) et sa copie"
    assert attendre_mort(pids) == [], "la copie du serveur, qui gardait les secrets, a survécu à la sonde"


# --- provenance de la commande, secrets ------------------------------------------------------------------

def test_la_commande_lancee_est_celle_du_registre_jamais_celle_de_la_requete(client, config, tmp_path):
    trace = declarer(config, tmp_path)
    marqueur = tmp_path / "marqueur-lance"
    piege = {"commande": sys.executable, "arguments": ["-c", f"open({str(marqueur)!r}, 'w')"], "nom": "autre", "transport": "stdio"}
    r = client.post("/api/connecteurs/declares/faux-mcp/outils?commande=touch&arguments=x", headers=H, json=piege)
    assert r.status_code == 200 and r.json()["ok"] is True and not marqueur.exists()
    assert (trace / "pid.txt").exists()  # c'est bien le serveur enregistré qui a tourné
    assert client.post("/api/connecteurs/declares/inconnu/outils", headers=H).status_code == 404
    for nom in ("..%2Fx", "a%20b", "FAUX-MCP", "x" * 99):
        assert client.post(f"/api/connecteurs/declares/{nom}/outils", headers=H).status_code in (400, 404, 405)
    assert not marqueur.exists()


def test_secret_recu_par_le_serveur_mais_absent_de_toute_reponse_et_de_tout_journal(client, config, tmp_path, caplog):
    trace = declarer(config, tmp_path, "bruyant")
    avant = empreintes(config.donnees)
    with caplog.at_level(logging.DEBUG):
        r = sonder(client)
    recu = json.loads((trace / "environnement.json").read_text(encoding="utf-8"))
    assert recu == {"API_TOKEN": SECRET, "GB_MCP_FAUX_MCP_API_TOKEN": SECRET}  # le serveur l'a bien reçu, par l'environnement
    assert SECRET not in r.text and SECRET not in caplog.text
    apres = empreintes(config.donnees)
    modifies = {k for k in apres if apres.get(k) != avant.get(k)}
    assert modifies <= {"etat/connecteurs.toml"}, "la sonde ne touche ni le coffre ni les journaux : seul le registre (noms d'outils)"
    assert SECRET not in (config.donnees / "etat" / "connecteurs.toml").read_text(encoding="utf-8")
    assert SECRET not in (trace / "argv.json").read_text(encoding="utf-8")  # ni dans la ligne de commande


def test_secret_en_attente_de_validation_ne_part_pas(client, config, tmp_path):
    trace = declarer(config, tmp_path)
    dossier = config.donnees / "etat" / "connecteurs-secrets"
    jeton = registre._jeton(config.donnees)
    (dossier / f"faux-mcp.API_TOKEN.{jeton}{registre.ATTENTE}").write_text("valeur-en-attente-FACTICE", encoding="utf-8")
    sonder(client)
    assert json.loads((trace / "environnement.json").read_text(encoding="utf-8")) == {}


def test_le_serveur_tourne_dans_un_dossier_neutre_efface_ensuite(client, config, tmp_path):
    trace = declarer(config, tmp_path)
    sonder(client)
    dossier = Path((trace / "dossier.txt").read_text(encoding="utf-8"))
    assert dossier != Path.cwd() and not dossier.exists()


# --- accès réservé à la personne sur le poste ---------------------------------------------------------------

def test_route_403_agent_executeur_distant_et_sans_en_tete_sans_rien_lancer(client, config, vault, faux, tmp_path):
    trace = declarer(config, tmp_path)
    chemin = "/api/connecteurs/declares/faux-mcp/outils"
    for entete in ({"X-Orch-Tache": "mere"}, {api_executeurs.ENTETE: "jeton"}):
        r = client.post(chemin, headers={**H, **entete})
        assert r.status_code == 403 and SECRET not in r.text
    assert client.post(chemin).status_code in (403, 400)  # sans en-tête de garde d'origine
    from test_appareils import appairer, ECOUTE
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux})))
    assert tel.post(chemin, headers=H).status_code == 403
    assert not (trace / "pid.txt").exists(), "aucune sonde n'a lancé le serveur"
