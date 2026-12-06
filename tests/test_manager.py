"""Volet « manager » (INV-MANAGER-1) : un message du volet arrive à l'assistant comme instruction ;
un geste sensible attend Confirmer ; le fil est commun avec Telegram ; le volet marche sans Telegram."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api
from orchestrateur.config import ConfigTelegram
from orchestrateur.harnais import Evenement
from orchestrateur.vault import Conflit
from orchestrateur.moteur import Moteur
from conftest import FauxHarnais, scenario_ok
from test_telegram import _bouton, relever, tg  # noqa: F401 (fixture)


def _sans_telegram(config):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")


def test_message_du_volet_arrive_a_l_assistant_comme_instruction_sans_telegram(config, vault, faux):
    _sans_telegram(config)

    async def scenario(c):
        c.fil.instruction("Qu'est-ce qui m'attend ?")

    c, _ = relever(config, vault, faux, scenario)
    lance = faux.lances[-1]
    assert lance["env"]["ORCH_TACHE"] == c.etat["tache_tri"]
    assert "[Instruction du volet]\n[instruction] Qu'est-ce qui m'attend ?" in lance["message"]
    assert "Tu es l'assistant de l'utilisateur" in lance["message"]
    assert [(m["de"], m["canal"]) for m in c.fil.etat["messages"]] == [("vous", "volet")]


def test_reponse_et_geste_sans_telegram_attendent_confirmer_dans_le_volet(config, vault, faux):
    _sans_telegram(config)

    async def scenario(c):
        c.fil.instruction("Passe la mère en bloqué")
        await c.question(c.etat["tache_tri"], "Je la passe en bloqué ?", vise="mere", geste="statut=bloque")
        m = c.fil.etat["messages"][-1]
        assert m["de"] == "manager" and m["texte"].startswith("Je la passe en bloqué ?\n→ Mère")
        assert [b["data"] for b in m["boutons"]] == ["confirmer", "annuler"]
        assert vault.tache("mere").statut == "a-faire"  # rien avant le bouton
        c.fil.bouton(m["n"], "confirmer")
        with pytest.raises(Conflit):
            c.fil.bouton(m["n"], "confirmer")  # un bouton ne sert qu'une fois

    c, _ = relever(config, vault, faux, scenario)
    assert vault.tache("mere").statut == "bloque"
    assert c.fil.etat["messages"][-1]["issue"] == "Fait : statut = bloque"
    assert "[Geste Telegram] Confirmé par l'utilisateur : statut de mere" in faux.lances[-1]["message"]


def test_fil_commun_avec_telegram_et_bouton_consomme_une_fois(config, vault, faux, tg):
    async def scenario(c):
        tg.message(1, text="Où en est la mère ?")
        await c.relever()

    async def volet(c):
        c.fil.instruction("Et sa priorité ?")

    async def geste(c):
        await c.question(c.etat["tache_tri"], "Priorité haute ?", vise="mere", geste="priorite=haute")
        bot = tg.envoyes[-1]
        assert bot["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "confirmer"
        n = c.fil.etat["messages"][-1]["n"]
        _bouton(tg, 2, "confirmer", bot["message_id"])  # confirmé sur Telegram…
        await c.relever()
        with pytest.raises(Conflit):
            c.fil.bouton(n, "confirmer")  # …le volet ne l'applique pas une seconde fois

    c, _ = relever(config, vault, faux, scenario, volet, geste)
    tri = c.etat["tache_tri"]
    assert {lance["env"]["ORCH_TACHE"] for lance in faux.lances} == {tri}  # une seule conversation
    assert "Tu es l'assistant" not in faux.lances[1]["message"]  # même conversation, consigne non redite
    fil = [(m["de"], m["canal"], m["texte"].split("\n")[0]) for m in c.fil.etat["messages"]]
    assert fil == [("vous", "telegram", "Où en est la mère ?"), ("vous", "volet", "Et sa priorité ?"),
                   ("manager", "systeme", "Priorité haute ?")]
    assert c.fil.etat["messages"][-1]["issue"] == "Fait : priorite = haute"
    assert str(vault.tache("mere").fm.get("priorite")) == "haute"


def test_nouveau_depuis_le_volet_ouvre_un_fil_neuf(config, vault, faux):
    _sans_telegram(config)

    async def scenario(c):
        c.fil.instruction("Bonjour")

    async def nouveau(c):
        c.fil.instruction("/nouveau")

    c, _ = relever(config, vault, faux, scenario, nouveau)
    assert not vault.tache(c.etat["tache_tri"]).fm.get("session")
    assert c.fil.etat["messages"][-1]["texte"].startswith("Fil neuf ouvert")
    assert len(faux.lances) == 1  # /nouveau ne lance aucun tour


def test_api_du_volet(config, vault, faux):
    _sans_telegram(config)
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url="http://127.0.0.1:8399") as client:
        _essai_api(client)


def _essai_api(client):
    h = {"X-Orchestrateur": "1"}
    lu0 = client.get("/api/manager").json()
    assert {k: lu0[k] for k in ("messages", "tache", "en_cours", "telegram", "auto", "harnais", "modele")} == {
        "messages": [], "tache": None, "en_cours": False, "telegram": False, "auto": True, "harnais": "", "modele": ""}
    assert client.post("/api/manager/message", json={"texte": "Bonjour"}).status_code == 403  # INV-API-1
    assert client.post("/api/manager/message", json={"texte": "  "}, headers=h).status_code == 400
    r = client.post("/api/manager/message", json={"texte": "Bonjour"}, headers=h)
    assert r.status_code == 200 and r.json()["de"] == "vous"
    lu = client.get("/api/manager").json()
    # la réponse finale du tour factice (« je lis ») peut déjà suivre (INV-MANAGER-2)
    assert lu["tache"] and lu["auto"] is True and [m["texte"] for m in lu["messages"]][:1] == ["Bonjour"]
    assert client.post("/api/manager/bouton", json={"n": 1, "choix": "confirmer"}, headers=h).status_code == 409


def test_changer_moteur_du_manager_mode_automatique_et_refus_agent(config, vault, faux):
    _sans_telegram(config)
    autre = type("Autre", (FauxHarnais,), {"scenario": scenario_ok("s-2"), "lances": [], "arrets": [], "liberer": None})
    config.harnais = {"faux": {"modeles": ["m-a"], "familles": {"rapide": "m-a", "sonnet": "m-a", "opus": "m-a"}},
                      "autre": {"modeles": ["m-b"], "familles": {"rapide": "m-b", "sonnet": "m-b", "opus": "m-b"}}}
    config.credits = {f: ["faux", "autre"] for f in config.credits}
    m = Moteur(config, vault, {"faux": faux, "autre": autre})
    with TestClient(api.creer_app(config, m), base_url="http://127.0.0.1:8399") as client:
        h = {"X-Orchestrateur": "1"}
        # Un agent ne peut pas changer le moteur du manager (INV-MANAGER-1).
        r = client.post("/api/manager/moteur", json={"harnais": "autre", "modele": "m-b"},
                        headers={**h, "X-Orch-Tache": "mere"})
        assert r.status_code == 409 and "un agent ne change pas le moteur" in r.text
        # Avant même le premier message, un choix fixe crée la tâche permanente et désactive `auto`.
        r = client.post("/api/manager/moteur", json={"harnais": "autre", "modele": "m-b"}, headers=h)
        assert r.status_code == 200
        d = r.json()
        assert d["tache"] and d["auto"] is False and d["harnais"] == "autre" and d["modele"] == "m-b"
        t = vault.tache(d["tache"])
        assert t.fm["harnais"] == "autre" and t.fm["modele"] == "m-b"
        # Relu identique par GET /api/manager.
        lu = client.get("/api/manager").json()
        assert lu["auto"] is False and lu["harnais"] == "autre" and lu["modele"] == "m-b"
        # Activer « Automatique » quand `faux` (prioritaire) est épuisé : bascule sur `autre` avec retour prévu vers `faux`.
        m.quota.noter("faux", "usage limit, retry in 2 hours")
        ra = client.post("/api/manager/moteur", json={"auto": True}, headers=h)
        assert ra.status_code == 200 and ra.json()["auto"] is True and ra.json()["harnais"] == ""
        assert "autre" in ra.json()["effectif"]
        ta = vault.tache(d["tache"])
        assert ta.fm["harnais"] == "autre" and ta.fm["harnais_origine"] == "faux" and not ta.fm.get("moteur_impose")
        # Harnais inconnu refusé (400).
        assert client.post("/api/manager/moteur", json={"harnais": "inconnu", "modele": ""}, headers=h).status_code == 400


def test_changer_moteur_du_manager_en_pause_quota_le_reveille_aussitot(config, vault, faux):
    import asyncio

    _sans_telegram(config)
    faux.scenario = [Evenement("session", session="s-1"),
                     Evenement("erreur", texte="You've hit your weekly limit · resets 4pm (Europe/Paris) · out of usage credits")]
    autre = type("Autre", (FauxHarnais,), {"scenario": scenario_ok("s-2"), "lances": [], "arrets": [], "liberer": None})
    config.harnais = {"faux": {"modeles": ["m-a"]}, "autre": {"modeles": ["m-b"]}}
    m = Moteur(config, vault, {"faux": faux, "autre": autre})
    app = api.creer_app(config, m)
    with TestClient(app, base_url="http://127.0.0.1:8399") as client:
        h = {"X-Orchestrateur": "1"}
        # Imposer `faux` sur le manager, puis envoyer un message : il tombe en pause de quota.
        r0 = client.post("/api/manager/moteur", json={"harnais": "faux", "modele": "m-a"}, headers=h)
        tri = r0.json()["tache"]
        client.post("/api/manager/message", json={"texte": "Relance"}, headers=h)
        client.portal.call(lambda: asyncio.gather(*m.boucles.values(), return_exceptions=True))
        assert tri in m.reveils and not client.get("/api/manager").json()["en_cours"]
        # Changer le moteur vers `autre` depuis le volet réveille aussitôt le message sur `autre`.
        r1 = client.post("/api/manager/moteur", json={"harnais": "autre", "modele": "m-b"}, headers=h)
        assert r1.status_code == 200
        client.portal.call(lambda: asyncio.gather(*m.boucles.values(), return_exceptions=True))
        assert len(autre.lances) == 1 and tri not in m.reveils


def _app(config, vault, faux):
    return TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399")


def test_bouton_presse_par_un_agent_est_refuse_et_le_geste_non_applique(config, vault, faux, monkeypatch):
    _sans_telegram(config)
    appels = []
    monkeypatch.setattr("orchestrateur.manager.Fil.bouton", lambda self, n, choix: appels.append((n, choix)))
    with _app(config, vault, faux) as client:
        r = client.post("/api/manager/bouton", json={"n": 1, "choix": "confirmer"},
                        headers={"X-Orchestrateur": "1", "X-Orch-Tache": "mere"})
    assert r.status_code == 409 and "un agent ne presse pas les boutons" in r.text
    assert appels == []


def test_bouton_n_nul_est_refuse_par_la_validation(config, vault, faux):
    _sans_telegram(config)
    with _app(config, vault, faux) as client:
        r = client.post("/api/manager/bouton", json={"n": 0, "choix": "confirmer"}, headers={"X-Orchestrateur": "1"})
    assert r.status_code == 400  # le garde de validation de l'API traduit 422 en 400


def test_soumettre_qui_leve_laisse_le_fil_inchange_et_garde_le_resume(config, vault, faux, monkeypatch):
    _sans_telegram(config)

    async def scenario(c):
        c.etat["resume"] = "R"
        monkeypatch.setattr(c.moteur, "soumettre", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("panne")))
        with pytest.raises(RuntimeError):
            c.fil.instruction("Bonjour")
        assert c.fil.etat["messages"] == [] and c.etat["resume"] == "R"

    relever(config, vault, faux, scenario)
