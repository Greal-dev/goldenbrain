"""Appairage d'un téléphone confirmé depuis Telegram (INV-APPAIRAGE-2), contre le faux serveur Telegram :
`/appairer` rend le lien sans code ; la demande d'accès part avec Autoriser / Refuser, sans secret ; le
téléphone n'est appairé qu'après le bouton, une seule fois, depuis son adresse, avant l'échéance."""

import json

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, appareils, telegram
from orchestrateur.config import ConfigDistant, ConfigExecuteurs, ConfigTelegram
from test_appareils import DISTANT, ECOUTE, LOCAL, H, Horloge
from test_moteur import executer, moteur
from test_telegram import CHAT, TRANSFERE, _bouton, tg  # noqa: F401 (tg : fixture du faux Telegram)


def ouvrir(config, ouvert=True):
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE if ouvert else "")
    config.distant = ConfigDistant(appareils=ouvert)


# --- /appairer : le lien de la page, jamais un code ------------------------------------------------

def connecteur(config, vault, faux, ouvert=True):
    ouvrir(config, ouvert)

    async def scenario():
        c = telegram.Connecteur(moteur(config, vault, faux))
        c.appareils = appareils.Appareils(config.donnees)
        return c
    return executer(scenario())


def test_appairer_rend_le_lien_sans_code_ni_assistant(config, vault, faux, tg):
    c = connecteur(config, vault, faux)
    tg.message(1, text="/appairer Tablette")
    executer(c.relever())
    texte = tg.envoyes[-1]["text"]
    assert texte.endswith(f"{DISTANT}/appairer.html") and "#" not in texte
    assert not c.appareils._codes and not c.appareils._demandes
    assert not faux.lances and not c.etat.get("tache_tri")  # ni l'assistant ni une tâche


def test_appairer_hors_liste_blanche_ou_transfere_ne_rend_pas_le_lien(config, vault, faux, tg):
    c = connecteur(config, vault, faux)
    tg.message(1, chat="777", text="/appairer")
    tg.message(2, text="/appairer", **TRANSFERE)
    executer(c.relever())
    assert not any("appairer.html" in e.get("text", "") for e in tg.envoyes)


def test_appairer_sans_acces_distant_le_dit(config, vault, faux, tg):
    c = connecteur(config, vault, faux, ouvert=False)
    tg.message(1, text="/appairer")
    executer(c.relever())
    assert "pas ouvert" in tg.envoyes[-1]["text"] and "appairer.html" not in tg.envoyes[-1]["text"]


# --- demande d'accès depuis le téléphone, tranchée sur Telegram ------------------------------------

@pytest.fixture
def app(config, vault, faux, tg):
    ouvrir(config)
    a = api.creer_app(config, moteur(config, vault, faux))
    a.state.appareils.horloge = Horloge()
    return a  # TestClient sans `with` : le connecteur ne lit pas Telegram en fond, le test relève lui-même


def demander(app, nom="Pixel", client=None):
    tel = TestClient(app, base_url=DISTANT, **({"client": client} if client else {}))
    r = tel.post("/api/appareils/demande", json={"nom": nom}, headers=H)
    return tel, r


def cliquer(app, tg, uid, accord, message, chat=CHAT):
    ident = message["reply_markup"]["inline_keyboard"][0][0]["callback_data"].rsplit(":", 1)[1]
    _bouton(tg, uid, f"appareil:{accord}:{ident}", message["message_id"], chat=chat)
    executer(app.state.telegram.relever())
    return [p for m, p in tg.requetes if m == "answerCallbackQuery"][-1]["text"]


def test_demande_autorisee_sur_telegram_appaire_le_telephone_une_fois(app, tg):
    tel, r = demander(app)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["nom"] == "Pixel" and d["ip"] == "testclient" and d["valide_s"] == 120
    msg = tg.envoyes[-1]
    assert msg["chat_id"] == CHAT and "Pixel" in msg["text"] and "testclient" in msg["text"]
    assert [b["text"] for b in msg["reply_markup"]["inline_keyboard"][0]] == ["Autoriser", "Refuser"]
    assert d["secret"] not in json.dumps(tg.requetes)  # jamais de secret sur Telegram
    assert d["secret"] not in json.dumps(app.state.appareils.journal)
    attente = tel.post("/api/appareils/echange", json={"code": d["secret"]}, headers=H)
    assert attente.status_code == 202 and "set-cookie" not in attente.headers
    assert tel.get("/api/arbre").status_code == 401  # pas encore appairé
    assert cliquer(app, tg, 1, "oui", msg).startswith("Accès autorisé")
    assert [p["text"] for m, p in tg.requetes if m == "editMessageText"][-1].startswith("Accès autorisé")
    r = tel.post("/api/appareils/echange", json={"code": d["secret"]}, headers=H)
    assert r.status_code == 200 and "httponly" in r.headers["set-cookie"].lower()
    assert tel.get("/api/arbre").status_code == 200
    assert TestClient(app, base_url=DISTANT).post(
        "/api/appareils/echange", json={"code": d["secret"]}, headers=H).status_code == 400  # usage unique
    assert "inconnue" in cliquer(app, tg, 2, "oui", msg)  # le bouton ne sert qu'une fois
    genres = [e["genre"] for e in app.state.appareils.journal]
    assert genres[-3:] == ["autorisation", "appairage", "appairage refusé"] and "demande" in genres


def test_demande_refusee_n_appaire_rien(app, tg):
    tel, r = demander(app)
    assert cliquer(app, tg, 1, "non", tg.envoyes[-1]).startswith("Accès refusé")
    r = tel.post("/api/appareils/echange", json={"code": r.json()["secret"]}, headers=H)
    assert r.status_code == 400 and "refusé" in r.json()["detail"]
    assert not app.state.appareils.appareils


def test_bouton_d_une_autre_discussion_ou_d_un_autre_message_ne_tranche_pas(app, tg):
    tel, r = demander(app)
    msg = tg.envoyes[-1]
    cliquer(app, tg, 1, "oui", msg, chat="777")
    assert "inconnue" in cliquer(app, tg, 2, "oui", {**msg, "message_id": msg["message_id"] + 1})
    assert tel.post("/api/appareils/echange", json={"code": r.json()["secret"]}, headers=H).status_code == 202


def test_demande_expiree_n_appaire_plus(app, tg):
    tel, r = demander(app)
    app.state.appareils.horloge.t += 121
    assert "inconnue" in cliquer(app, tg, 1, "oui", tg.envoyes[-1])
    assert tel.post("/api/appareils/echange", json={"code": r.json()["secret"]}, headers=H).status_code == 400


def test_secret_presente_d_une_autre_adresse_refuse(app, tg):
    _, r = demander(app)
    cliquer(app, tg, 1, "oui", tg.envoyes[-1])
    autre = TestClient(app, base_url=DISTANT, client=("100.64.0.9", 1))
    assert autre.post("/api/appareils/echange", json={"code": r.json()["secret"]}, headers=H).status_code == 400
    assert not app.state.appareils.appareils


def test_demandes_limitees_et_journalisees(app, tg):
    for _ in range(appareils.DEMANDES_MAX):
        assert demander(app)[1].status_code == 200
    _, r = demander(app)
    assert r.status_code == 429 and app.state.appareils.journal[-1]["genre"] == "refus"
    assert len(tg.envoyes) == appareils.DEMANDES_MAX


def test_demande_sans_telegram_relie_refusee_sans_rien_ouvrir(app, tg):
    app.state.telegram.cfg = ConfigTelegram(actif=False, discussions=[CHAT])
    _, r = demander(app)
    assert r.status_code == 409 and not app.state.appareils._demandes and not tg.envoyes


def test_demande_reservee_au_telephone_jamais_au_poste_ni_a_un_agent(app, tg):
    poste = TestClient(app, base_url=LOCAL)
    assert poste.post("/api/appareils/demande", json={"nom": "x"}, headers=H).status_code == 403
    agent = TestClient(app, base_url=DISTANT)
    r = agent.post("/api/appareils/demande", json={"nom": "x"}, headers={**H, "X-Orch-Tache": "une-tache"})
    assert r.status_code == 403 and not tg.envoyes
    _, r = demander(app, client=(ECOUTE, 1))  # le poste par sa propre adresse privée, sans en-tête d'agent
    assert r.status_code == 403 and not tg.envoyes


def test_envoi_telegram_manque_ne_laisse_ni_demande_ni_creneau(app, tg):
    tg.pannes = 50  # Telegram injoignable, nouvelles tentatives comprises
    for _ in range(appareils.DEMANDES_PAR_FENETRE + 1):
        assert demander(app)[1].status_code == 409
    tg.pannes = 0
    assert not app.state.appareils._demandes and demander(app)[1].status_code == 200


def test_nom_choisi_ne_peut_imiter_le_message(app, tg):
    _, r = demander(app, nom="Pixel\n« iPhone »‮ depuis 100.1.1.1")
    assert r.json()["nom"] == "Pixel iPhone depuis 100.1.1.1" and "\n" not in tg.envoyes[-1]["text"].split("»")[0]
