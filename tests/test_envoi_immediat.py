"""« Envoyer maintenant » (INV-ENVOI-1) : une tâche qui tourne depuis des heures se relance à
l'écrit, sans attendre la fin du tour ; la file suit, rien n'est perdu, un agent ne peut pas le faire."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, envoi_immediat, fil
from goldenbrain.harnais import Evenement
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Conflit
from conftest import scenario_ok

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
MENTION = "(L'utilisateur a interrompu le tour précédent pour dire :)"


async def attendre(predicat):
    for _ in range(500):
        if predicat():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("condition jamais atteinte")


async def finir(m: Moteur):
    for _ in range(50):
        await asyncio.sleep(0.01)
        if all(b.done() for b in m.boucles.values()):
            return
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)


async def tour_long(m: Moteur, vault, faux):
    """Un tour bloqué dans la session s-9 ; les tours suivants se terminent normalement."""
    faux.scenario = [Evenement("session", session="s-9"), "attendre"]
    m.soumettre("mere", "long travail", humain=True)
    await attendre(lambda: vault.tache("mere").fm.get("session") == "s-9")
    faux.scenario = scenario_ok(session="s-9")


def sans_fantome(m: Moteur):
    assert m.tours == {} and m.actifs == {} and "mere" not in m.interrompus
    assert m.etat_de("mere") == "inactif"


def test_tour_en_cours_interrompu_puis_repris_dans_la_meme_session(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        await envoi_immediat.envoyer_maintenant(m, "mere", "change de cap")
        await finir(m)
        return m
    m = asyncio.run(scenario())
    assert len(faux.arrets) >= 1  # même chemin que « Arrêter »
    assert len(faux.lances) == 2
    second = faux.lances[1]
    assert second["session"] == "s-9"  # même conversation
    assert MENTION in second["message"]
    assert second["message"].index(MENTION) < second["message"].index("change de cap")
    sans_fantome(m)


def test_messages_en_file_conserves_derriere_le_message_immediat(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        m.soumettre("mere", "deux", humain=True)
        m.soumettre("mere", "trois", humain=True)
        await envoi_immediat.envoyer_maintenant(m, "mere", "urgent")
        assert [e.texte for e in m.files["mere"]][1:] == ["deux", "trois"]
        await finir(m)
        return m
    m = asyncio.run(scenario())
    messages = [x["message"] for x in faux.lances[1:]]
    assert len(messages) == 3
    assert "urgent" in messages[0] and messages[1].endswith("deux") and messages[2].endswith("trois")
    sans_fantome(m)


def test_sans_tour_envoyer_maintenant_equivaut_a_envoyer(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await envoi_immediat.envoyer_maintenant(m, "mere", "bonjour")
        await finir(m)
    asyncio.run(scenario())
    assert len(faux.lances) == 1 and MENTION not in faux.lances[0]["message"]


def test_arret_en_echec_le_message_part_quand_meme(config, vault, faux, monkeypatch):
    monkeypatch.setattr(envoi_immediat, "DELAI_ARRET_S", 0.05)
    echecs = []

    async def arreter_rate(self):
        if not echecs:
            echecs.append(1)
            raise RuntimeError("processus introuvable")
        self.stop.set()
    monkeypatch.setattr(faux, "arreter", arreter_rate)

    async def scenario():
        faux.liberer = asyncio.Event()
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        await envoi_immediat.envoyer_maintenant(m, "mere", "urgent")
        faux.liberer.set()  # l'ancien tour finit enfin de lui-même
        await attendre(lambda: len(faux.lances) == 2)
        await finir(m)
        return m
    m = asyncio.run(scenario())
    assert echecs and "urgent" in faux.lances[1]["message"]
    sans_fantome(m)


def test_session_perdue_repli_en_conversation_neuve_sans_perte(config, vault, faux, monkeypatch):
    lancer = faux.lancer

    async def lancer_sans_session(self, message, *, session, **kw):
        if session == "s-9" and len(type(self).lances) >= 1:
            type(self).lances.append({"message": message, "session": session})
            yield Evenement("erreur", texte="No conversation found with session ID: s-9")
            return
        async for ev in lancer(self, message, session=session, **kw):
            yield ev
    monkeypatch.setattr(faux, "lancer", lancer_sans_session)

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        await envoi_immediat.envoyer_maintenant(m, "mere", "urgent")
        await finir(m)
        return m
    m = asyncio.run(scenario())
    dernier = faux.lances[-1]
    assert dernier["session"] is None and "urgent" in dernier["message"]  # INV-SESSION-1
    sans_fantome(m)


def test_terminal_ouvert_refuse_sans_rien_arreter(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        m.natif.ouverts["mere"] = {"depuis": "2026-12-02T10:00:00", "moteur": "faux"}
        with pytest.raises(Conflit):
            await envoi_immediat.envoyer_maintenant(m, "mere", "urgent")
        assert faux.arrets == [] and "mere" in m.tours
        m.natif.ouverts.clear()
        await m.arreter("mere")
        await finir(m)
    asyncio.run(scenario())


@pytest.fixture
def client(config, vault, faux):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url=BASE) as c:
        yield c


def test_un_agent_ne_peut_pas_interrompre(client, faux):
    r = client.post("/api/taches/mere/messages", headers=H, json={"texte": "x", "de": "autre", "maintenant": True})
    assert r.status_code == 403
    r = client.post("/api/taches/mere/messages", headers={**H, "X-Orch-Tache": "autre"},
                    json={"texte": "x", "maintenant": True})
    assert r.status_code == 403
    assert faux.lances == []


def test_option_maintenant_par_l_api_sans_tour(client, faux):
    r = client.post("/api/taches/mere/messages", headers=H, json={"texte": "bonjour", "maintenant": True})
    assert r.status_code == 202 and r.json()["etat_execution"] in ("en_file", "en_cours")


def test_mention_partie_au_harnais_mais_absente_de_l_affichage(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        await envoi_immediat.envoyer_maintenant(m, "mere", "change de cap")
        await finir(m)
    asyncio.run(scenario())
    envoye = faux.lances[1]["message"]
    assert MENTION in envoye  # le modèle la reçoit
    vus = [x for x in fil.classer([{"role": "utilisateur", "texte": envoye, "outils": []}], "mere") if not x["etape"]]
    assert [x["texte"] for x in vus] == ["change de cap"] and vus[0]["interrompu"]


def test_arret_demande_efface_au_depart_du_tour_suivant(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        await tour_long(m, vault, faux)
        await envoi_immediat.envoyer_maintenant(m, "mere", "change de cap")
        await finir(m)
        return m
    m = asyncio.run(scenario())
    assert [i["cause"] for i in m.incidents.liste if i["tache"] == "mere"] == ["arret"]  # tracé dans la vue Incidents
    assert m.incidents.dernier("mere") is None  # mais plus dans le bandeau ni l'en-tête


def test_message_d_agent_renvoye_livre_une_seule_fois(client, monkeypatch):
    # INV-DIRE-1 : le client a renvoyé le même message (délai > 30 s) ; la tâche ne le reçoit qu'une fois
    appels = []
    original = Moteur.soumettre
    monkeypatch.setattr(Moteur, "soumettre", lambda self, *a, **k: appels.append(a[1]) or original(self, *a, **k))
    corps = {"texte": "bonjour", "de": "autre"}
    entetes = {**H, "X-Orch-Tache": "autre"}
    assert client.post("/api/taches/mere/messages", headers=entetes, json=corps).status_code == 202
    assert client.post("/api/taches/mere/messages", headers=entetes, json=corps).status_code == 202
    assert appels == ["bonjour"]


def test_messages_d_agent_differents_livres_chacun(client, monkeypatch):
    appels = []
    original = Moteur.soumettre
    monkeypatch.setattr(Moteur, "soumettre", lambda self, *a, **k: appels.append(a[1]) or original(self, *a, **k))
    entetes = {**H, "X-Orch-Tache": "autre"}
    client.post("/api/taches/mere/messages", headers=entetes, json={"texte": "bonjour", "de": "autre"})
    client.post("/api/taches/mere/messages", headers=entetes, json={"texte": "au revoir", "de": "autre"})
    assert appels == ["bonjour", "au revoir"]


def test_doublon_expire_apres_la_fenetre(client, monkeypatch):
    appels = []
    original = Moteur.soumettre
    monkeypatch.setattr(Moteur, "soumettre", lambda self, *a, **k: appels.append(a[1]) or original(self, *a, **k))
    temps = [1000.0]
    monkeypatch.setattr(envoi_immediat.time, "monotonic", lambda: temps[0])
    entetes = {**H, "X-Orch-Tache": "autre"}
    corps = {"texte": "bonjour", "de": "autre"}
    client.post("/api/taches/mere/messages", headers=entetes, json=corps)
    temps[0] += envoi_immediat.DUPLICATE_WINDOW_S + 1
    client.post("/api/taches/mere/messages", headers=entetes, json=corps)
    assert appels == ["bonjour", "bonjour"]
