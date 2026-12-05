"""Reprise après quota quand le secours échoue (INV-QUOTA-1, INV-EXEC-10), cas relevé le 05/12 : limite
hebdomadaire « resets 4pm », bascule, secours inutilisable, puis plus rien. Faux harnais seulement."""

import asyncio
import datetime as dt

from zoneinfo import ZoneInfo

import pytest

from orchestrateur import echecs, reprise, roles
from orchestrateur.harnais import Evenement, codex
from orchestrateur.moteur import Moteur
from conftest import FauxHarnais, scenario_ok
from test_moteur import executer, finir

HEBDO = "You've hit your weekly limit · resets 4pm (Europe/Paris) · out of usage credits"
SANS_OUTILS = ("Code Mode is unavailable because failed to spawn code-mode host /opt/codex/codex-code-mode-host: "
               "host executable was not found. Code mode will fail closed.")


def erreur(texte):
    return [Evenement("session", session="s-1"), Evenement("erreur", texte=texte)]


@pytest.fixture(autouse=True)
def _executables(monkeypatch):
    monkeypatch.setattr(roles, "resoudre", lambda commande: [commande])


@pytest.fixture
def secours():
    return type("Secours", (FauxHarnais,), {"scenario": scenario_ok("s-2"), "lances": [], "arrets": [],
                                            "liberer": None})


@pytest.fixture
def reg(config, faux, secours):
    config.harnais = {"faux": {}, "secours": {}}
    faux.scenario = erreur(HEBDO)
    return {"faux": faux, "secours": secours}


def lancer(config, vault, reg):
    async def scenario():
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "travaille")
        await finir(m)
        return m

    return executer(scenario())


def test_heure_lue_dans_la_limite_hebdomadaire():
    assert echecs.est_quota(HEBDO)
    attendu = dt.datetime(2026, 12, 5, 16, 0, tzinfo=ZoneInfo("Europe/Paris")).astimezone().replace(tzinfo=None)
    assert echecs.heure_reprise(HEBDO, dt.datetime(2026, 12, 5, 9, 58)) == attendu


@pytest.mark.parametrize("panne", ["boum", "harnais indisponible : plus rien",
                                   "Individual quota reached. Resets in 155h22m11s."])
def test_secours_en_echec_relance_au_retour_du_moteur_de_depart(config, vault, reg, secours, panne):
    secours.scenario = erreur(panne)
    m = lancer(config, vault, reg)
    assert len(reg["faux"].lances) == 1 and len(secours.lances) == 1
    r = m.reveils["mere"]
    a = dt.datetime.fromisoformat(r["a"])
    prevu = echecs.heure_reprise(HEBDO, dt.datetime.now()) + dt.timedelta(minutes=2)  # 16 h 02 à Paris
    assert a == prevu
    assert r["harnais"] == "faux" and "travaille" in r["texte"] and "mere" in m.retenus
    assert m.pause_de("mere") == f"En pause : quota faux, reprise à {prevu:%H:%M}"


def test_au_reveil_la_tache_repart_sur_le_moteur_de_depart(config, vault, reg, secours):
    secours.scenario = erreur("boum")

    async def scenario():
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "travaille")
        await finir(m)
        m.quota.epuises["faux"] = (dt.datetime.now() - dt.timedelta(minutes=1)).isoformat()  # 16 h passées
        reg["faux"].scenario = scenario_ok("s-3")
        m.reprendre_maintenant("mere")
        await finir(m)
        return m

    m = executer(scenario())
    assert len(reg["faux"].lances) == 2 and len(secours.lances) == 1
    t = vault.tache("mere")
    assert t.fm["harnais"] == "faux" and not t.fm.get("harnais_origine") and m.reveils == {}


def test_echec_sans_rapport_avec_un_quota_ne_programme_rien(config, vault, reg):
    reg["faux"].scenario = erreur("boum")
    assert lancer(config, vault, reg).reveils == {}


def test_codex_sans_executeur_echoue_au_lieu_d_aboutir():
    brut = {"type": "item.completed", "item": {"id": "item_0", "type": "error", "message": SANS_OUTILS}}
    etat: dict = {}
    [ev] = codex.analyser(brut, etat)
    assert ev.type == "erreur" and echecs.est_introuvable(ev.texte) and not echecs.est_quota(ev.texte)
    assert etat["sans_outils"] and etat["conclu"]
    autre = {"type": "item.completed", "item": {"id": "item_1", "type": "error", "message": "modèle d'une autre session"}}
    assert codex.analyser(autre, {}) == []


def test_codex_sans_executeur_arrete_le_tour(monkeypatch):
    harnais = codex.HarnaisCodex({})

    async def lignes(*_a, **_k):
        yield {"type": "item.completed", "item": {"id": "item_0", "type": "error", "message": SANS_OUTILS}}
        yield {"type": "turn.completed", "usage": {}}

    monkeypatch.setattr(harnais._p, "lignes", lignes)
    monkeypatch.setattr(codex, "resoudre", lambda commande: [commande])

    async def scenario():
        return [ev.type async for ev in harnais.lancer("x", session=None, deriver=False, consigne="", env={})]

    assert asyncio.run(scenario()) == ["erreur"]


async def reveiller(m, reg, scenario_depart):
    """L'heure dite : le crédit de départ est revenu et le réveil sonne."""
    m.quota.epuises.pop("faux", None)
    reg["faux"].scenario = scenario_depart
    m.reprendre_maintenant("mere")
    await finir(m)


def test_les_messages_suivants_attendent_leur_tour_sans_en_perdre(config, vault, reg, secours):
    secours.scenario = erreur("boum")

    async def scenario():
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "premier")
        await finir(m)
        m.soumettre("mere", "second", de="autre")
        await finir(m)
        assert len(secours.lances) == 1 and [e.texte for e in m.files["mere"]][0] == "premier"
        await reveiller(m, reg, scenario_ok("s-3"))
        return m

    m = executer(scenario())
    textes = [x["message"] for x in reg["faux"].lances[1:]]
    assert len(textes) == 2 and "premier" in textes[0] and "second" in textes[1]
    assert not m.files["mere"] and m.reveils == {}


def test_relances_bornees_quand_le_depart_reste_epuise_et_le_secours_casse(config, vault, reg, secours):
    secours.scenario = erreur("boum")

    async def scenario():
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "travaille")
        await finir(m)
        for _ in range(20):
            if "mere" not in m.reveils:
                break
            await reveiller(m, reg, erreur(HEBDO))
        return m

    m = executer(scenario())
    assert m.reveils == {} and len(secours.lances) == 1 and len(reg["faux"].lances) <= 10
    assert "mere" in m.retenus and len(m.files["mere"]) == 1


def test_credit_revenu_pendant_le_tour_du_secours_relance_aussitot(config, vault, reg, secours):
    secours.scenario = [Evenement("session", session="s-2"), "attendre", Evenement("erreur", texte="boum")]

    async def scenario():
        secours.liberer = asyncio.Event()
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "travaille")
        while not secours.lances:
            await asyncio.sleep(0.01)
        m.quota.epuises.pop("faux")  # le crédit de départ revient pendant que le remplaçant tourne
        secours.liberer.set()
        await finir(m)
        return m

    m = executer(scenario())
    assert dt.datetime.fromisoformat(m.reveils["mere"]["a"]) - dt.datetime.now() <= dt.timedelta(minutes=2)


def test_routine_en_echec_sur_le_secours_attend_sa_prochaine_echeance(config, vault, reg, secours):
    secours.scenario = erreur("boum")
    vault.modifier("mere", {"nature": "routine"})
    m = lancer(config, vault, reg)
    assert m.reveils == {} and "mere" not in m.retenus


def test_arret_humain_pendant_la_pause_annule_la_relance(config, vault, reg, secours):
    secours.scenario = erreur("boum")

    async def scenario():
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "travaille")
        await finir(m)
        disque = m.fichier_tours.with_name(reprise.FICHIER_FILE)
        assert "travaille" in disque.read_text(encoding="utf-8")  # message retenu : gardé pour le redémarrage
        await m.arreter("mere")
        assert "travaille" not in disque.read_text(encoding="utf-8")  # arrêté : il ne reviendra pas
        return m

    m = executer(scenario())
    assert m.reveils == {} and not m.files["mere"] and "mere" not in m.retenus


def test_remplacant_a_reserves_en_echec_n_est_pas_resservi(config, vault, reg, secours):
    config.harnais["secours"] = {"pools": [{"nom": "claude"}, {"nom": "gemini"}]}
    secours.scenario = erreur("boum")

    async def scenario():
        m = Moteur(config, vault, reg)
        m.soumettre("mere", "travaille")
        await finir(m)
        for _ in range(20):
            if "mere" not in m.reveils:
                break
            await reveiller(m, reg, erreur(HEBDO))
        return m

    m = executer(scenario())
    assert m.reveils == {} and len(secours.lances) == 1 and len(reg["faux"].lances) <= 10
    assert "mere" in m.retenus and len(m.files["mere"]) == 1
