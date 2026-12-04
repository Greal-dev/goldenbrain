"""Commandes du composeur : registre, `/rex` vers la tâche de développement, refus d'un agent (INV-COMMANDES-1)."""

import time

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, commandes
from orchestrateur.moteur import Moteur

H = {"X-Orchestrateur": "1"}
BASE = "http://127.0.0.1:8399"


@pytest.fixture
def client(config, vault, faux):
    config.commandes.rex_tache = "enfant"  # la « tâche de développement » du vault de test
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE) as c:
        yield c


def lancer(c, nom, texte, source="mere", **entetes):
    return c.post(f"/api/commandes/{nom}", json={"source": source, "texte": texte}, headers={**H, **entetes})


def attendre_inactif(c, ident):
    for _ in range(300):
        if c.get(f"/api/taches/{ident}").json()["etat_execution"] == "inactif":
            return
        time.sleep(0.01)
    raise AssertionError("tour non terminé")


def test_liste_des_commandes_localisee(client):
    liste = client.get("/api/commandes").json()
    assert [c["nom"] for c in liste] == ["rex"]
    assert liste[0]["description"] and liste[0]["confirmation"]


def test_rex_depose_le_message_dans_la_tache_cible_et_pas_dans_la_source(client, faux):
    r = lancer(client, "rex", "le menu se ferme mal")
    assert r.status_code == 200 and r.json() == {"tache": "enfant", "titre": "Enfant"}
    attendre_inactif(client, "enfant")
    assert len(faux.lances) == 1
    assert faux.lances[0]["message"] == "REX depuis [[mere]] (« Mère ») : le menu se ferme mal"
    assert client.get("/api/taches/mere/conversation").json() == []
    assert client.get("/api/taches/mere").json()["etat_execution"] == "inactif"


@pytest.mark.parametrize("reglage", ["", "fantome"])
def test_rex_non_regle_ou_cible_introuvable_refuse_en_409(client, faux, reglage):
    client.app.state.moteur.config.commandes.rex_tache = reglage
    r = lancer(client, "rex", "bug")
    assert r.status_code == 409 and "rex_tache" in r.json()["detail"]
    assert faux.lances == []


@pytest.mark.parametrize("texte", ["", "  \n "])
def test_rex_sans_texte_refuse_en_400(client, faux, texte):
    assert lancer(client, "rex", texte).status_code == 400
    assert faux.lances == []


@pytest.mark.parametrize("entete", [{"X-Orch-Tache": "enfant"}, {"X-Orch-Jeton": "jeton-agent"}])
def test_commandes_refusees_a_un_agent(client, faux, entete):
    assert lancer(client, "rex", "x", **entete).status_code == 403
    assert client.get("/api/commandes", headers=entete).status_code == 403
    assert faux.lances == []


def test_commande_inconnue_ou_source_inconnue(client, faux):
    assert lancer(client, "nexistepas", "x").status_code == 404
    assert lancer(client, "rex", "x", source="fantome").status_code == 404
    assert faux.lances == []


def test_ajouter_une_commande_ne_demande_qu_une_entree_de_table(client, monkeypatch):
    monkeypatch.setitem(commandes.COMMANDES, "ping", commandes.Commande(
        "commandes.rex_description", "commandes.rex_confirmation", lambda m, s, t: {"echo": t}))
    assert lancer(client, "ping", "a").json() == {"echo": "a"}
    assert {c["nom"] for c in client.get("/api/commandes").json()} == {"rex", "ping"}


# --- INV-COMMANDES-2 : commandes du harnais de la tâche -------------------------------------------------------------

def _skill(maison, nom, description):
    d = maison / ".claude" / "skills" / nom
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {nom}\ndescription: {description}\n---\nCorps.\n", encoding="utf-8")


def test_menu_d_une_tache_claude_ajoute_ses_commandes_et_les_skills_du_poste(client, tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_ACCUEIL_HOME", str(tmp_path / "poste"))
    _skill(tmp_path / "poste", "competence-a", "Fait A.")
    _skill(tmp_path / "poste", "rex", "Homonyme : la commande GoldenBrain prime.")
    client.app.state.moteur.vault.modifier("mere", {"harnais": "claude"})
    liste = client.get("/api/commandes?tache=mere").json()
    assert [(c["groupe"], c["nom"]) for c in liste] == [("goldenbrain", "rex")] + [
        ("claude", n) for n in ("goal", "compact", "context", "review", "security-review", "init", "competence-a")]
    goal = next(c for c in liste if c["nom"] == "goal")
    assert goal["argument"] == "<condition> | clear" and goal["description"] and goal["section"] == "Claude Code"
    assert liste[0]["section"] == "GoldenBrain"


def test_harnais_sans_commandes_connues_ne_liste_que_goldenbrain(client):
    assert [c["nom"] for c in client.get("/api/commandes?tache=mere").json()] == ["rex"]  # harnais factice


def test_une_commande_du_harnais_n_est_pas_interceptee_par_le_serveur(client, faux):
    assert lancer(client, "goal", "finir").status_code == 404
    assert faux.lances == []


def test_goal_part_au_harnais_sans_rien_devant(client, faux, monkeypatch):
    from orchestrateur import pilotage
    monkeypatch.setattr(pilotage, "TACHES_MERES", True)  # « mere » a une enfant : ses messages ordinaires sont amorcés
    monkeypatch.setitem(commandes.HARNAIS, "faux", {"goal": ("commandes.claude_goal", "<condition> | clear")})
    for texte in ("/goal tous les tests passent", "ordinaire"):
        assert client.post("/api/taches/mere/messages", headers=H, json={"texte": texte}).status_code < 300
        attendre_inactif(client, "mere")
    assert faux.lances[0]["message"] == "/goal tous les tests passent"
    assert faux.lances[1]["message"].startswith("[Pilotage de") and faux.lances[1]["message"].endswith("ordinaire")


def test_reconnaissance_d_une_commande_native(monkeypatch):
    monkeypatch.setitem(commandes.HARNAIS, "faux", {"goal": ("commandes.claude_goal", "")})
    assert commandes.native("faux", "/goal x") and commandes.native("faux", "/goal")
    assert not commandes.native("faux", "/goals x") and not commandes.native("faux", " /goal x")
    assert not commandes.native("faux", "/rex x") and not commandes.native("codex", "/goal x")
