"""Alerte de combinaison (lot 3, commit 4 ; INV-CONN-5) : contenu externe + prudence libre + outil sortant.

L'alerte est une aide à la décision : elle s'affiche avant l'activation et la confirmation est exigée par le
serveur (pas seulement par l'écran). Elle ne rend que des noms ; le texte où l'on cherche une source externe
(arguments, adresse) peut porter un secret et ne sort jamais. Poste factice, secrets de synthèse.
"""

from __future__ import annotations

import json

import pytest

from goldenbrain import connecteurs, connecteurs_combinaison as combinaison, connecteurs_registre as registre
from test_connecteurs import H, SECRETS, client, maison, moteur  # noqa: F401  (fixtures du lot 1)
from test_connecteurs_registre import entree


def profil(nom, texte="", ecriture=False, garde=True) -> dict:
    return {"nom": nom, "texte": texte or nom, "ecriture": ecriture, "garde": garde}


# --- le calcul ---------------------------------------------------------------------------------

def test_les_trois_conditions_declenchent_l_alerte():
    v = combinaison.evaluer([profil("boite-mail"), profil("agenda", ecriture=True)], private_mode=True)
    assert v["alerte"] and v["externe"] == ["boite-mail"] and v["sortant"] == ["agenda"] and v["gardee"]


@pytest.mark.parametrize("profils,prive", [
    ([profil("boite-mail"), profil("agenda", ecriture=True)], False),   # prudence limitée : pas d'accès libre
    ([profil("agenda", ecriture=True)], True),                          # aucune source externe
    ([profil("boite-mail"), profil("notes")], True),                    # rien qui puisse agir vers l'extérieur
    ([], True),
])
def test_une_condition_manquante_pas_d_alerte(profils, prive):
    assert not combinaison.evaluer(profils, prive)["alerte"]


def test_un_connecteur_a_la_fois_source_et_sortant_suffit():
    assert combinaison.evaluer([profil("messagerie", ecriture=True, garde=False)], True) == {
        "alerte": True, "prive": True, "externe": ["messagerie"], "sortant": ["messagerie"], "gardee": False}


def test_gardee_seulement_si_chaque_sortant_est_couvert():
    v = combinaison.evaluer([profil("web"), profil("a", ecriture=True), profil("b", ecriture=True, garde=False)], True)
    assert v["alerte"] and not v["gardee"]


def test_limite_documentee_un_nom_neutre_n_est_pas_repere():
    """INV-CONN-5 : le repérage se fait sur des mots ; le nom neutre échappe à l'alerte (l'accord par outil reste)."""
    assert not combinaison.evaluer([profil("outil-x"), profil("agenda", ecriture=True)], True)["alerte"]


def test_la_recherche_porte_sur_le_texte_mais_seuls_les_noms_sortent():
    v = combinaison.evaluer([profil("outil-x", texte="outil-x npx @playwright/mcp"), profil("a", ecriture=True)], True)
    assert v["alerte"] and v["externe"] == ["outil-x"]
    assert "playwright" not in json.dumps(v)


# --- ce que le tour recevrait ------------------------------------------------------------------

def declarer_registre(donnees, nom, vus=(), surcharges=None, secrets=()):
    registre.enregistrer(donnees, entree(nom=nom, secrets=list(secrets)), {}, creation=True)
    if vus:
        registre.memoriser_vus(donnees, nom, list(vus))


def test_profils_claude_registre_sonde_en_lecture_n_est_pas_sortant(config, maison):
    declarer_registre(config.donnees, "boite-mail", vus=["get_mail", "list_folders"])
    lot = connecteurs.profils("claude", {}, ["boite-mail"], maison, config.donnees)
    assert [(p["nom"], p["ecriture"], p["garde"]) for p in lot] == [("boite-mail", False, True)]


def test_profils_claude_registre_non_sonde_ou_avec_ecriture_est_sortant_et_garde(config, maison):
    declarer_registre(config.donnees, "boite-mail", vus=["get_mail", "send_mail"])
    declarer_registre(config.donnees, "agenda-neuf")  # jamais sondé : inconnu = écriture (INV-CONN-3)
    lot = {p["nom"]: p for p in connecteurs.profils("claude", {}, ["boite-mail", "agenda-neuf"], maison, config.donnees)}
    assert lot["boite-mail"]["ecriture"] and lot["boite-mail"]["garde"]
    assert lot["agenda-neuf"]["ecriture"] and lot["agenda-neuf"]["garde"]


def test_profils_connecteur_de_l_assistant_compte_comme_ecriture_sans_garde(config, maison):
    lot = connecteurs.profils("claude", {}, ["navigateur"], maison, config.donnees)
    assert [(p["nom"], p["ecriture"], p["garde"]) for p in lot] == [("navigateur", True, False)]
    assert "playwright" in lot[0]["texte"]  # le texte sert à la recherche seule


def test_profils_codex_n_offre_jamais_un_connecteur_du_registre_qui_ecrit(config, maison):
    declarer_registre(config.donnees, "boite-mail", vus=["get_mail", "send_mail"])
    declarer_registre(config.donnees, "lecteur-web", vus=["fetch_page"])
    lot = connecteurs.profils("codex", {}, ["boite-mail", "lecteur-web"], maison, config.donnees)
    assert [(p["nom"], p["ecriture"]) for p in lot] == [("lecteur-web", False)]  # le premier n'est pas fourni


def test_profils_heritage_prend_toute_la_configuration_de_l_assistant(config, maison):
    noms = {p["nom"] for p in connecteurs.profils("claude", {"mcp": "heritage"}, [], maison, config.donnees)}
    assert {"navigateur", "distant", "ligne"} <= noms
    assert all(p["ecriture"] and not p["garde"]
               for p in connecteurs.profils("claude", {"mcp": "heritage"}, [], maison, config.donnees))


def test_profils_le_defaut_de_chaque_assistant_est_celui_du_tour(config, maison):
    assert connecteurs.profils("claude", {}, [], maison, config.donnees) == []  # INV-MCP-1 : Claude sans choix n'a rien
    heritage = {p["nom"] for p in connecteurs.profils("claude", {}, [], maison, config.donnees, {"mcp": "heritage"})}
    assert {"navigateur", "distant"} <= heritage
    codex = connecteurs.profils("codex", {}, [], maison, config.donnees)  # Codex sans choix garde toute sa configuration
    assert {"alpha", "beta"} <= {p["nom"] for p in codex} and all(p["ecriture"] and not p["garde"] for p in codex)
    assert connecteurs.profils("codex", {}, [], maison, config.donnees, {"mcp": "aucun"}) == []


# --- la route -----------------------------------------------------------------------------------

@pytest.fixture
def claude(vault):
    vault.modifier("mere", {"harnais": "claude"})
    return vault


def alerte(client, noms):
    r = client.post("/api/taches/mere/connecteurs/alerte", headers=H, json={"connecteurs": noms})
    assert r.status_code == 200, r.text
    return r.json()


def test_route_alerte_ne_rend_que_des_noms(client, claude):
    v = alerte(client, ["navigateur"])
    assert v == {"alerte": True, "prive": True, "externe": ["navigateur"], "sortant": ["navigateur"], "gardee": False}
    brut = json.dumps(v)
    assert not any(s in brut for s in SECRETS)  # l'argument `--api-key` du connecteur ne sort pas


def test_route_alerte_sans_source_externe_ou_avec_prudence_limitee(client, claude, config):
    assert not alerte(client, ["ligne"])["alerte"]  # nom neutre, programme sans mot de source
    config.prudence.niveau = "limite"
    assert not alerte(client, ["navigateur"])["alerte"]
    assert alerte(client, ["navigateur"])["prive"] is False


def test_route_alerte_reservee_a_la_personne_et_a_une_tache_connue(client, claude):
    assert client.post("/api/taches/inconnue/connecteurs/alerte", headers=H,
                       json={"connecteurs": []}).status_code == 404
    assert client.post("/api/taches/mere/connecteurs/alerte", headers={}, json={"connecteurs": []}).status_code in (400, 403)


def test_activation_exige_la_confirmation_du_serveur(client, claude):
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"]})
    assert r.status_code == 400 and "confirm" in r.json()["detail"].lower()
    assert "connecteurs" not in claude.tache("mere").fm  # rien n'a été écrit
    r = client.put("/api/taches/mere/connecteurs", headers=H,
                   json={"connecteurs": ["navigateur"], "confirmer_combinaison": True})
    assert r.status_code == 200 and r.json()["connecteurs"] == ["navigateur"]


def test_retirer_une_case_ne_demande_jamais_de_confirmation(client, claude):
    client.put("/api/taches/mere/connecteurs", headers=H,
               json={"connecteurs": ["navigateur", "distant"], "confirmer_combinaison": True})
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"]})
    assert r.status_code == 200 and r.json()["connecteurs"] == ["navigateur"]
    assert client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": []}).status_code == 200


def test_un_choix_deja_confirme_n_est_pas_redemande_tant_qu_on_n_ajoute_rien(client, claude):
    client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"], "confirmer_combinaison": True})
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"]})
    assert r.status_code == 200


def test_un_connecteur_du_registre_qui_ecrit_rejoint_la_combinaison(client, claude, config):
    declarer_registre(config.donnees, "agenda-neuf")  # sans sonde : peut écrire, gardé
    client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"], "confirmer_combinaison": True})
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur", "agenda-neuf"]})
    assert r.status_code == 400
    assert alerte(client, ["navigateur", "agenda-neuf"])["gardee"] is False  # `navigateur` reste non gardé


def test_pas_d_alerte_pas_de_confirmation(client, claude, config):
    config.prudence.niveau = "limite"
    r = client.put("/api/taches/mere/connecteurs", headers=H, json={"connecteurs": ["navigateur"]})
    assert r.status_code == 200
