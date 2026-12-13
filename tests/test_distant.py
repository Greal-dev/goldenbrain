"""INV-REMOTE-1 : pilotage distant (`/remote-control`) — commande interceptée, geste humain, tâche
occupée comme au terminal (messages en file, aucun tour), main rendue par `stop`, le bouton ou la fin du
processus, échec de rattachement sans orphelin. Processus simulé par Python, jamais un vrai `claude`."""

import asyncio
import sys

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, distant
from goldenbrain import logbook_files
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Conflit
from conftest import FauxHarnais, scenario_ok

H = {"X-Orchestrateur": "1"}
DORT = "import time; time.sleep(30)"


class FauxClaude(FauxHarnais):
    echange: list = []

    def transcript(self, session, limite):
        return list(type(self).echange)

    def argv_natif(self, session, neuve, consigne, modele, message):
        return ["claude", "--session-id" if neuve else "--resume", session, message]


@pytest.fixture
def claude(faux, vault):
    vault.modifier("mere", {"harnais": "claude"})
    return type("FauxC", (FauxClaude, faux), {"echange": []})


@pytest.fixture
def simule(monkeypatch):
    """Le processus lancé est un Python dont le test choisit le script ; argv réel retenu."""
    etat = {"script": DORT, "argv": None}
    origine = distant._argv

    def argv(spec_argv, titre):
        etat["argv"] = origine(spec_argv, titre)
        return [sys.executable, "-c", etat["script"]]
    monkeypatch.setattr(distant, "_argv", argv)
    monkeypatch.setattr(distant, "RATTACHEMENT_S", 0.3)
    return etat


async def _finir(m):
    for _ in range(50):
        await asyncio.sleep(0)
    while any(not b.done() for b in m.boucles.values()):
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)


def test_commande_reconnue_et_argv_avec_remote_control():
    assert distant.commande(" /remote-control ") == "ouvrir"
    assert distant.commande("/remote-control stop") == "arreter"
    assert distant.commande("/remote-control et autre chose") is None
    assert distant.commande("bonjour") is None
    assert distant._argv(["claude", "--resume", "s-1", "msg"], "Titre") == \
        ["claude", "--resume", "s-1", "--remote-control=Titre", "msg"]


@pytest.mark.parametrize("titre", ["--version", "-p", "--settings=/x/y.json", "--dangerously-skip-permissions", "--"])
def test_titre_en_forme_d_option_reste_une_valeur(titre):
    """Contrôle 2026-12-08 : le titre vient de la fiche ; collé à `--remote-control=`, il ne peut être une option."""
    argv = distant._argv(["claude", "--resume", "s-1", "msg"], titre)
    assert argv == ["claude", "--resume", "s-1", f"--remote-control={titre}", "msg"]
    assert "--remote-control" not in argv and titre not in argv  # jamais seul : aucun élément ne vaut le titre nu


def test_ouverture_retient_les_messages_et_stop_rend_la_main(config, vault, claude, simule):
    vault.modifier("mere", {"session": "s-1"})

    async def scenario():
        m = Moteur(config, vault, {"claude": claude})
        claude.scenario = scenario_ok(session="s-1")
        r = await m.natif.distants.traiter("mere", "ouvrir")
        proc = m.natif.ouvert("mere")["proc"]
        occ = m.occupation("mere")
        m.soumettre("mere", "message pendant le distant")
        await asyncio.sleep(0.05)
        lances = list(claude.lances)
        await m.natif.distants.traiter("mere", "arreter")
        await _finir(m)
        return m, r, occ, lances, proc

    m, r, occ, lances, proc = asyncio.run(scenario())
    assert r["distant"]["nom"] == "Mère" and r["distant"]["session"] == "s-1"
    assert simule["argv"][:4] == ["claude", "--resume", "s-1", "--remote-control=Mère"]
    assert occ["terminal"] is True and occ["distant"] is True and occ["nom"] == "Mère"
    assert lances == []  # aucun tour tant que la tâche est pilotée à distance
    assert proc.returncode is not None  # arbre arrêté
    assert [x["message"] for x in claude.lances] == ["message pendant le distant"]
    assert m.natif.ouvert("mere") is None and m.occupation("mere") is None


def test_fin_du_processus_rend_la_main(config, vault, claude, simule):
    vault.modifier("mere", {"session": "s-1"})
    simule["script"] = "import time; time.sleep(0.6)"

    async def scenario():
        m = Moteur(config, vault, {"claude": claude})
        m._q = m.abonner()
        await m.natif.distants.ouvrir("mere")
        await m.natif.ouvert("mere")["veille"]
        await _finir(m)
        evts = []
        while not m._q.empty():
            evts.append(m._q.get_nowait())
        return m, evts

    m, evts = asyncio.run(scenario())
    assert m.natif.ouvert("mere") is None
    assert {"type": "natif_fin", "tache": "mere", "reprise": False} in evts


def test_echec_de_rattachement_sans_orphelin_et_trace(config, vault, claude, simule):
    vault.modifier("mere", {"session": "s-1"})
    simule["script"] = "print('error: not logged in', flush=True); import time; time.sleep(30)"
    procs = []

    async def scenario():
        m = Moteur(config, vault, {"claude": claude})
        origine = m.natif.distants._lancer

        async def lancer(*a):
            proc, fermer = await origine(*a)
            procs.append(proc)
            return proc, fermer
        m.natif.distants._lancer = lancer
        with pytest.raises(Conflit, match="not logged in"):
            await m.natif.distants.ouvrir("mere")
        return m

    m = asyncio.run(scenario())
    assert m.natif.ouvert("mere") is None and procs[0].returncode is not None
    assert "n'a pas pu démarrer" in logbook_files.read_with_log(vault.tache("mere").chemin)


def test_deux_ouvertures_simultanees_un_seul_processus(config, vault, claude, simule):
    """Contrôle 2026-12-08 : `preparer` et la pose de l'entrée sont séparés par un `await` ; la perdante
    arrête son processus (aucun orphelin) et laisse en place l'entrée de la gagnante."""
    vault.modifier("mere", {"session": "s-1"})
    procs = []

    async def scenario():
        m = Moteur(config, vault, {"claude": claude})
        d = m.natif.distants
        origine = d._lancer

        async def lancer(*a):
            proc, fermer = await origine(*a)
            procs.append(proc)
            return proc, fermer
        d._lancer = lancer
        res = await asyncio.gather(d.ouvrir("mere"), d.ouvrir("mere"), return_exceptions=True)
        gagnante = m.natif.ouvert("mere")
        vivants = [p for p in procs if p.returncode is None]
        await d.arreter("mere")
        await _finir(m)
        return res, gagnante, vivants, m

    res, gagnante, vivants, m = asyncio.run(scenario())
    assert sum(isinstance(r, Conflit) for r in res) == 1 and sum(isinstance(r, dict) for r in res) == 1
    assert len(procs) == 2 and vivants == [gagnante["proc"]]  # la perdante est arrêtée, la gagnante intacte
    assert all(p.returncode is not None for p in procs) and m.natif.ouvert("mere") is None


def test_autre_harnais_non_disponible_sans_rien_preparer(config, vault, faux):
    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        with pytest.raises(Conflit, match="pas disponible"):
            await m.natif.distants.ouvrir("mere")
        with pytest.raises(Conflit, match="pas pilotée"):
            await m.natif.distants.arreter("mere")

    asyncio.run(scenario())
    assert not vault.tache("mere").fm.get("session")


def test_route_message_geste_humain_seul_et_bouton_arreter(config, vault, claude, simule):
    vault.modifier("mere", {"session": "s-1"})
    with TestClient(api.creer_app(config, Moteur(config, vault, {"claude": claude})),
                    base_url="http://127.0.0.1:8399") as c:
        r = c.post("/api/taches/mere/messages", headers={**H, "X-Orch-Tache": "autre"},
                   json={"texte": "/remote-control"})
        assert r.status_code == 403
        assert c.post("/api/taches/mere/distant/arreter", headers={**H, "X-Orch-Tache": "autre"}).status_code == 403
        r = c.post("/api/taches/mere/messages", headers=H, json={"texte": "/remote-control"})
        assert r.status_code == 202 and r.json()["distant"]["nom"] == "Mère"
        occ = c.get("/api/etat").json()["occupees"]["mere"]
        assert occ["distant"] is True and occ["nom"] == "Mère"
        assert c.post("/api/taches/mere/distant/arreter", headers=H).status_code == 200
        assert "mere" not in c.get("/api/etat").json()["occupees"]
        assert c.post("/api/taches/mere/messages", headers=H,
                      json={"texte": "/remote-control stop"}).status_code == 409
