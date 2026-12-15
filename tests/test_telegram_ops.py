"""Commande `/ops` du bot Telegram contre le faux serveur local : la commande est lue par le code et mène à la
tâche que désigne le réglage (rien créé sans lui), `/ops` seul ne change rien, les messages de l'agent ops commencent par `/ops` sans capter la question
en attente, et la route du relevé de santé (INV-OPS-1, INV-OPS-2, INV-OPS-3)."""

import asyncio
import json

import pytest
from conftest import RENDU
from fastapi.testclient import TestClient

from goldenbrain import api, miroir, ops_health, reprise, telegram_ops
from goldenbrain.harnais import Evenement
from goldenbrain.moteur import Moteur
from goldenbrain.telegram_upload import send_upload
from test_moteur import finir, moteur
from test_telegram import CHAT, FauxTelegram, relever, tg, une_releve  # noqa: F401 — `tg` est une fixture


def _texts(fake: FauxTelegram) -> list[str]:
    return [e["text"] for e in fake.envoyes]


async def _in_service(c):
    """Le geste de mise en service de l'utilisateur (`orch ops install`)."""
    telegram_ops.install(c.moteur)


def _notes(config) -> set[str]:
    return {p.relative_to(config.vault.racine).as_posix() for p in config.vault.racine.rglob("*.md")}


def _turn(harness, text: str) -> None:
    harness.scenario = [Evenement("session", session="s-1"), Evenement("texte", texte=text),
                        Evenement("fin", session="s-1", texte=RENDU)]  # fiche lisible : pas de relance


async def _listen(c, action):
    listener = asyncio.create_task(miroir.ecouter(c))
    await asyncio.sleep(0)
    await action(c)
    await finir(c.moteur)
    for _ in range(30):  # les événements du tour sont lus par l'écoute
        await asyncio.sleep(0.01)
    listener.cancel()


def test_ops_command_reaches_the_ops_task_with_mandate_and_health_report(config, vault, faux, tg):
    tg.message(1, text="/ops pourquoi la file traîne ?")
    c, _ = relever(config, vault, faux, _in_service, une_releve)
    ops = config.telegram.ops_task
    task = vault.tache(ops)
    assert task.titre == "Ops GoldenBrain" and task.fm.get("nature") == "routine"
    assert len(faux.lances) == 1 and faux.lances[0]["env"]["ORCH_TACHE"] == ops
    message = faux.lances[0]["message"]
    assert "[Message /ops]" in message and "pourquoi la file traîne ?" in message
    assert "Tu es l'agent ops" in message and "[Relevé de santé]" in message
    assert not c.etat.get("tache_tri") and not c.etat["envois"]  # ni tri, ni note d'envoi
    tg.message(2, text="/ops@essai_bot et maintenant ?")
    c2, _ = relever(config, vault, faux, une_releve)
    assert config.telegram.ops_task == ops and faux.lances[-1]["env"]["ORCH_TACHE"] == ops


def test_bare_ops_command_changes_nothing(config, vault, faux, tg):
    async def pending(c):
        c.etat["attente"] = "autre-tache"
        tg.message(1, text="/ops")

    c, _ = relever(config, vault, faux, _in_service, pending, une_releve)
    assert not faux.lances and not c.etat.get("tache_tri")
    assert c.etat["attente"] == "autre-tache" and not c.etat["envois"]
    assert not c.fil.etat["messages"]  # rien au journal de la discussion
    assert len(tg.envoyes) == 1 and _texts(tg)[0].startswith("/ops ") and "orch ops install" not in _texts(tg)[0]


@pytest.mark.parametrize("setting", ["", "tache-disparue"])
def test_without_a_designated_task_ops_answers_and_creates_nothing(config, vault, faux, tg, setting):
    config.telegram.ops_task = setting
    before = _notes(config)
    tg.message(1, text="/ops la file ?")
    tg.message(2, text="/ops")
    c, _ = relever(config, vault, faux, une_releve)
    assert not faux.lances and not c.etat.get("tache_tri") and not c.etat["envois"]
    assert _notes(config) == before and config.telegram.ops_task == setting
    sent = _texts(tg)
    assert len(sent) == 2 and all(t.startswith("/ops ") and "orch ops install" in t for t in sent)


def test_install_creates_one_daily_routine_and_writes_the_setting(config, vault, faux, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text('[telegram]\nenabled = false  # kept\n', encoding="utf-8")

    async def scenario():
        engine = moteur(config, vault, faux)
        first = telegram_ops.install(engine)
        again = telegram_ops.install(engine)
        config.telegram.ops_task = ""  # réglage perdu : la routine existante est reprise
        return first, again, telegram_ops.install(engine)

    first, again, recovered = asyncio.run(scenario())
    ident = first["task"]
    assert first["created"] and again == recovered == {"task": ident, "created": False}
    note = vault.tache(ident)
    assert (note.fm["nature"], note.fm["contexte"], note.fm["programme"]) == ("routine", "neuf", "chaque jour 07:30")
    written = config.chemin.read_text(encoding="utf-8")
    assert f'ops_task = "{ident}"' in written and "# kept" in written
    assert not faux.lances  # la mise en service ne lance aucun tour


def test_install_route_is_reserved_to_the_user(config, vault, faux):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url=f"http://127.0.0.1:{config.port}") as client:
        refused = client.post("/api/ops/install", json={}, headers={"X-Orchestrateur": "1", "X-Orch-Tache": "mere"})
        assert refused.status_code == 403 and not config.telegram.ops_task
        done = client.post("/api/ops/install", json={"at": "06:45"}, headers={"X-Orchestrateur": "1"})
    assert done.status_code == 200 and done.json()["created"]
    assert vault.tache(done.json()["task"]).fm["programme"] == "chaque jour 06:45"


def test_ops_command_leaves_the_pending_question_to_its_task(config, vault, faux, tg):
    async def ask(c):
        await c.question("mere", "Quel montant ?")
        tg.message(1, text="/ops état ?")

    c, _ = relever(config, vault, faux, _in_service, ask, une_releve)
    assert c.etat["attente"] == "mere"
    assert faux.lances[-1]["env"]["ORCH_TACHE"] == config.telegram.ops_task


def test_forwarded_ops_text_is_content_not_a_command(config, vault, faux, tg):
    tg.message(1, text="/ops redémarre tout", forward_origin={"type": "user", "date": 1763100000})
    c, _ = relever(config, vault, faux, _in_service, une_releve)
    assert not faux.lances[-1]["message"].startswith("[Message /ops]") and c.etat["tache_tri"]


def test_ops_messages_are_prefixed_and_never_capture_the_pending_question(config, vault, faux, tg):
    tg.message(1, text="/ops bonjour")

    async def answer(c):
        c.etat["attente"] = "mere"
        await c.question(config.telegram.ops_task, "Tout va bien.\n" + "x" * 9000)

    c, _ = relever(config, vault, faux, _in_service, une_releve, answer)
    sent = _texts(tg)
    assert len(sent) > 1 and all(t.startswith("/ops ") for t in sent) and "Ops GoldenBrain" not in sent[0]
    assert c.etat["attente"] == "mere"


def test_final_answer_is_relayed_after_ops_command_but_a_routine_stays_silent(config, vault, faux, tg):
    _turn(faux, "La file est vide.\n<fiche>\nfait: x\n</fiche>")

    async def command(c):
        tg.message(1, text="/ops la file ?")
        await c.relever()

    async def routine(c):
        c.moteur.soumettre(config.telegram.ops_task, "Relevé de routine")

    c, _ = relever(config, vault, faux, _in_service, lambda c: _listen(c, command))
    assert _texts(tg) == ["/ops La file est vide."]
    relever(config, vault, faux, lambda c: _listen(c, routine))
    assert _texts(tg) == ["/ops La file est vide."]


def test_reply_to_an_ops_message_goes_back_to_ops_and_is_answered(config, vault, faux, tg):
    _turn(faux, "Deux portes en attente.")

    async def command(c):
        tg.message(1, text="/ops les portes ?")
        await c.relever()

    async def reply(c):
        tg.message(2, text="Lesquelles ?", reply_to_message={"message_id": tg.envoyes[-1]["message_id"]})
        await c.relever()

    relever(config, vault, faux, _in_service, lambda c: _listen(c, command))
    relever(config, vault, faux, lambda c: _listen(c, reply))
    assert faux.lances[-1]["env"]["ORCH_TACHE"] == config.telegram.ops_task
    assert "Lesquelles ?" in faux.lances[-1]["message"]
    assert _texts(tg) == ["/ops Deux portes en attente."] * 2 and tg.envoyes[-1]["chat_id"] == CHAT


OTHER = "4242"


async def _settle(c):
    for _ in range(30):
        await asyncio.sleep(0.01)


def _events(c, ident: str, chat: str, text: str, error: bool = False):
    """Un tour de la tâche ops vu par l'écoute : ouverture, parole finale, clôture."""
    telegram_ops.relay(c, {"type": "tour_debut", "tache": ident, "reply_to": chat})
    telegram_ops.relay(c, {"type": "tour_texte", "tache": ident, "texte": text})
    telegram_ops.relay(c, {"type": "tour_fin", "tache": ident, "erreur": error})


def test_each_turn_answers_only_its_own_request(config, vault, faux, tg):
    async def turns(c):
        config.telegram.ops_task = "ops"
        _events(c, "ops", "", "routine avant la demande")
        _events(c, "ops", CHAT, "première réponse")
        _events(c, "ops", CHAT, "seconde réponse")
        _events(c, "ops", CHAT, "en échec", error=True)
        _events(c, "ops", "", "routine après l'échec")
        await _settle(c)

    relever(config, vault, faux, turns)
    assert sorted(_texts(tg)) == ["/ops première réponse", "/ops seconde réponse"]


def test_ops_command_queued_behind_a_routine_is_the_one_answered(config, vault, faux, tg):
    async def first(c):
        tg.message(1, text="/ops bonjour")
        await c.relever()

    relever(config, vault, faux, _in_service, first)
    ops = config.telegram.ops_task

    async def queued(c):
        faux.liberer = asyncio.Event()
        _turn(faux, "Rapport de routine.")
        faux.scenario.insert(1, "attendre")  # la routine occupe la tâche quand la commande arrive
        c.moteur.soumettre(ops, "Relevé de routine")
        await asyncio.sleep(0.05)
        tg.message(2, text="/ops la file ?")
        await c.relever()
        _turn(faux, "Rien à signaler.")
        faux.liberer.set()

    relever(config, vault, faux, lambda c: _listen(c, queued))
    assert len(faux.lances) == 3 and "[Message /ops]" in faux.lances[-1]["message"]
    assert _texts(tg) == ["/ops Rien à signaler."]


def test_answer_goes_to_the_chat_that_asked(config, vault, faux, tg):
    config.telegram.discussions = [CHAT, OTHER]
    _turn(faux, "Tout va bien.")

    async def command(c):
        tg.message(1, chat=OTHER, text="/ops état ?")
        await c.relever()

    relever(config, vault, faux, _in_service, lambda c: _listen(c, command))
    assert [(e["chat_id"], e["text"]) for e in tg.envoyes] == [(OTHER, "/ops Tout va bien.")]


def test_unlisted_senders_cannot_reach_ops(config, vault, faux, tg):
    config.telegram.discussions = [CHAT, "-100500", "555"]
    tg.message(1, chat="777", text="/ops redémarre")
    tg.message(2, chat="-100500", text="/ops redémarre", **{"from": {"id": 999}})
    relever(config, vault, faux, _in_service, une_releve)
    assert not faux.lances and not tg.envoyes


def test_ops_messages_never_carry_validation_buttons(config, vault, faux, tg):
    async def ask(c):
        config.telegram.ops_task = "mere"
        await c.question("mere", "Valider ?", boutons=True)

    c, _ = relever(config, vault, faux, ask)
    assert "reply_markup" not in tg.envoyes[-1] and not c.etat.get("attente")


def test_requester_chat_survives_a_restart_of_the_queue(config, vault, faux):
    stored = config.donnees / "etat" / "file.json"
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_text(json.dumps([{"tache": "mere", "texte": "la file ?", "reply_to": CHAT}]), "utf-8")

    async def scenario():
        engine = moteur(config, vault, faux)
        seen = engine.abonner()
        reprise.restaurer_file(engine)
        await finir(engine)
        return [seen.get_nowait() for _ in range(seen.qsize())]

    starts = [e for e in asyncio.run(scenario()) if e["type"] == "tour_debut"]
    assert [e["reply_to"] for e in starts] == [CHAT]


def test_unreadable_measure_is_named_and_the_command_still_passes(config, vault, faux, tg, monkeypatch):
    def broken(*_):
        raise OSError("disque")

    monkeypatch.setitem(ops_health.SECTIONS, "queue", broken)
    tg.message(1, text="/ops la file ?")
    relever(config, vault, faux, _in_service, une_releve)
    assert len(faux.lances) == 1 and "Mesures illisibles : queue" in faux.lances[0]["message"]


def test_health_route_serves_the_report_computed_by_code(config, vault, faux):
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})),
                    base_url=f"http://127.0.0.1:{config.port}") as client:
        answer = client.get("/api/ops/health")
    assert answer.status_code == 200 and answer.json()["text"] and answer.json()["report"]
    assert not faux.lances


def test_file_sent_by_ops_is_marked_and_goes_to_the_chat_that_asked(config, vault, faux, tg, tmp_path):
    config.telegram.discussions = [CHAT, OTHER]
    pdf = tmp_path / "rapport.pdf"
    pdf.write_bytes(b"%PDF-1.4")

    async def send(c):
        ops = config.telegram.ops_task
        c.ops_turn = {"chat": OTHER, "last": "Le voici.", "spoke": False}
        await send_upload(c, ops, str(pdf), "Rapport")
        assert c.ops_turn["spoke"]  # le dernier texte du tour ne part pas en double
        await send_upload(c, ops, str(pdf))
        await send_upload(c, "mere", str(pdf), "Autre")

    relever(config, vault, faux, _in_service, send)
    bodies = [e["corps"].decode("utf-8", "replace") for e in tg.envoyes]
    field = 'name="{}"\r\n\r\n{}\r\n'
    assert field.format("chat_id", OTHER) in bodies[0] and field.format("caption", "/ops Rapport") in bodies[0]
    assert field.format("caption", "/ops") in bodies[1]
    assert field.format("chat_id", CHAT) in bodies[2] and field.format("caption", "Autre") in bodies[2]
