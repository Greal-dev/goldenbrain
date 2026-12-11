"""Étiquette automatique « recent » : entrée sur geste humain (création, message, relance), jamais pour un agent
ou une routine, sortie à la clôture et par « Non prioritaire », retour à la réouverture (INV-RECENT-1)."""

import datetime as dt
import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, recent
from goldenbrain.harnais import Evenement
from goldenbrain.moteur import Moteur
from conftest import RENDU, ecrire, tache_md

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
HA = {**H, "X-Orch-Tache": "enfant"}


@pytest.fixture
def client(config, vault, faux):
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=BASE) as c:
        yield c


def attendre(condition):
    for _ in range(300):
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("délai dépassé")


def inactif(client, ident):
    attendre(lambda: client.get(f"/api/taches/{ident}").json()["etat_execution"] in ("inactif", "interrompu"))


def mots(vault, ident):
    return vault.tache(ident).fm.get("etiquettes") or []


def test_creation_par_l_utilisateur_pose_recent(client, vault):
    r = client.post("/api/taches", headers=H, json={"titre": "Préparer le bilan"})
    assert r.status_code == 201 and r.json()["etiquettes"] == ["recent"]
    assert mots(vault, r.json()["id"]) == ["recent"]


def test_creation_par_un_agent_ne_pose_pas_recent(client, vault):
    r = client.post("/api/taches", headers=HA, json={"titre": "Sous-travail", "description": "Détail utile à l'agent suivant."})
    assert r.status_code == 201 and mots(vault, r.json()["id"]) == []


def test_message_de_l_utilisateur_pose_recent(client, vault):
    assert client.post("/api/taches/mere/messages", headers=H, json={"texte": "go"}).status_code == 202
    assert mots(vault, "mere") == ["recent"]


def test_message_d_un_agent_ne_pose_pas_recent(client, vault):
    assert client.post("/api/taches/petit/messages", headers=HA, json={"texte": "go"}).status_code == 202
    assert mots(vault, "petit") == []


def test_relance_de_l_utilisateur_pose_recent(client, vault, faux):
    faux.scenario = [Evenement("session", session="s-2"), "attendre"]
    client.post("/api/taches/mere/messages", headers=HA, json={"texte": "go"})
    attendre(lambda: vault.tache("mere").fm.get("session") == "s-2")
    client.post("/api/taches/mere/arret", headers=H)
    attendre(lambda: client.get("/api/taches/mere").json()["etat_execution"] == "interrompu")
    assert mots(vault, "mere") == []
    faux.scenario = [Evenement("fin", session="s-2", texte=RENDU)]
    assert client.post("/api/taches/mere/relancer", headers=H).status_code == 202
    assert mots(vault, "mere") == ["recent"]


def test_execution_de_routine_ne_pose_pas_recent(client, vault):
    r = client.post("/api/routines", headers=H, json={"titre": "Veille", "consigne": "Lis.", "programme": "en semaine 09:00",
                                                       "conteneur": "Projets/C1-Alpha", "harnais": "faux"})
    ident = r.json()["id"]
    assert client.post(f"/api/routines/{ident}/executer", headers=H).status_code == 202
    inactif(client, ident)
    assert mots(vault, ident) == []


def test_statut_fait_retire_recent_et_reouverture_humaine_le_rend(client, vault):
    client.post("/api/taches/mere/messages", headers=H, json={"texte": "go"})
    inactif(client, "mere")
    client.post("/api/taches/mere/statut", headers=H, json={"statut": "fait"})
    assert mots(vault, "mere") == []
    client.post("/api/taches/mere/statut", headers=H, json={"statut": "a-faire"})
    assert mots(vault, "mere") == ["recent"]


def test_reouverture_par_un_agent_ne_rend_pas_recent(vault):
    vault.poser_statut("fermee", "a-faire")  # humain=False : tour automatique, reprise d'office
    assert mots(vault, "fermee") == []


def test_non_prioritaire_retire_recent_sans_toucher_aux_autres(client, vault):
    client.post("/api/taches/mere/etiquettes", headers=H, json={"ajouter": ["banque"]})
    client.post("/api/taches/mere/messages", headers=H, json={"texte": "go"})
    r = client.post("/api/taches/mere/etiquettes", headers=H, json={"retirer": ["recent"]})
    assert r.json()["etiquettes"] == ["banque"]


def test_pastille_et_vue_listent_les_recentes(client):
    client.post("/api/taches/mere/messages", headers=H, json={"texte": "go"})
    client.post("/api/taches", headers=H, json={"titre": "Autre tâche"})
    assert client.get("/api/etat").json()["recent"] == 2
    vue = client.get("/api/etiquettes/recent/vue").json()
    assert {x["id"] for x in vue["taches"]} >= {"mere"} and len(vue["taches"]) == 2


# --- INV-RECENT-2 : vue « Récent » en liste, triée par dernier message humain, statut lisible ---

def _monde(client, vault, racine, humains=None, terminees=False, **taches):
    """Écrit des tâches `recent` (nom → (statut, created)) et les dates de dernier message humain ; retourne la vue."""
    for nom, (statut, created) in taches.items():
        ecrire(racine, f"Projets/C1-Alpha/taches/{nom}.md", tache_md(statut=statut, titre=nom, extra=f"etiquettes: [recent]\ncreated: {created}\n"))
    vault._index = None
    if humains:
        f = recent._fichier(client.app.state.moteur)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"humain": humains}), encoding="utf-8")
    return client.get("/api/etiquettes/recent/vue", params={"terminees": terminees}).json()["taches"]


def _ids(taches):
    return [x["id"] for x in taches if x["id"] not in ("mere", "enfant", "petit", "fermee", "doublon")]


def test_vue_triee_par_dernier_message_humain_plus_recent_en_haut(client, vault, racine):
    t = _monde(client, vault, racine, {"va": "2026-11-20T10:00:00", "vb": "2026-11-28T09:00:00", "vc": "2026-11-10T08:00:00"},
               va=("a-faire", "2026-11-29"), vb=("a-faire", "2026-01-01"), vc=("a-faire", "2026-11-30"))
    assert _ids(t) == ["vb", "va", "vc"]  # la création de vc (la plus neuve) ne compte pas : l'humain y a écrit plus tôt


def test_message_d_agent_ne_change_pas_la_date_du_dernier_message_humain(client, vault, racine):
    _monde(client, vault, racine, {"va": "2026-11-20T10:00:00"}, va=("a-faire", "2026-11-01"))
    assert client.post("/api/taches/va/messages", headers=HA, json={"texte": "point d'étape"}).status_code == 202
    assert recent._lire(client.app.state.moteur)["va"] == "2026-11-20T10:00:00"
    assert client.post("/api/taches/va/messages", headers=H, json={"texte": "merci"}).status_code == 202
    assert recent._lire(client.app.state.moteur)["va"] > "2026-11-20T10:00:00"


def test_sans_message_humain_la_date_de_creation_sert_de_repli(client, vault, racine):
    t = _monde(client, vault, racine, {"va": "2026-11-15T10:00:00"},
               va=("a-faire", "2026-01-01"), vb=("a-faire", "2026-11-25"), vc=("a-faire", "2026-11-01"))
    assert _ids(t) == ["vb", "va", "vc"]  # vb (création 25/11) devant va (message 15/11) devant vc (création 01/11)


def test_routines_exclues_de_la_vue_et_du_compteur(client, vault, racine):
    rid = client.post("/api/routines", headers=H, json={"titre": "Veille", "consigne": "Lis.", "programme": "en semaine 09:00",
                                                         "conteneur": "Projets/C1-Alpha", "harnais": "faux"}).json()["id"]
    client.post(f"/api/taches/{rid}/etiquettes", headers=H, json={"ajouter": ["recent"]})
    t = _monde(client, vault, racine, va=("a-faire", "2026-11-01"))
    assert rid not in [x["id"] for x in t] and _ids(t) == ["va"]
    assert client.get("/api/etat").json()["recent"] == 1


def test_statuts_lisibles_et_terminees_recentes_en_bas(client, vault, racine):
    hier, vieux = (dt.datetime.now() - dt.timedelta(days=d) for d in (1, 10))
    ecrire(racine, "Projets/C1-Alpha/taches/vf.md", tache_md(statut="fait", titre="vf"))  # sans session : terminée
    ecrire(racine, "Projets/C1-Alpha/taches/vg.md", tache_md(statut="fait", titre="vg"))
    t = _monde(client, vault, racine, {"vf": hier.isoformat(), "vg": vieux.isoformat(), "va": "2026-11-20T10:00:00"}, terminees=True,
               va=("a-faire", "2026-11-01"), vb=("retour-humain", "2026-11-02"), vc=("bloque", "2026-11-03"), vd=("en-cours", "2026-11-04"))
    etats = {x["id"]: x["etat"] for x in t}
    assert etats["va"] == "a_faire" and etats["vb"] == "attend" and etats["vc"] == "bloquee" and etats["vd"] == "en_cours"
    assert "vg" not in etats and etats["vf"] == "terminee"  # terminée depuis plus de 7 jours : retirée
    assert _ids(t)[-1] == "vf" and _ids(t)[0] == "va"  # terminée en bas, même plus récente que les autres
    assert client.get("/api/etat").json()["recent"] == 4  # compteur : non terminées seulement


def test_compagnon_meme_tri_et_meme_statut(client, vault, racine):
    _monde(client, vault, racine, {"va": "2026-11-20T10:00:00", "vb": "2026-11-28T09:00:00"},
           va=("a-faire", "2026-11-01"), vb=("retour-humain", "2026-11-02"))
    j = [x for x in client.get("/api/compagnon/instantane").json()["recentes"] if x["tache"] in ("va", "vb")]
    assert [(x["tache"], x["etat"]) for x in j] == [("vb", "attend"), ("va", "a_faire")]


def test_non_prioritaire_exclut_des_terminees_jusqu_au_prochain_message(client, vault, racine):
    """INV-RECENT-2 : « Non prioritaire » tient aussi pour une tâche terminée ; un nouveau message humain la ramène."""
    client.post("/api/taches/mere/messages", headers=H, json={"texte": "go"})
    inactif(client, "mere")
    assert client.post("/api/taches/mere/etiquettes", headers=H, json={"retirer": ["recent"]}).status_code == 200
    client.post("/api/taches/mere/statut", headers=H, json={"statut": "fait"})

    def vue():
        return [x["id"] for x in client.get("/api/etiquettes/recent/vue").json()["taches"]]

    assert "mere" not in vue()  # ni ouverte (étiquette retirée) ni parmi les terminées de 7 jours
    time.sleep(1.1)  # l'horodatage est à la seconde : le message suivant doit lui être postérieur
    client.post("/api/taches/mere/messages", headers=H, json={"texte": "reprends"})
    assert "mere" in vue()


def test_non_prioritaire_par_un_agent_n_exclut_rien(client, vault):
    client.post("/api/taches/mere/messages", headers=H, json={"texte": "go"})
    inactif(client, "mere")
    assert client.post("/api/taches/mere/etiquettes", headers=HA, json={"retirer": ["recent"]}).status_code == 409  # refus : rien d'écrit
    assert recent._exclues(client.app.state.moteur) == {}


def test_recent_n_affiche_pas_les_taches_cloturees(client, vault, racine):
    """INV-RECENT-2 : symptôme « plein de tâches terminées dans Récent » ; clôturées et abandonnées absentes par défaut,
    `fait` à valider (avec session) visible, bascule : les closes reviennent en bas avec leur statut."""
    hier = (dt.datetime.now() - dt.timedelta(days=1)).isoformat()
    ecrire(racine, "Projets/C1-Alpha/taches/cl1.md", tache_md(statut="cloture", titre="cl1"))
    ecrire(racine, "Projets/C1-Alpha/taches/ab1.md", tache_md(statut="abandonne", titre="ab1"))
    ecrire(racine, "Projets/C1-Alpha/taches/fv1.md", tache_md(statut="fait", titre="fv1", extra="etiquettes: [recent]\nsession: s1\n"))
    t = _monde(client, vault, racine, {"cl1": hier, "ab1": hier, "fv1": "2026-11-01T10:00:00"}, vo=("a-faire", "2026-11-01"))
    ids = _ids(t)
    assert "cl1" not in ids and "ab1" not in ids and {"vo", "fv1"} <= set(ids)
    avec = client.get("/api/etiquettes/recent/vue", params={"terminees": True}).json()["taches"]
    par_id = {x["id"]: x for x in avec}
    assert par_id["cl1"]["statut"] == "cloture" and par_id["ab1"]["statut"] == "abandonne" and par_id["cl1"]["etat"] == "terminee"
    assert {x["id"] for x in avec[-2:]} == {"cl1", "ab1"}


def test_limite_de_la_vue_recent_s_applique_apres_le_filtre(client, vault, racine, monkeypatch):
    """Des closes plus récentes n'évincent pas les ouvertes quand la borne est atteinte."""
    hier = (dt.datetime.now() - dt.timedelta(days=1)).isoformat()
    monkeypatch.setattr(recent, "MAX_LIGNES", 3)
    for i in range(4):
        ecrire(racine, f"Projets/C1-Alpha/taches/lc{i}.md", tache_md(statut="cloture", titre=f"lc{i}"))
    t = _monde(client, vault, racine, {f"lc{i}": hier for i in range(4)}, vo1=("a-faire", "2026-10-01"), vo2=("a-faire", "2026-10-02"))
    assert {"vo1", "vo2"} <= {x["id"] for x in t} and not any(x["id"].startswith("lc") for x in t)


def test_compagnon_n_affiche_pas_les_taches_cloturees(client, vault, racine):
    hier = (dt.datetime.now() - dt.timedelta(days=1)).isoformat()
    ecrire(racine, "Projets/C1-Alpha/taches/cc1.md", tache_md(statut="cloture", titre="cc1"))
    _monde(client, vault, racine, {"cc1": hier}, vo=("a-faire", "2026-11-01"))
    ids = [x["tache"] for x in client.get("/api/compagnon/instantane").json()["recentes"]]
    assert "vo" in ids and "cc1" not in ids


# --- INV-RECENT-3 : fenêtre `[recents] jours` ---

def _age(racine, nom, jours):
    """Fiche `recent` dont la création et la dernière écriture remontent à `jours` jours."""
    d = dt.datetime.now() - dt.timedelta(days=jours)
    f = racine / f"Projets/C1-Alpha/taches/{nom}.md"
    ecrire(racine, f"Projets/C1-Alpha/taches/{nom}.md", tache_md(titre=nom, extra=f"etiquettes: [recent]\ncreated: {d.date()}\nupdated: {d.date()}\n"))
    os.utime(f, (d.timestamp(), d.timestamp()))
    return f


def _presentes(client, vault):
    vault._index = None
    return {x["id"] for x in client.get("/api/etiquettes/recent/vue").json()["taches"]}


def test_tache_creee_il_y_a_2_jours_reste_dans_recent(client, vault, racine):
    _age(racine, "r2j", 2)
    assert "r2j" in _presentes(client, vault)


def test_tache_sans_activite_depuis_4_jours_sort_de_recent_mais_reste_dans_l_arbre(client, vault, racine):
    _age(racine, "r4j", 4)
    assert "r4j" not in _presentes(client, vault)
    assert "r4j" in vault.index()[0]
    assert client.get("/api/taches/r4j").status_code == 200
    assert all(x["tache"] != "r4j" for x in client.get("/api/compagnon/instantane").json()["recentes"])


def test_pastille_ne_compte_pas_les_taches_hors_fenetre(client, vault, racine):
    avant = client.get("/api/etat").json()["recent"]
    _age(racine, "r9j", 9)
    vault._index = None
    assert client.get("/api/etat").json()["recent"] == avant


def test_activite_de_l_ia_sur_une_tache_ancienne_la_ramene(client, vault, racine):
    f = _age(racine, "rancien", 10)
    assert "rancien" not in _presentes(client, vault)
    f.write_text(f.read_text(encoding="utf-8") + "\nRésultat du tour.\n", encoding="utf-8")  # mtime = maintenant
    assert "rancien" in _presentes(client, vault)


def test_message_humain_recent_sur_une_tache_ancienne_la_ramene(client, vault, racine):
    _age(racine, "rhumain", 10)
    assert "rhumain" not in _presentes(client, vault)
    recent.noter_humain(client.app.state.moteur, "rhumain")
    assert "rhumain" in _presentes(client, vault)


def test_reglage_a_7_jours_garde_une_tache_de_4_jours(client, vault, racine, config):
    _age(racine, "r4j", 4)
    config.recents.jours = 7
    assert "r4j" in _presentes(client, vault)


def test_duree_hors_bornes_refusee():
    from goldenbrain.config_recents import ConfigRecents
    assert ConfigRecents().jours == 3
    with pytest.raises(ValueError):
        ConfigRecents(jours=0)


# --- INV-RECENT-1 / INV-RECENT-3 : une discussion parente (conversation de conteneur ou tâche mère) reste suivie ---

def test_conversation_de_pilotage_sans_sous_tache_ne_pose_pas_recent(vault, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/conv.md", tache_md(extra="nature: pilotage\n", titre="Conv"))
    vault._index = None
    recent.entrer(vault, "conv")
    assert mots(vault, "conv") == []


def test_conversation_de_pilotage_avec_sous_tache_pose_recent(vault, racine):
    ecrire(racine, "Projets/C1-Alpha/taches/conv.md", tache_md(extra="nature: pilotage\n", titre="Conv"))
    ecrire(racine, "Projets/C1-Alpha/taches/fille.md", tache_md(extra='parent: "[[conv]]"\n', titre="Fille"))
    vault._index = None
    recent.entrer(vault, "conv")
    assert mots(vault, "conv") == ["recent"]


def test_mere_reste_dans_recent_tant_qu_une_sous_tache_recoit_des_messages(client, vault, racine):
    _age(racine, "mere", 10)
    assert "mere" not in _presentes(client, vault)
    recent.noter_humain(client.app.state.moteur, "enfant")
    assert "mere" in _presentes(client, vault)
    assert client.get("/api/etat").json()["recent"] == 1
