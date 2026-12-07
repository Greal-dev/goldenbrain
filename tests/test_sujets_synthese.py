"""Synthèse stratégique du tableau des sujets (INV-SUJETS-4) : origine des cartes, gestes du Manager (proposer,
renommer, fusionner, écarter), couverture des tâches ouvertes, colonne calculée sur l'agrégat (le placement explicite
prime), plafond de « Fait », passe de factorisation dans la consigne, le rapport de supervision et la première ouverture.
Aucun statut réel n'est modifié."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, cli, sujets, superviseur, telegram_assistant
from orchestrateur.config import ConfigInterface, ConfigTelegram
from orchestrateur.moteur import Moteur
from orchestrateur.vault import Conflit, NonTrouve
from conftest import ecrire, tache_md
from test_telegram import relever

H = {"X-Orchestrateur": "1"}


def _kanban(config):
    config.interface = ConfigInterface(mode="kanban")
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")


def _statuts(vault) -> dict:
    return {t.id: t.statut for t in vault.index()[0].values()}


def _taches(racine):
    ecrire(racine, "Projets/C2-Beta/taches/tresorerie.md", tache_md(titre="Relancer Geredis"))
    ecrire(racine, "Projets/C2-Beta/taches/loyers.md", tache_md(statut="en-cours", titre="Encaisser les loyers"))
    ecrire(racine, "Projets/C2-Beta/taches/close.md", tache_md(statut="fait", titre="Close"))
    ecrire(racine, "Projets/C2-Beta/taches/conv.md", tache_md(extra="nature: pilotage\n", titre="Conversation Beta"))
    ecrire(racine, "Projets/C2-Beta/taches/routine.md", tache_md(extra="nature: permanente\n", titre="Routine"))
    ecrire(racine, "Projets/C3/taches/attend.md", tache_md(statut="retour-humain", titre="Attend l'utilisateur"))


def test_couverture_liste_les_taches_ouvertes_non_rattachees(config, vault, faux):
    _kanban(config)
    _taches(config.vault.racine)
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        c.tache_tri()
        sortie["avant"] = [x["id"] for x in s.couverture()]
        s.proposer("Sécuriser la trésorerie des SCI", ["tresorerie"])
        s.proposer("Faire avancer Alpha", ["Projets/C1-Alpha"])  # un projet lié couvre ses tâches
        sortie["apres"] = [x["id"] for x in s.couverture()]
        sortie["consigne"] = s.consigne_synthese()

    c, _ = relever(config, vault, faux, etapes)
    avant = set(sortie["avant"])
    # Triviales et closes exclues : fermée, conversation d'un projet, tâche sans fin, sous-tâche d'une tâche ouverte.
    assert {"mere", "tresorerie", "loyers", "attend"} <= avant
    assert not avant & {"enfant", "petit", "close", "fermee", "conv", "routine"}
    assert "tresorerie" not in sortie["apres"] and "mere" not in sortie["apres"]
    assert {"loyers", "attend"} <= set(sortie["apres"])
    assert sortie["consigne"][0] == sujets.SYNTHESE
    assert any(x.startswith("- loyers — Encaisser les loyers") for x in sortie["consigne"])
    assert c.etat["tache_tri"] not in avant | set(sortie["apres"])  # la tâche du Manager n'est pas à factoriser


def test_proposer_renommer_fusionner_ecarter_et_ecartee_ne_revient_pas(config, vault, faux):
    _kanban(config)
    _taches(config.vault.racine)
    avant = _statuts(vault)
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        a = s.proposer("Sécuriser la trésorerie des SCI", ["tresorerie", "[[loyers]]"])
        sortie["a"] = a
        with pytest.raises(NonTrouve):
            s.proposer("Autre enjeu", ["inconnue"])  # INV-VAULT-3
        with pytest.raises(Conflit):
            s.proposer("Sécuriser la trésorerie des SCI", [])  # pas de doublon
        b = s.proposer("Suivre le chantier", ["attend"])
        sortie["renomme"] = s.renommer(a["id"], "Tenir la trésorerie des SCI")
        sortie["fusion"] = s.fusionner(a["id"], b["id"])
        sortie["b"] = b
        u = s.creer("Ranger le grenier")
        s.ecarter(u["id"])
        sortie["u"] = u
        with pytest.raises(Conflit):
            s.proposer("Ranger le grenier", ["mere"])  # une carte écartée ne réapparaît pas
        sortie["liste"] = s.lister()

    relever(config, vault, faux, etapes)
    a = sortie["a"]
    assert a["origine"] == "manager" and a["calculee"] and a["colonne"] == "en_cours"  # une tâche en cours
    dossier = config.vault.racine / "Projets/C1-Alpha/sujets"
    texte = (dossier / f"{a['id']}.md").read_text(encoding="utf-8")
    assert "origine: manager" in texte and "colonne:" not in texte
    assert "titre: Tenir la trésorerie des SCI" in texte and "# Tenir la trésorerie des SCI" in texte
    fusion = sortie["fusion"]
    assert [x["id"] for x in fusion["liens"]] == ["tresorerie", "loyers", "attend"]
    assert fusion["colonne"] == "attente"  # une tâche attend l'utilisateur
    assert fusion["echanges"][-1]["texte"] == "J'ai réuni ici le sujet « Suivre le chantier »."
    absorbee = (dossier / f"{sortie['b']['id']}.md").read_text(encoding="utf-8")
    assert "ecarte:" in absorbee and f'fusion: "[[{a["id"]}]]"' in absorbee
    ids = [x["id"] for x in sortie["liste"]["sujets"]]
    assert ids == [a["id"]]  # absorbée et écartée hors du tableau, mais leurs fichiers restent au vault
    assert (dossier / f"{sortie['u']['id']}.md").is_file()
    assert _statuts(vault).items() >= {k: v for k, v in avant.items()}.items()  # aucun statut réel modifié


def test_colonne_calculee_depuis_l_agregat_et_placement_explicite_prime(config, vault, faux):
    _kanban(config)
    _taches(config.vault.racine)
    assert sujets._agregat([], "retour-humain") == "a_faire"
    assert sujets._agregat(["fait", "cloture"], "retour-humain") == "fait"
    assert sujets._agregat(["en-cours", "retour-humain", "fait"], "retour-humain") == "attente"
    assert sujets._agregat(["a-faire", "en-cours"], "retour-humain") == "en_cours"
    assert sujets._agregat(["a-faire", "fait"], "retour-humain") == "a_faire"
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        fini = s.proposer("Clore l'exercice", ["close", "fermee"])
        sortie["fini"] = fini
        x = s.proposer("Préparer l'assemblée", ["tresorerie"])
        sortie["calc"] = s.lire(x["id"])
        sortie["place"] = s.placer(x["id"], "attente")  # le placement explicite du Manager prime
        sortie["repondu"] = s.repondre(x["id"], "Je m'en occupe.")

    relever(config, vault, faux, etapes)
    assert sortie["fini"]["colonne"] == "fait" and sortie["fini"]["avancement"] == {"faites": 2, "total": 2}
    assert sortie["calc"]["colonne"] == "a_faire" and sortie["calc"]["avancement"] == {"faites": 0, "total": 1}
    assert sortie["place"]["colonne"] == "attente" and not sortie["place"]["calculee"]
    assert sortie["repondu"]["colonne"] == "attente"


def test_colonne_fait_plafonnee_aux_vingt_dernieres(config, vault, faux):
    _kanban(config)
    for i in range(23):
        ecrire(config.vault.racine, f"Projets/C1-Alpha/sujets/fini-{i:02d}.md",
               f"---\ntype: sujet\ntitre: Fini {i}\ncolonne: fait\nupdated: 2026-12-01 10:{i:02d}\n---\n\n# Fini {i}\n")
    ecrire(config.vault.racine, "Projets/C1-Alpha/sujets/ouvert.md",
           "---\ntype: sujet\ntitre: Ouvert\ncolonne: a_faire\nupdated: 2026-11-01 10:00\n---\n\n# Ouvert\n")
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        sortie["court"], sortie["tout"] = s.lister(), s.lister(tout=True)

    relever(config, vault, faux, etapes)
    court = sortie["court"]
    faits = [x["id"] for x in court["sujets"] if x["colonne"] == "fait"]
    assert len(faits) == 20 and court["fait_masques"] == 3 and "fini-22" in faits and "fini-00" not in faits
    assert "ouvert" in [x["id"] for x in court["sujets"]]
    assert len(sortie["tout"]["sujets"]) == 24 and sortie["tout"]["fait_masques"] == 0


def test_consigne_et_rapport_de_supervision_portent_la_factorisation(config, vault, faux):
    _kanban(config)
    _taches(config.vault.racine)

    async def lire(c):
        ent = "\n".join(telegram_assistant.entete(c, c.tache_tri(), "Point"))
        assert "[Synthèse du tableau" in ent and "orch sujet couverture" in ent and "orch sujet proposer" in ent
        assert "Ne duplique jamais une carte de l'utilisateur" in ent and "ne change jamais un statut réel" in ent
        assert "5 à 12 cartes" in ent and "ne repropose pas une carte écartée" in ent
        message = superviseur.Superviseur(c).message(c.tache_tri(), {"constats": []})
        assert sujets.SYNTHESE in message and "- tresorerie — Relancer Geredis" in message
        config.interface = ConfigInterface(mode="avance")
        assert sujets.SYNTHESE not in superviseur.Superviseur(c).message(c.tache_tri(), {"constats": []})

    relever(config, vault, faux, lire)


def test_premiere_ouverture_sans_carte_lance_une_synthese_une_seule_fois(config, vault, faux):
    _kanban(config)
    _taches(config.vault.racine)
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        sortie["1"], n = s.synthese(), len(faux.lances)
        sortie["2"] = s.synthese()
        sortie["n"] = (n, len(faux.lances))

    c, _ = relever(config, vault, faux, etapes)
    assert sortie["1"] == {"lancee": True} and sortie["2"] == {"lancee": False}
    assert sortie["n"][0] == sortie["n"][1] and faux.lances
    message = faux.lances[-1]["message"]
    assert faux.lances[-1]["env"]["ORCH_TACHE"] == c.etat["tache_tri"]
    assert sujets.SYNTHESE in message and "- loyers — Encaisser les loyers" in message
    assert not c.fil.etat["messages"]  # rien n'est écrit au fil par le code


def test_routes_gestes_de_synthese_reserves_et_message_au_manager(config, vault, faux):
    _kanban(config)
    _taches(config.vault.racine)
    config.chemin = config.donnees / "config.toml"
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399") as client:
        tri = client.app.state.telegram.tache_tri()
        mgr = {**H, "X-Orch-Tache": tri}
        corps = {"titre": "Sécuriser la trésorerie <b>SCI</b>", "liens": ["tresorerie"]}
        assert client.post("/api/sujets/proposer", headers=H, json=corps).status_code == 403
        r = client.post("/api/sujets/proposer", headers=mgr, json=corps)
        assert r.status_code == 200 and r.json()["origine"] == "manager"
        a = r.json()["id"]
        b = client.post("/api/sujets/proposer", headers=mgr, json={"titre": "Suivre", "liens": ["loyers"]}).json()["id"]
        assert client.post("/api/sujets/proposer", headers=mgr, json=corps).status_code == 409
        assert [x["id"] for x in client.get("/api/sujets/couverture").json()["taches"]].count("tresorerie") == 0
        # Gestes de l'utilisateur : un message au Manager, refusé à un agent (INV-IDENTITE-2).
        assert client.post(f"/api/sujets/{a}/geste", headers=mgr, json={"geste": "ecarter"}).status_code == 403
        assert client.post("/api/sujets/synthese", headers=mgr).status_code == 403
        r = client.post(f"/api/sujets/{a}/geste", headers=H, json={"geste": "renommer", "texte": "Tenir la trésorerie"})
        assert r.status_code == 200 and r.json()["echanges"][-1]["de"] == "vous"
        assert f'orch sujet renommer {a} "Tenir la trésorerie"' in faux.lances[-1]["message"]
        client.post(f"/api/sujets/{a}/geste", headers=H, json={"geste": "fusionner", "avec": b})
        assert f"orch sujet fusionner {a} {b}" in faux.lances[-1]["message"]
        assert client.post(f"/api/sujets/{a}/geste", headers=H, json={"geste": "fusionner", "avec": a}).status_code == 400
        assert client.post(f"/api/sujets/{a}/geste", headers=H, json={"geste": "voler"}).status_code == 400
        # Gestes du Manager.
        for chemin, corps in ((f"/api/sujets/{a}/renommer", {"titre": "X"}), (f"/api/sujets/{a}/fusionner", {"avec": b}),
                              (f"/api/sujets/{a}/ecarter", {})):
            assert client.post(chemin, headers=H, json=corps).status_code == 403
        assert client.post(f"/api/sujets/{a}/renommer", headers=mgr, json={"titre": "Tenir la trésorerie"}).json()["titre"] == "Tenir la trésorerie"
        assert client.post(f"/api/sujets/{a}/fusionner", headers=mgr, json={"avec": b}).status_code == 200
        assert client.post(f"/api/sujets/{a}/ecarter", headers=mgr, json={}).status_code == 200
        assert client.get("/api/sujets").json()["sujets"] == []
        assert client.post("/api/sujets/proposer", headers=mgr, json={"titre": "Tenir la trésorerie"}).status_code == 409


def test_orch_sujet_gestes_de_synthese(monkeypatch, capsys):
    appels = []
    carte = {"id": "s", "titre": "S", "colonne": "en_cours", "origine": "manager", "demande": "", "echanges": [],
             "avancement": {"faites": 0, "total": 1}, "liens": [{"id": "mere"}]}

    def appeler(methode, chemin, corps=None):
        appels.append((methode, chemin, corps))
        if chemin == "/sujets/couverture":
            return {"taches": [{"id": "mere", "titre": "Mère", "projet": "Alpha", "statut": "a-faire"}]}
        return {"sujets": [carte]} if methode == "GET" else carte

    monkeypatch.setattr(cli, "appeler", appeler)
    monkeypatch.delenv("ORCH_TACHE", raising=False)
    assert cli.main(["sujet", "couverture"]) == 0  # lecture : sans ORCH_TACHE
    assert cli.main(["sujet", "lister"]) == 0
    sortie = capsys.readouterr().out
    assert "- mere — Mère (Alpha ; a-faire)" in sortie and "s [en_cours] (proposé) S" in sortie
    assert cli.main(["sujet", "proposer", "S", "--lier", "mere"]) == 1  # geste du Manager : ORCH_TACHE exigé
    monkeypatch.setenv("ORCH_TACHE", "tri")
    for argv in (["sujet", "proposer", "S", "--lier", "mere", "Projets/C1-Alpha"], ["sujet", "renommer", "s", "T"],
                 ["sujet", "fusionner", "s", "b"], ["sujet", "ecarter", "s"]):
        assert cli.main(argv) == 0, argv
    assert appels[2:] == [
        ("POST", "/sujets/proposer", {"titre": "S", "liens": ["mere", "Projets/C1-Alpha"]}),
        ("POST", "/sujets/s/renommer", {"titre": "T"}),
        ("POST", "/sujets/s/fusionner", {"avec": "b"}),
        ("POST", "/sujets/s/ecarter", {})]
