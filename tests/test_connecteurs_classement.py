"""Classement des outils d'un connecteur (lot 3, commit 1) : règles sur le nom, surcharge, pose par la personne seule.

Les noms d'outils sont des données non fiables : les cas hostiles (verbe de lecture et d'écriture mêlés,
imitation de lecture, caractères qui ressemblent à des lettres) doivent tomber en écriture.
"""

from __future__ import annotations

import pytest

from orchestrateur import connecteurs_classement as classement
from orchestrateur import connecteurs_registre as registre
from orchestrateur.vault import Invalide, NonTrouve

from test_connecteurs import H, client, maison, moteur  # noqa: F401  (fixtures du lot 1)
from test_connecteurs_registre import corps_stdio, declarer


@pytest.mark.parametrize("nom", ["get_user", "list_items", "search-files", "fetch.page", "GET_FILE",
                                 "getUser", "describe:table", "read"])
def test_un_verbe_de_lecture_seul_classe_en_lecture(nom):
    assert classement.classer(nom) == classement.LECTURE


@pytest.mark.parametrize("nom", ["get_and_delete", "list_then_send", "readonly_delete", "list_and_update",
                                 "get_or_create", "send", "delete_all", "frobnicate", "", "a" * 65,
                                 "gеt_user",  # « е » cyrillique : hors ASCII, donc écriture
                                 "get user", "get/user", "get​_user"])
def test_un_nom_qui_mele_ou_imite_une_lecture_reste_en_ecriture(nom):
    assert classement.classer(nom) == classement.ECRITURE


# Revue de sécurité du lot 3 : un verbe d'écriture absent de toute liste, mêlé à un verbe de lecture, ne doit
# pas donner « lecture » (INV-CONN-3 : inconnu = écriture). Liste blanche : un seul jeton inconnu suffit.
@pytest.mark.parametrize("nom", ["cancel_status", "reset_info", "notify_and_get", "list_and_unsubscribe",
                                 "fetch_and_deploy", "check_and_cancel", "disable_check", "unsubscribe_list",
                                 "check_in", "get_user_then_ban", "describeAndRestart", "get_user_2fa_reset"])
def test_un_verbe_d_ecriture_hors_liste_ne_passe_pas_pour_une_lecture(nom):
    assert classement.classer(nom) == classement.ECRITURE


@pytest.mark.parametrize("nom", [  # noms réels de connecteurs courants (courrier, agenda, fichiers, code)
    "search_threads", "get_thread", "list_labels", "get_message", "list_drafts", "list_events", "get_event",
    "list_calendars", "search_events", "get_file_metadata", "get_file_permissions", "list_file_revisions",
    "list_recent_files", "read_file_content", "search_files", "list_shared_drives", "list_commits",
    "getUserById", "list_issues_v2", "get-repository", "get_mail", "list_folders"])
def test_les_lectures_courantes_restent_classees_en_lecture(nom):
    assert classement.classer(nom) == classement.LECTURE


def test_aucun_mot_neutre_n_est_un_verbe_d_ecriture_connu():
    ecriture = {"create", "update", "delete", "remove", "send", "post", "put", "patch", "write", "share", "move",
                "trash", "edit", "add", "set", "insert", "upsert", "drop", "reply", "forward", "publish", "submit",
                "approve", "pay", "transfer", "execute", "exec", "run", "call", "invoke", "modify", "rename",
                "revoke", "grant", "archive", "purge", "clear", "restore", "label", "unshare", "mark", "copy",
                "save", "import", "upload", "commit", "push", "merge", "close", "book", "order", "invite",
                "cancel", "reset", "notify", "unsubscribe", "deploy", "disable", "enable", "restart", "ban",
                "and", "then", "or", "in", "out", "on", "off", "comment", "tag", "log", "record", "note"}
    assert classement.MOTS_NEUTRES.isdisjoint(ecriture)
    assert classement.VERBES_LECTURE.isdisjoint(ecriture)


def test_surcharge_posee_par_la_personne_l_emporte_sur_le_nom():
    assert classement.effectif("get_and_delete", {"get_and_delete": "lecture"}) == classement.LECTURE
    assert classement.effectif("get_user", {"get_user": "ecriture"}) == classement.ECRITURE


def test_une_surcharge_ne_passe_pas_a_un_autre_nom_ni_a_une_classe_inconnue():
    assert classement.effectif("get_user", {"get_other": "lecture"}) == classement.LECTURE
    assert classement.effectif("frobnicate", {"frobnicate": "lecture"}) == classement.LECTURE  # posée par la personne
    assert classement.effectif("frobnicate", {"frobnicate": "toujours"}) == classement.ECRITURE  # classe inconnue


def test_le_classement_pose_est_stocke_sans_secret_et_survit_a_une_modification(tmp_path):
    registre.enregistrer(tmp_path, registre.valider(
        {"nom": "mon-outil", "transport": "stdio", "commande": "python3", "arguments": [], "secrets": ["API_TOKEN"]}),
        {"API_TOKEN": "jeton-FACTICE-classement"}, creation=True)
    registre.classer(tmp_path, "mon-outil", "get_x", "lecture")
    fichier = (tmp_path / "etat" / "connecteurs.toml").read_text(encoding="utf-8")
    assert 'outils = [{nom = "get_x", classe = "lecture"}]' in fichier
    assert "jeton-FACTICE-classement" not in fichier
    lu = registre.lire(tmp_path)[0]
    assert lu.surcharges == {"get_x": "lecture"}
    # Modifier la déclaration ne défait pas le classement posé. Un argument changé = cible changée :
    # le jeton est ressaisi (règle du lot 2b), ce qui ne touche pas au classement.
    registre.enregistrer(tmp_path, registre.valider(
        {"nom": "mon-outil", "transport": "stdio", "commande": "python3", "arguments": ["-v"], "secrets": ["API_TOKEN"]}),
        {"API_TOKEN": "jeton-FACTICE-classement"}, creation=False)
    assert registre.lire(tmp_path)[0].surcharges == {"get_x": "lecture"}
    assert registre.lire(tmp_path)[0].arguments == ["-v"]


@pytest.mark.parametrize("outil, classe", [("get x", "lecture"), ("get_x", "toujours"), ("", "lecture"),
                                           ("a" * 65, "ecriture")])
def test_classement_mal_forme_est_refuse_sans_rien_ecrire(tmp_path, outil, classe):
    registre.enregistrer(tmp_path, registre.valider(
        {"nom": "mon-outil", "transport": "stdio", "commande": "python3", "arguments": [], "secrets": []}),
        {}, creation=True)
    avant = (tmp_path / "etat" / "connecteurs.toml").read_text(encoding="utf-8")
    with pytest.raises(Invalide):
        registre.classer(tmp_path, "mon-outil", outil, classe)
    assert (tmp_path / "etat" / "connecteurs.toml").read_text(encoding="utf-8") == avant


def test_classement_d_un_connecteur_absent_est_non_trouve(tmp_path):
    with pytest.raises(NonTrouve):
        registre.classer(tmp_path, "absent", "get_x", "lecture")


def test_api_classement_pose_par_la_personne_refuse_a_l_agent(client, config):
    assert declarer(client, corps_stdio()).status_code == 200
    depuis_agent = client.put("/api/connecteurs/declares/mon-outil/classement",
                              headers={**H, "X-Orch-Tache": "une-tache"}, json={"outil": "get_x", "classe": "lecture"})
    assert depuis_agent.status_code == 403
    fait = client.put("/api/connecteurs/declares/mon-outil/classement", headers=H,
                      json={"outil": "get_x", "classe": "lecture"})
    assert fait.status_code == 200 and fait.json()["classement"] == {"get_x": "lecture"}
    assert "jeton-FACTICE" not in fait.text  # aucune valeur de secret dans la réponse
    liste = client.get("/api/connecteurs/declares", headers=H).json()["connecteurs"][0]
    assert liste["classement"] == {"get_x": "lecture"}
