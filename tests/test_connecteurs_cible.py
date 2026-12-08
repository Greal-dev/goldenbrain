"""Registre des connecteurs, lot 2b (INV-CONN-2) : un jeton ne change pas de destination sans être ressaisi,
et l'écriture du registre et du coffre est tout ou rien (injection de panne à chaque geste d'écriture).

Poste factice, jetons de synthèse : aucune valeur ne doit apparaître dans une réponse, un journal, une
configuration générée, ni dans un fichier autre que son fichier du coffre.
"""

import logging
import os
from pathlib import Path

import pytest

from orchestrateur import coffre, connecteurs_registre as registre, connecteurs_traduction as traduction
from orchestrateur.vault import Invalide
from test_connecteurs import H, client, maison, moteur  # noqa: F401  (fixtures du lot 1)
from test_connecteurs_registre import SECRET, corps_stdio, declarer, entree, partout

NEUF = "jeton-FACTICE-lot2b-777"
PARTIEL = "jeton-FACTICE-lot2b-888"


def http(url="https://agenda.invalid/mcp", secrets=("JETON",)):
    return registre.valider({"nom": "mon-outil", "transport": "http", "url": url, "secrets": list(secrets)})


def pose(donnees, **plus):
    registre.enregistrer(donnees, entree(**plus), {"API_TOKEN": SECRET}, creation=True)


def contenu(donnees) -> dict:
    """Le coffre, pour les assertions : {fichier: contenu}.

    Sous Windows le coffre est chiffré par DPAPI (octets non UTF-8) : on lit les octets et on décode de façon
    tolérante. Une assertion « le secret n'est pas dans le fichier » reste juste : le chiffré ne le contient pas.
    """
    dossier = donnees / "etat" / "connecteurs-secrets"
    if not dossier.is_dir():
        return {}
    # Sous Windows les secrets sont des blobs DPAPI : on les déchiffre ; un fichier posé à la main (texte
    # brut) échappe au déchiffrement et se lit tel quel.
    return {f.name: coffre.lire("", f)[0] or f.read_text(encoding="utf-8") for f in sorted(dossier.glob("*"))}


# --- la cible change : le jeton se ressaisit -----------------------------------------------------

@pytest.mark.parametrize("plus", [{"commande": "node"}, {"arguments": ["-m", "autre"]}, {"arguments": []},
                                  {"arguments": ["-m", "x", "--de-plus"]}])
def test_commande_ou_arguments_changes_exigent_le_jeton_ressaisi(tmp_path, plus):
    pose(tmp_path)
    avant = (tmp_path / "etat" / "connecteurs.toml").read_bytes()
    with pytest.raises(Invalide) as e:
        registre.enregistrer(tmp_path, entree(**plus), {"API_TOKEN": ""}, creation=False)
    assert "ressaisissez" in str(e.value) and SECRET not in str(e.value)
    assert (tmp_path / "etat" / "connecteurs.toml").read_bytes() == avant  # registre intact
    assert contenu(tmp_path) == {"mon-outil.API_TOKEN": SECRET}  # coffre intact, rien en attente
    registre.enregistrer(tmp_path, entree(**plus), {"API_TOKEN": NEUF}, creation=False)
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == NEUF
    assert partout(tmp_path, secret=SECRET) == []  # l'ancien jeton ne survit nulle part


def test_cible_inchangee_un_champ_vide_garde_le_jeton(tmp_path):
    pose(tmp_path)
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": ""}, creation=False)
    registre.enregistrer(tmp_path, entree(), {}, creation=False)
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == SECRET
    registre.enregistrer(tmp_path, entree(), {"API_TOKEN": NEUF}, creation=False)  # rotation, même cible
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == NEUF


def test_changement_de_transport_et_d_adresse_exigent_le_jeton_ressaisi(tmp_path):
    registre.enregistrer(tmp_path, http(), {"JETON": SECRET}, creation=True)
    for neuf in (entree(secrets=["JETON"]), http("https://autre.invalid/mcp")):  # stdio, puis autre adresse
        with pytest.raises(Invalide):
            registre.enregistrer(tmp_path, neuf, {"JETON": ""}, creation=False)
        assert registre.lire(tmp_path) == [http()] and contenu(tmp_path) == {"mon-outil.JETON": SECRET}
    registre.enregistrer(tmp_path, http("https://autre.invalid/mcp"), {"JETON": NEUF}, creation=False)
    assert registre.valeur_secret(tmp_path, "mon-outil", "JETON") == NEUF
    registre.enregistrer(tmp_path, entree(secrets=["JETON"]), {"JETON": PARTIEL}, creation=False)  # vers stdio
    assert registre.lire(tmp_path)[0].transport == "stdio" and contenu(tmp_path) == {"mon-outil.JETON": PARTIEL}


def test_chaque_secret_declare_se_ressaisit_pas_un_seul(tmp_path):
    registre.enregistrer(tmp_path, entree(secrets=["A_CLE", "B_CLE"]), {"A_CLE": "a-FACTICE", "B_CLE": "b-FACTICE"},
                         creation=True)
    with pytest.raises(Invalide):  # une seule des deux clés ressaisie
        registre.enregistrer(tmp_path, entree(secrets=["A_CLE", "B_CLE"], commande="node"),
                             {"A_CLE": PARTIEL, "B_CLE": ""}, creation=False)
    assert contenu(tmp_path) == {"mon-outil.A_CLE": "a-FACTICE", "mon-outil.B_CLE": "b-FACTICE"}
    assert partout(tmp_path, secret=PARTIEL) == []  # la valeur d'une requête refusée n'est écrite nulle part
    registre.enregistrer(tmp_path, entree(secrets=["A_CLE", "B_CLE"], commande="node"),
                         {"A_CLE": "a2-FACTICE", "B_CLE": "b2-FACTICE"}, creation=False)
    assert contenu(tmp_path) == {"mon-outil.A_CLE": "a2-FACTICE", "mon-outil.B_CLE": "b2-FACTICE"}


def test_renommer_une_variable_ne_deplace_jamais_la_valeur(tmp_path):
    pose(tmp_path)
    registre.enregistrer(tmp_path, entree(secrets=["AUTRE_CLE"]), {"AUTRE_CLE": ""}, creation=False)  # même cible
    assert contenu(tmp_path) == {}  # l'ancienne est effacée, la nouvelle est à saisir : la valeur ne suit pas
    assert registre.etat_secret(tmp_path, "mon-outil", "AUTRE_CLE")["secret_present"] is False
    pose_nom = entree(nom="deux")
    registre.enregistrer(tmp_path, pose_nom, {"API_TOKEN": SECRET}, creation=True)
    with pytest.raises(Invalide):  # renommée ET cible changée : ressaisie exigée
        registre.enregistrer(tmp_path, entree(nom="deux", secrets=["AUTRE_CLE"], commande="node"),
                             {"AUTRE_CLE": ""}, creation=False)
    assert contenu(tmp_path) == {"deux.API_TOKEN": SECRET} and partout(tmp_path, secret=SECRET) == [
        str(tmp_path / "etat" / "connecteurs-secrets" / "deux.API_TOKEN")]


def test_api_cible_changee_sans_ressaisie_400_clair_et_sans_fuite(client, config, maison, caplog):
    with caplog.at_level(logging.DEBUG):
        assert declarer(client, corps_stdio()).status_code == 200
        vide = corps_stdio(arguments=["-m", "ailleurs"], secrets=[{"cle": "API_TOKEN", "valeur": ""}])
        r = declarer(client, vide, "put", "/api/connecteurs/declares/mon-outil")
        assert r.status_code == 400 and "ressaisissez" in r.text and SECRET not in r.text
        partiel = corps_stdio(arguments=["-m", "ailleurs"], secrets=[{"cle": "API_TOKEN", "valeur": PARTIEL},
                                                                   {"cle": "AUTRE_CLE", "valeur": ""}])
        assert declarer(client, partiel, "put", "/api/connecteurs/declares/mon-outil").status_code == 400
        ok = corps_stdio(arguments=["-m", "ailleurs"], secrets=[{"cle": "API_TOKEN", "valeur": NEUF}])
        r = declarer(client, ok, "put", "/api/connecteurs/declares/mon-outil")
        assert r.status_code == 200 and SECRET not in r.text and NEUF not in r.text
        entree_neuve = registre.lire(config.donnees)[0]
        generees = [str(traduction.claude(entree_neuve)), str(traduction.opencode(entree_neuve)),
                    str(traduction.codex(entree_neuve))]
        assert all(v not in t for t in generees for v in (SECRET, NEUF, PARTIEL))  # références seulement
    assert all(v not in caplog.text for v in (SECRET, NEUF, PARTIEL))
    assert partout(config.donnees, maison, config.vault.racine, secret=PARTIEL) == []
    assert partout(config.donnees, maison, config.vault.racine, secret=SECRET) == []
    assert registre.valeur_secret(config.donnees, "mon-outil", "API_TOKEN") == NEUF


# --- tout ou rien : une panne à chaque geste d'écriture ------------------------------------------

class Panne(OSError):
    pass


def avec_panne(monkeypatch, n: int, jusqu_au_bout: bool = False) -> dict:
    """Fait échouer le n-ième geste d'écriture du registre ou du coffre (remplacement, effacement, protection) ;
    `jusqu_au_bout` : tous les suivants aussi. Rend le compte des gestes (n = 0 : aucune panne, juste compter)."""
    etat = {"gestes": 0}
    reels = (os.replace, Path.unlink, coffre.proteger)

    def garde():
        etat["gestes"] += 1
        if n and (etat["gestes"] == n or (jusqu_au_bout and etat["gestes"] > n)):
            raise Panne("panne injectée")

    monkeypatch.setattr(os, "replace", lambda *a, **k: (garde(), reels[0](*a, **k))[1])
    monkeypatch.setattr(Path, "unlink", lambda self, *a, **k: (garde(), reels[1](self, *a, **k))[1])
    monkeypatch.setattr(coffre, "proteger", lambda *a, **k: (garde(), reels[2](*a, **k))[1])
    return etat


def visible(donnees) -> tuple:
    """Ce qu'un tour verrait : les entrées du registre et, par variable déclarée, la valeur si elle vaut."""
    entrees = registre.lire(donnees)
    secrets = {(e.nom, c): registre.valeur_secret(donnees, e.nom, c) for e in entrees for c in e.secrets
               if registre.etat_secret(donnees, e.nom, c)["secret_present"]}
    return entrees, secrets


def residus(donnees) -> list[str]:
    return [n for n in contenu(donnees) if n.endswith((".neuf", ".tmp"))]


def geste_ecriture(donnees):
    return None


GESTES = {
    "modifier": (lambda d: pose(d, secrets=["API_TOKEN", "AUTRE_CLE"]),
                 lambda d: registre.enregistrer(d, entree(commande="node", secrets=["API_TOKEN"]),
                                                {"API_TOKEN": NEUF}, creation=False)),
    "tourner": (pose, lambda d: registre.enregistrer(d, entree(), {"API_TOKEN": NEUF}, creation=False)),
    "creer": (lambda d: pose(d, nom="deux"),
              lambda d: registre.enregistrer(d, entree(), {"API_TOKEN": NEUF}, creation=True)),
    "retirer": (pose, lambda d: registre.retirer(d, "mon-outil")),
    "retirer_variable": (lambda d: pose(d, secrets=["API_TOKEN", "AUTRE_CLE"]),
                         lambda d: registre.enregistrer(d, entree(secrets=["API_TOKEN"]), {"API_TOKEN": ""},
                                                        creation=False)),
}


def etats_de_reference(tmp_path, nom):
    avant, geste = GESTES[nom]
    for sous in ("ancien", "nouveau"):
        (tmp_path / sous).mkdir()
        avant(tmp_path / sous)
    geste(tmp_path / "nouveau")
    return visible(tmp_path / "ancien"), visible(tmp_path / "nouveau")


@pytest.mark.parametrize("nom", sorted(GESTES))
@pytest.mark.parametrize("jusqu_au_bout", [False, True], ids=["panne-unique", "panne-durable"])
def test_une_panne_laisse_l_ancien_etat_entier_ou_le_nouveau_entier(tmp_path, monkeypatch, nom, jusqu_au_bout):
    ancien, nouveau = etats_de_reference(tmp_path, nom)
    assert ancien != nouveau
    with monkeypatch.context() as m:
        compte = avec_panne(m, 0)["gestes"]
    avant, geste = GESTES[nom]
    with monkeypatch.context() as m:
        total = avec_panne(m, 0)
        pose_essai = tmp_path / "essai0"
        pose_essai.mkdir()
        avant(pose_essai)
        total["gestes"] = 0
        geste(pose_essai)
        total = total["gestes"]
    assert total >= 2 and compte == 0
    for n in range(1, total + 1):
        essai = tmp_path / f"essai-{n}-{int(jusqu_au_bout)}"
        essai.mkdir()
        avant(essai)
        with monkeypatch.context() as m:
            avec_panne(m, n, jusqu_au_bout)
            try:
                geste(essai)
            except OSError:
                pass
        entrees, secrets = visible(essai)
        if (entrees, secrets) in (ancien, nouveau):
            pass
        else:  # validation faite, reprise différée : le registre est le nouveau et aucun jeton d'avant ne sert
            assert entrees == nouveau[0] and secrets.items() <= nouveau[1].items(), (n, entrees, secrets)
        if not jusqu_au_bout:
            assert (entrees, secrets) in (ancien, nouveau), n  # une panne passagère est rattrapée sans attendre
        registre.reprise(essai)  # le geste suivant, ou le démarrage
        assert visible(essai) in (ancien, nouveau), n
        assert residus(essai) == [], n
        declares = {f"{e.nom}.{c}" for e in registre.lire(essai) for c in e.secrets}
        assert set(contenu(essai)) <= declares, n  # aucun secret orphelin


# --- orphelins, reprise, attente -----------------------------------------------------------------

def test_reprise_purge_les_orphelins_et_respecte_ce_qu_elle_ne_connait_pas(tmp_path):
    pose(tmp_path)
    dossier = tmp_path / "etat" / "connecteurs-secrets"
    jeton = registre._jeton(tmp_path)
    for nom in ("mon-outil.API_TOKEN.0000000000000000.neuf", "mon-outil.API_TOKEN.tmp", "mon-outil.API_TOKEN.neuf.tmp",
                f"mon-outil.AUTRE_CLE.{jeton}.neuf", "disparu.API_TOKEN", "mon-outil.AUTRE_CLE"):
        (dossier / nom).write_text("orphelin-FACTICE", encoding="utf-8")
    (dossier / "LISEZMOI").write_text("note de la personne", encoding="utf-8")
    registre.reprise(tmp_path)
    assert sorted(contenu(tmp_path)) == ["LISEZMOI", "mon-outil.API_TOKEN"]
    assert contenu(tmp_path)["mon-outil.API_TOKEN"] == SECRET


def test_reprise_ne_purge_rien_quand_le_registre_est_illisible(tmp_path):
    pose(tmp_path)
    (tmp_path / "etat" / "connecteurs.toml").write_text("[[connecteur]\n", encoding="utf-8")  # écrit à la main, cassé
    registre.reprise(tmp_path)
    assert contenu(tmp_path) == {"mon-outil.API_TOKEN": SECRET}  # le registre se corrige, les secrets se gardent


def test_une_valeur_en_attente_du_jeton_courant_ne_vaut_pas_avant_la_reprise(tmp_path):
    pose(tmp_path)
    jeton = registre._jeton(tmp_path)
    en_attente = registre._attente(tmp_path, "mon-outil", "API_TOKEN", jeton)
    coffre.proteger(NEUF, en_attente)  # le registre est validé, la valeur n'a pas encore pris sa place
    assert registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN")["secret_present"] is False
    assert registre.secrets_presents(tmp_path, entree()) is False
    registre.reprise(tmp_path)
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == NEUF
    coffre.proteger(PARTIEL, registre._attente(tmp_path, "mon-outil", "API_TOKEN", "1" * 16))  # écriture non validée
    assert registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN")["secret_present"] is True  # l'ancien état vaut
    registre.reprise(tmp_path)
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == NEUF and residus(tmp_path) == []


def test_demarrage_du_serveur_achieve_ou_defait_une_ecriture_interrompue(config, vault, faux, maison):
    from orchestrateur import api
    from orchestrateur.moteur import Moteur
    pose(config.donnees)
    dossier = config.donnees / "etat" / "connecteurs-secrets"
    (dossier / "disparu.API_TOKEN").write_text("orphelin-FACTICE", encoding="utf-8")
    coffre.proteger(NEUF, registre._attente(config.donnees, "mon-outil", "API_TOKEN", registre._jeton(config.donnees)))
    api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    assert contenu(config.donnees) == {"mon-outil.API_TOKEN": NEUF}


def test_exception_tardive_apres_le_remplacement_ne_rend_jamais_l_ancien_jeton_a_la_nouvelle_cible(tmp_path, monkeypatch):
    pose(tmp_path)
    reel = registre._poser

    def tardif(donnees, texte):  # le remplacement a eu lieu, puis la réponse se perd
        reel(donnees, texte)
        raise Panne("réponse perdue")

    with monkeypatch.context() as m:
        m.setattr(registre, "_poser", tardif)
        with pytest.raises(Panne):
            registre.enregistrer(tmp_path, entree(commande="node"), {"API_TOKEN": NEUF}, creation=False)
    assert registre.lire(tmp_path)[0].commande == "node"  # le registre a validé
    assert registre.etat_secret(tmp_path, "mon-outil", "API_TOKEN")["secret_present"] is False  # l'ancien jeton ne sert pas
    registre.reprise(tmp_path)
    assert registre.valeur_secret(tmp_path, "mon-outil", "API_TOKEN") == NEUF and residus(tmp_path) == []


def test_reprise_ne_cite_aucune_valeur_dans_le_journal(tmp_path, caplog, monkeypatch):
    pose(tmp_path)
    (tmp_path / "etat" / "connecteurs-secrets" / "disparu.API_TOKEN").write_text(PARTIEL, encoding="utf-8")
    with caplog.at_level(logging.DEBUG), monkeypatch.context() as m:
        avec_panne(m, 1, jusqu_au_bout=True)
        with pytest.raises(OSError):
            registre.reprise(tmp_path)
    assert PARTIEL not in caplog.text and SECRET not in caplog.text
