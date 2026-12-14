"""Workflow « push » entre tâches : relais, contrôle (validé, refusé, plafond), plusieurs entrées, échec, destinataire
humain ou fermé, cycle, idempotence après redémarrage, `GET /api/workflow`, commandes (INV-WORKFLOW-*)."""

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import RENDU, ecrire, scenario_ok, tache_md
from goldenbrain import api, cli_workflow, documents, etat_main, fiches, liens, logbook_files
from goldenbrain.config_workflow import ConfigWorkflow
from goldenbrain.moteur import Moteur
from goldenbrain.vault import Conflit
from goldenbrain.vigie import Vigie
from goldenbrain.workflow import Workflow
from test_api import BASE, H

FINI = RENDU.replace("<fiche>\n", "<fiche>\nstatut: terminee\nresultat: rapport livré\n").replace("- [ ]", "- [x]")  # INV-CASES-1
P = "Projets/C1-Alpha/taches"


def poser(racine, ident, titre, extra="", statut="a-faire"):
    ecrire(racine, f"{P}/{ident}.md", tache_md(statut=statut, extra=extra, titre=titre))


def monde(config, vault, faux, espion=True):
    m = Moteur(config, vault, {"faux": faux})
    m.vigie = Vigie(m)
    envois = []
    if espion:  # les gestes du workflow, sans tour réel
        m.soumettre = lambda ident, texte, **k: envois.append((ident, texte, k)) or "en_file"
    return m, m.vigie.workflow, envois


def executer(coro):
    return asyncio.run(coro)


async def attendre(cond, n=400):
    for _ in range(n):
        if cond():
            return True
        await asyncio.sleep(0.01)
    return cond()


def conclure(vault, w, ident):
    """Une fin de tour « terminée » vue par la vigie."""
    statut = w.retenir(ident, "fait")
    vault.poser_statut(ident, statut)
    w.noter({"type": "tour_fin", "tache": ident, "statut": statut})


# --- bout en bout : vrai moteur, vraie vigie, harnais factice ------------------------------------------------
def test_relais_simple_bout_en_bout(config, vault, faux):
    faux.scenario = scenario_ok(rendu=FINI)
    poser(vault.racine, "wa", "Alpha WF", 'relais: [wb]\nconsigne_relais: "Rédige la suite"\n')
    poser(vault.racine, "wb", "Beta WF")

    async def scenario():
        m, w, _ = monde(config, vault, faux, espion=False)
        documents.noter(m, "wa", [(str(vault.racine / "livrables" / "rapport.md"), "cree")])
        m.vigie.demarrer()
        m.soumettre("wa", "go")
        assert await attendre(lambda: len(faux.lances) >= 2)
        m.vigie.fermer()
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        msg = faux.lances[1]["message"]
        assert "Beta WF" in faux.lances[1]["consigne"]
        assert "« Alpha WF » (wa)" in msg and "Rédige la suite" in msg and "rapport livré" in msg
        assert "rapport.md" in msg
        assert vault.tache("wa").statut == "fait" and len(faux.lances) == 2
        assert w.etat_arete("wa", "wb", "relais") == "declenche"
    executer(scenario())


def test_controle_valide_puis_relais_bout_en_bout(config, vault, faux):
    faux.scenario = scenario_ok(rendu=FINI)
    poser(vault.racine, "wa", "Alpha WF", "controle_par: [wb]\nrelais: [wc]\n")
    poser(vault.racine, "wb", "Testeur WF")
    poser(vault.racine, "wc", "Suite WF")

    async def scenario():
        m, w, _ = monde(config, vault, faux, espion=False)
        m.vigie.demarrer()
        m.soumettre("wa", "go")
        assert await attendre(lambda: len(faux.lances) >= 2)
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        a = vault.tache("wa")
        assert a.statut == "en-cours"  # pas terminée : en attente de son contrôleur
        assert etat_main.lire(m, a)["phrase"] == "En attente de validation par Testeur WF"
        assert m.attente_muette.renvois("wa") == 0  # attente nommée : jamais renvoyée « conclus »
        assert "valider wa" in faux.lances[1]["message"] and "Testeur WF" in faux.lances[1]["consigne"]
        w.valider("wa", "wb")
        assert vault.tache("wa").statut == "fait"
        assert await attendre(lambda: len(faux.lances) >= 3)
        m.vigie.fermer()
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        assert "Suite WF" in faux.lances[2]["consigne"] and "« Alpha WF » (wa)" in faux.lances[2]["message"]
        assert "Contrôle validé par « Testeur WF »" in logbook_files.read_with_log(vault.tache("wa").chemin)
    executer(scenario())


# --- gestes du workflow (soumission espionnée) ---------------------------------------------------------------
def test_relais_vers_deux(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb, wc]\n")
    poser(vault.racine, "wb", "Beta WF")
    poser(vault.racine, "wc", "Gamma WF")
    m, w, envois = monde(config, vault, faux)
    conclure(vault, w, "wa")
    assert sorted(e[0] for e in envois) == ["wb", "wc"]


def test_plusieurs_entrees_tous_un_seul_message(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb]\n")
    poser(vault.racine, "wd", "Delta WF", "relais: [wb]\n")
    poser(vault.racine, "wb", "Beta WF")
    m, w, envois = monde(config, vault, faux)
    conclure(vault, w, "wa")
    assert envois == []
    from goldenbrain import workflow_vue
    v = workflow_vue.vue(w, "wb")
    assert (v["livrees"], v["attendues"], v["mode"]) == (1, 2, "tous")
    conclure(vault, w, "wa")  # même conclusion revue : rien de plus
    conclure(vault, w, "wd")
    assert len(envois) == 1 and envois[0][0] == "wb"
    texte = envois[0][1]
    assert texte.count("« Alpha WF » (wa)") == 1 and "« Delta WF » (wd)" in texte


def test_plusieurs_entrees_chacun(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb]\n")
    poser(vault.racine, "wd", "Delta WF", "relais: [wb]\n")
    poser(vault.racine, "wb", "Beta WF", "relais_mode: chacun\n")
    m, w, envois = monde(config, vault, faux)
    conclure(vault, w, "wa")
    assert [e[0] for e in envois] == ["wb"] and "Delta WF" not in envois[0][1]
    conclure(vault, w, "wd")
    assert [e[0] for e in envois] == ["wb", "wb"] and "« Delta WF » (wd)" in envois[1][1]


def test_controle_refuse_reveille_avec_remarques_puis_recontrole(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "controle_par: [wb]\n")
    poser(vault.racine, "wb", "Testeur WF")
    m, w, envois = monde(config, vault, faux)
    conclure(vault, w, "wa")
    assert [e[0] for e in envois] == ["wb"] and vault.tache("wa").statut == "en-cours"
    with pytest.raises(Conflit):
        w.valider("wa", "wc")  # pas le contrôleur désigné
    w.refuser("wa", "il manque les tests", "wb")
    assert envois[-1][0] == "wa" and "il manque les tests" in envois[-1][1] and "(1/3)" in envois[-1][1]
    assert w.etat_arete("wa", "wb", "controle") == "refuse"
    with pytest.raises(Conflit):
        w.valider("wa", "wb")  # en correction : rien à décider
    conclure(vault, w, "wa")
    assert [e[0] for e in envois] == ["wb", "wa", "wb"]


def test_plafond_d_allers_retours_a_regarder(config, vault, faux):
    config.workflow = ConfigWorkflow(max_allers_retours=1)
    poser(vault.racine, "wa", "Alpha WF", "controle_par: [wb]\n")
    poser(vault.racine, "wb", "Testeur WF")
    m, w, envois = monde(config, vault, faux)
    conclure(vault, w, "wa")
    w.refuser("wa", "non", "wb")
    conclure(vault, w, "wa")
    w.refuser("wa", "toujours non", "wb")
    a = vault.tache("wa")
    assert a.statut == vault.retour and [e[0] for e in envois] == ["wb", "wa", "wb"]
    assert "Contrôle refusé 2 fois par « Testeur WF » (plafond : 1)" in logbook_files.read_with_log(a.chemin)
    e = etat_main.lire(m, a)
    assert e["cle"] == "humain" and "Contrôle refusé 2 fois" in e["phrase"]
    w.valider("wa")  # l'humain tranche à la place du contrôleur
    assert vault.tache("wa").statut == "fait"


def test_echec_de_a_ne_relaie_rien(config, vault, faux):
    faux.scenario = [RuntimeError("panne")]
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb]\n")
    poser(vault.racine, "wb", "Beta WF")

    async def scenario():
        m, w, _ = monde(config, vault, faux, espion=False)
        m.vigie.demarrer()
        m.soumettre("wa", "go")
        await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        await asyncio.sleep(0.05)
        w.reconcilier()
        m.vigie.fermer()
        assert vault.tache("wa").statut == "bloque" and len(faux.lances) == 1
    executer(scenario())


def test_destinataire_humain_ou_ferme(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb, wc]\n")
    poser(vault.racine, "wb", "Humain WF", "executant: humain\n")
    poser(vault.racine, "wc", "Fermée WF", statut="abandonne")
    m, w, envois = monde(config, vault, faux)
    conclure(vault, w, "wa")
    assert envois == []
    assert "Relais reçu de « Alpha WF »" in logbook_files.read_with_log(vault.tache("wb").chemin)
    assert "Relais non transmis à « Fermée WF »" in logbook_files.read_with_log(vault.tache("wa").chemin)


def test_cycle_refuse(vault):
    poser(vault.racine, "wa", "Alpha WF")
    poser(vault.racine, "wb", "Beta WF")
    poser(vault.racine, "wc", "Gamma WF")
    liens.lier(vault, "wa", "relais", "wb")
    liens.lier(vault, "wb", "controle_par", "wc")
    with pytest.raises(Conflit, match="boucle"):
        liens.lier(vault, "wc", "relais", "wa")
    assert "relais: [wb]\n" in logbook_files.read_with_log(vault.tache("wa").chemin)


def test_idempotent_apres_redemarrage(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb]\n")
    poser(vault.racine, "wb", "Beta WF")
    poser(vault.racine, "wf", "Déjà finie WF", "relais: [wb]\n", statut="fait")
    m, w, envois = monde(config, vault, faux)
    w.reconcilier()  # première vue : rien à rattraper (wf était finie avant)
    assert envois == []
    vault.poser_statut("wa", "fait")  # conclue pendant que le serveur était arrêté
    m.vigie.workflow = Workflow(m)  # redémarrage : l'état est relu du disque
    m.vigie.workflow.reconcilier()
    assert [e[0] for e in envois] == ["wb"]
    m.vigie.workflow = Workflow(m)
    m.vigie.workflow.reconcilier()
    m.vigie.workflow.noter({"type": "tour_fin", "tache": "wa", "statut": "fait"})
    assert len(envois) == 1


# --- API et commandes ---------------------------------------------------------------------------------------
def test_api_workflow_forme_et_racine(config, vault, faux):
    poser(vault.racine, "wa", "Alpha WF", "relais: [wb]\ncontrole_par: [wc]\n")
    poser(vault.racine, "wb", "Beta WF", "prerequis: [wa]\n")
    poser(vault.racine, "wc", "Gamma WF")
    ecrire(vault.racine, "Projets/C2-Beta/taches/wz.md", tache_md(extra="relais: [wy]\n", titre="Zêta WF"))
    ecrire(vault.racine, "Projets/C2-Beta/taches/wy.md", tache_md(titre="Upsilon WF"))
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=BASE) as c:
        g = c.get("/api/workflow").json()
        assert set(g) == {"noeuds", "aretes"}
        assert {n["id"] for n in g["noeuds"]} == {"wa", "wb", "wc", "wz", "wy"}  # isolées exclues
        n = next(n for n in g["noeuds"] if n["id"] == "wa")
        assert set(n) == {"id", "titre", "statut", "etat_execution", "main", "executant", "conteneur"}
        assert set(n["main"]) == {"phrase"} and n["executant"] == "ia" and n["conteneur"] == "Projets/C1-Alpha"
        assert {(a["de"], a["vers"], a["type"], a["etat"]) for a in g["aretes"]} == {
            ("wa", "wb", "relais", "attente"), ("wa", "wc", "controle", "attente"),
            ("wa", "wb", "prerequis", "attente"), ("wz", "wy", "relais", "attente")}
        g = c.get("/api/workflow", params={"racine": "wc"}).json()
        assert {n["id"] for n in g["noeuds"]} == {"wa", "wb", "wc"}  # composante connexe
        g = c.get("/api/workflow", params={"racine": "Projets/C2-Beta"}).json()
        assert {n["id"] for n in g["noeuds"]} == {"wz", "wy", "doublon"}
        assert c.get("/api/workflow", params={"racine": "Nulle/Part"}).status_code == 404
        r = c.post("/api/taches/wy/liens", headers=H, json={"type": "relais", "cible": "wz"})
        assert r.status_code == 409 and "boucle" in r.json()["detail"]
        v = c.post("/api/workflow/taches/wb/reglages", headers=H, json={"consigne": "Va", "mode": "chacun"}).json()
        assert (v["consigne"], v["mode"]) == ("Va", "chacun")
        assert c.post("/api/workflow/taches/wb/reglages", headers=H, json={"mode": "x"}).status_code == 400
        assert c.post("/api/workflow/taches/wa/valider", headers=H, json={}).status_code == 409
        assert c.post("/api/workflow/taches/wa/refuser", headers=H, json={"remarques": ""}).status_code == 400
        assert c.get("/api/taches/wa").json()["liens"]["controle_par"][0]["id"] == "wc"


def test_commandes_orch():
    appels = []

    def appeler(methode, chemin, corps=None):
        appels.append((methode, chemin, corps))
        return {}

    q = lambda s: s  # noqa: E731
    cli_workflow.executer(SimpleNamespace(commande="relais", id="a", cible="b", consigne="Suis"), appeler, q, "")
    assert appels == [("POST", "/taches/a/liens", {"type": "relais", "cible": "b"}),
                      ("POST", "/workflow/taches/a/reglages", {"consigne": "Suis"})]
    cli_workflow.executer(SimpleNamespace(commande="controle", id="a", cible="t"), appeler, q, "")
    assert appels[-1] == ("POST", "/taches/a/liens", {"type": "controle_par", "cible": "t"})
    cli_workflow.executer(SimpleNamespace(commande="refuser", id="a", remarques="non"), appeler, q, "t")
    assert appels[-1] == ("POST", "/workflow/taches/a/refuser", {"de": "t", "remarques": "non"})
    cli_workflow.executer(SimpleNamespace(commande="valider", id="a"), appeler, q, "t")
    assert appels[-1] == ("POST", "/workflow/taches/a/valider", {"de": "t", "remarques": ""})
