"""Miroir du fil manager ↔ Telegram (INV-MANAGER-1, INV-MANAGER-2) contre un faux bot local (jamais le vrai) :
chaque flux (a)-(f) paraît dans les deux canaux, une seule fois ; aucune boucle ; Telegram coupé puis rétabli
→ un seul résumé ; message long découpé ; discussion hors liste blanche jamais reproduite dans le volet."""

import asyncio
import datetime as dt

import pytest

from orchestrateur import miroir
from orchestrateur.harnais import Evenement
from orchestrateur.config import ConfigTelegram
from orchestrateur.vault import Conflit
from conftest import RENDU
from test_moteur import finir
from test_telegram import CHAT, _bouton, relever, tg  # noqa: F401 (fixture)

DEPUIS = "(depuis GoldenBrain) "


def _fil(c):
    return [(m["de"], m["canal"], m["texte"].split("\n")[0]) for m in c.fil.etat["messages"]]


async def _vider(c):
    await asyncio.sleep(0)  # laisse partir le vidage planifié par `reproduire`
    await miroir.vider(c)


def test_a_message_telegram_dans_le_volet_une_seule_fois(config, vault, faux, tg):
    tg.message(1, text="Où en est la mère ?")

    async def deux_releves(c):
        await c.relever()
        c.etat["offset"] = 0  # relu après une coupure (décalage non persisté) : pas de second exemplaire
        await c.relever()

    c, _ = relever(config, vault, faux, deux_releves)
    assert _fil(c) == [("vous", "telegram", "Où en est la mère ?")]
    assert c.fil.etat["messages"][0]["ref"] == f"{CHAT}:10"


def test_b_d_reponse_de_l_assistant_dans_les_deux_canaux(config, vault, faux, tg):
    tg.message(1, text="Bonjour")

    async def scenario(c):
        await c.relever()
        await c.question(c.tache_tri(), "Bonjour, que puis-je ?")  # (b) réponse à un message Telegram
        c.fil.instruction("Et demain ?")
        await _vider(c)
        await c.question(c.tache_tri(), "Demain : rien.")  # (d) réponse à un message du volet

    c, _ = relever(config, vault, faux, scenario)
    assert _fil(c) == [("vous", "telegram", "Bonjour"), ("manager", "systeme", "Bonjour, que puis-je ?"),
                       ("vous", "volet", "Et demain ?"), ("manager", "systeme", "Demain : rien.")]
    assert [e["text"] for e in tg.envoyes] == ["Bonjour, que puis-je ?", DEPUIS + "Et demain ?", "Demain : rien."]


def test_c_message_du_volet_reproduit_sur_telegram_sans_boucle(config, vault, faux, tg):
    async def scenario(c):
        c.fil.instruction("Relance les travaux")
        await _vider(c)
        envoye = tg.envoyes[-1]
        # Le bot ne relit pas son propre message, même si Telegram le rendait (défense en profondeur).
        tg.majs.append({"update_id": 1, "message": {"message_id": envoye["message_id"], "date": 1763200000,
                                                    "chat": {"id": int(CHAT)}, "from": {"id": 1, "is_bot": True},
                                                    "text": envoye["text"]}})
        await c.relever()

    c, _ = relever(config, vault, faux, scenario)
    assert [e["text"] for e in tg.envoyes] == [DEPUIS + "Relance les travaux"]
    assert _fil(c) == [("vous", "volet", "Relance les travaux")]
    assert len(faux.lances) == 1 and not c.etat.get("sortants")
    assert c.etat["routes"][f"{CHAT}:{tg.envoyes[-1]['message_id']}"] == c.etat["tache_tri"]  # y répondre parle au manager


def test_e_question_d_une_autre_tache_et_sa_reponse_dans_le_volet(config, vault, faux, tg):
    async def scenario(c):
        await c.question("mere", "Quel budget ?")
        tg.message(1, text="500 €", reply_to_message={"message_id": tg.envoyes[-1]["message_id"]})
        await c.relever()

    c, _ = relever(config, vault, faux, scenario)
    assert _fil(c) == [("manager", "systeme", "[Mère] Quel budget ?"), ("vous", "telegram", "500 €")]
    assert faux.lances[-1]["env"]["ORCH_TACHE"] == "mere"


def test_f_compte_rendu_valide_dans_le_volet_tranche_une_seule_fois(config, vault, faux, tg):
    async def scenario(c):
        await c.question("mere", "Enregistré.", boutons=True)
        m = c.fil.etat["messages"][-1]
        assert [b["data"] for b in m["boutons"]] == ["valider", "renvoyer"]  # mêmes boutons que sur Telegram
        c.fil.bouton(m["n"], "valider")
        with pytest.raises(Conflit):
            c.fil.bouton(m["n"], "renvoyer")
        _bouton(tg, 1, "renvoyer", tg.envoyes[-1]["message_id"])  # Telegram ne le tranche pas une seconde fois
        await c.relever()

    c, _ = relever(config, vault, faux, scenario)
    assert vault.tache("mere").statut == "fait" and "attente" not in c.etat
    assert c.fil.etat["messages"][-1]["issue"] == "Tâche validée."
    assert [p["text"] for m_, p in tg.requetes if m_ == "answerCallbackQuery"] == ["Ce compte rendu n'est plus actif."]


def test_f_renvoyer_sur_telegram_puis_remarque_ecrite_dans_le_volet(config, vault, faux, tg):
    async def scenario(c):
        await c.question("mere", "Enregistré.", boutons=True)
        _bouton(tg, 1, "renvoyer", tg.envoyes[-1]["message_id"])
        await c.relever()
        c.fil.instruction("Ajoute le montant")

    c, _ = relever(config, vault, faux, scenario)
    assert faux.lances[-1]["env"]["ORCH_TACHE"] == "mere"
    assert faux.lances[-1]["message"].startswith("[Réponse du volet]\n[instruction] Ajoute le montant")
    assert c.fil.etat["messages"][0]["issue"] == "Écrivez votre remarque."
    assert vault.tache("mere").statut != "fait"


def test_f_compte_rendu_anterieur_au_miroir_valide_une_fois(config, vault, faux, tg):
    async def scenario(c):
        await c.question("mere", "Enregistré.", boutons=True)
        c.etat["boutons"].clear()  # envoyé avant le miroir : aucune attente gardée
        _bouton(tg, 1, "valider", tg.envoyes[-1]["message_id"])
        _bouton(tg, 2, "renvoyer", tg.envoyes[-1]["message_id"])
        await c.relever()

    c, _ = relever(config, vault, faux, scenario)
    assert vault.tache("mere").statut == "fait" and "attente" not in c.etat
    assert [p["text"] for m_, p in tg.requetes if m_ == "answerCallbackQuery"] == [
        "Tâche validée.", "Ce compte rendu n'est plus actif."]


def test_hors_liste_blanche_jamais_dans_le_volet(config, vault, faux, tg):
    tg.message(1, chat="777", text="texte confidentiel")
    c, _ = relever(config, vault, faux, lambda c: c.relever())
    assert c.fil.etat["messages"] == []


def test_telegram_coupe_puis_retabli_un_seul_resume(config, vault, faux, tg):
    async def coupure(c):
        tg.pannes = 10_000
        for i in range(miroir.EN_ATTENTE_MAX + 5):
            c.fil.instruction(f"message {i}")
        await _vider(c)
        assert len(c.etat["sortants"]) == miroir.EN_ATTENTE_MAX and c.etat["perdus"] == 5  # la file n'enfle pas
        tg.pannes = 0
        assert await miroir.vider(c) == 1

    c, _ = relever(config, vault, faux, coupure)
    assert [e["text"] for e in tg.envoyes] == [
        f"{miroir.EN_ATTENTE_MAX + 5} messages échangés dans GoldenBrain pendant la coupure : voir le volet Manager."]
    assert not c.etat["sortants"] and not c.etat["perdus"]


def test_coupure_de_plus_de_24_h_un_seul_resume(config, vault, faux, tg):
    async def vieux(c):
        tg.pannes = 10_000
        c.fil.instruction("un")
        c.fil.instruction("deux")
        await _vider(c)
        c.etat["sortants"][0]["quand"] = (dt.datetime.now() - dt.timedelta(hours=25)).isoformat()
        tg.pannes = 0
        await miroir.vider(c)

    relever(config, vault, faux, vieux)
    assert [e["text"] for e in tg.envoyes] == [
        "2 messages échangés dans GoldenBrain pendant la coupure : voir le volet Manager."]


def test_telegram_non_configure_le_volet_marche_seul_sans_file(config, vault, faux):
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")

    async def seul(c):
        c.fil.instruction("Bonjour")
        await c.question(c.tache_tri(), "Bonjour !")

    c, _ = relever(config, vault, faux, seul)
    assert _fil(c) == [("vous", "volet", "Bonjour"), ("manager", "systeme", "Bonjour !")]
    assert not c.etat.get("sortants")


def test_message_long_decoupe_sous_4096(config, vault, faux, tg):
    long = "\n\n".join(f"Paragraphe {i} " + "x" * 900 for i in range(10))

    async def scenario(c):
        await c.question(c.tache_tri(), long, vise="mere", geste="priorite=haute")

    c, _ = relever(config, vault, faux, scenario)
    textes = [e["text"] for e in tg.envoyes]
    assert len(textes) > 2 and all(len(t) <= 4096 for t in textes)
    corps = c.fil.etat["messages"][-1]["texte"]
    assert "".join("".join(textes).split()) == "".join(corps.split())  # rien de perdu, seuls des blancs aux coupes
    assert "→ Mère" in textes[-1]
    assert "reply_markup" in tg.envoyes[-1] and all("reply_markup" not in e for e in tg.envoyes[:-1])
    assert c.fil.etat["messages"][-1]["texte"].startswith(long)  # le volet garde le texte entier


def _tour(faux, *textes, attendre=False):
    faux.scenario = [Evenement("session", session="s-1"), *(Evenement("texte", texte=t) for t in textes[:1]),
                     *(["attendre"] if attendre else []), *(Evenement("texte", texte=t) for t in textes[1:]),
                     Evenement("fin", session="s-1", texte=RENDU)]


async def _ecouter_le_tour(c, pendant=None):
    ecoute = asyncio.create_task(miroir.ecouter(c))
    await asyncio.sleep(0)
    c.fil.instruction("Où en est la mère ?")
    if pendant:
        await pendant(c)
    await finir(c.moteur)
    for _ in range(20):  # les événements du tour sont lus par l'écoute
        await asyncio.sleep(0.01)
    await _vider(c)
    ecoute.cancel()


def test_tour_sans_orch_telegram_sa_reponse_finale_parait_et_part(config, vault, faux, tg):
    _tour(faux, "Je regarde.", "La mère est en bonne voie.\n<fiche>\nfait: x\n</fiche>")
    c, _ = relever(config, vault, faux, _ecouter_le_tour)
    assert _fil(c) == [("vous", "volet", "Où en est la mère ?"), ("manager", "systeme", "La mère est en bonne voie.")]
    assert [e["text"] for e in tg.envoyes] == [DEPUIS + "Où en est la mère ?", "La mère est en bonne voie."]


def test_tour_avec_orch_telegram_pas_de_doublon(config, vault, faux, tg):
    _tour(faux, "Je regarde.", "La mère est en bonne voie.", attendre=True)
    faux.liberer = asyncio.Event()

    async def parle(c):
        for _ in range(100):  # le tour a commencé et attend
            if c.etat.get("tache_tri") in c.moteur.tours:
                break
            await asyncio.sleep(0.01)
        await c.question(c.tache_tri(), "La mère est en bonne voie.")
        faux.liberer.set()

    c, _ = relever(config, vault, faux, lambda c: _ecouter_le_tour(c, parle))
    assert _fil(c) == [("vous", "volet", "Où en est la mère ?"), ("manager", "systeme", "La mère est en bonne voie.")]
    assert [e["text"] for e in tg.envoyes].count("La mère est en bonne voie.") == 1


def test_choix_tranche_dans_le_volet_retire_le_clavier_telegram(config, vault, faux, tg):
    async def scenario(c):
        await c.question(c.tache_tri(), "Priorité haute ?", vise="mere", geste="priorite=haute")
        bot = tg.envoyes[-1]
        c.fil.bouton(c.fil.etat["messages"][-1]["n"], "confirmer")
        for _ in range(100):
            if any(m_ == "editMessageReplyMarkup" for m_, _p in tg.requetes):
                break
            await asyncio.sleep(0.01)
        c.bot = bot

    c, _ = relever(config, vault, faux, scenario)
    edits = [p for m_, p in tg.requetes if m_ == "editMessageReplyMarkup"]
    assert edits == [{"chat_id": CHAT, "message_id": c.bot["message_id"], "reply_markup": {"inline_keyboard": []}}]


def test_retrait_du_clavier_echoue_en_silence(config, vault, faux, tg):
    async def scenario(c):
        await c.question(c.tache_tri(), "Priorité haute ?", vise="mere", geste="priorite=haute")
        tg.pannes = 10_000  # message trop ancien ou Telegram coupé
        c.fil.bouton(c.fil.etat["messages"][-1]["n"], "confirmer")
        await asyncio.sleep(0.3)

    c, _ = relever(config, vault, faux, scenario)
    assert c.fil.etat["messages"][-1]["issue"] == "Fait : priorite = haute"


def test_decouper_coupe_aux_paragraphes_puis_aux_lignes():
    assert miroir.decouper("court") == ["court"]
    assert miroir.decouper("a" * 30 + "\n\n" + "b" * 30, 40) == ["a" * 30, "b" * 30]
    assert [len(x) for x in miroir.decouper("c" * 100, 40)] == [40, 40, 20]
