"""Tableau des sujets du palier 2 (INV-SUJETS-1..3) : une carte = un sujet formulé par l'utilisateur ; créer, écrire,
déplacer = un message au Manager (fil commun, Telegram), jamais un statut réel ; lier, placer, répondre, préciser =
gestes du Manager seul ; frontmatter de l'utilisateur préservé ; consigne « rattacher avant de créer »."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, cli, miroir, sujets, telegram_assistant
from orchestrateur.config import ConfigInterface, ConfigKanban, ConfigTelegram
from orchestrateur.moteur import Moteur
from orchestrateur.vault import Invalide, NonTrouve
from conftest import ecrire, tache_md
from test_moteur import vider
from test_telegram import relever, tg  # noqa: F401 (fixture)

H = {"X-Orchestrateur": "1"}


def _kanban(config):
    config.interface = ConfigInterface(palier="kanban")
    config.telegram = ConfigTelegram(actif=False, conteneur="Projets/C1-Alpha")


def _statuts(vault) -> dict:
    return {t.id: t.statut for t in vault.index()[0].values()}


def test_creer_un_sujet_est_un_message_au_manager_et_un_fichier_du_vault(config, vault, faux):
    _kanban(config)
    avant = _statuts(vault)
    sortie = {}

    async def creer(c):
        sortie["carte"] = sujets.Sujets(c).creer("Ranger mes factures\nde décembre")

    c, m = relever(config, vault, faux, creer)
    carte = sortie["carte"]
    assert carte["titre"] == "Ranger mes factures de décembre" and carte["colonne"] == "a_faire"
    assert [(e["de"], e["texte"]) for e in carte["echanges"]] == [("vous", "Ranger mes factures de décembre")]
    # INV-SUJETS-1 : un fichier Markdown par sujet, sous l'espace du Manager.
    fichier = config.vault.racine / "Projets/C1-Alpha/sujets" / f"{carte['id']}.md"
    texte = fichier.read_text(encoding="utf-8")
    assert texte.startswith("---\ntype: sujet\ntitre: ") and "colonne: a_faire" in texte and "## Échanges" in texte
    # INV-SUJETS-2 : message au Manager, préfixé du sujet, avec les gestes du tableau.
    message = faux.lances[-1]["message"]
    assert faux.lances[-1]["env"]["ORCH_TACHE"] == c.etat["tache_tri"]
    assert f"[Sujet du tableau] {carte['id']} — Ranger mes factures de décembre" in message
    assert "[Instruction du tableau]" in message and "orch sujet lier" in message and "orch rapprochement" in message
    journal = c.fil.etat["messages"][0]
    assert (journal["de"], journal["canal"], journal["sujet"]) == ("vous", "volet", carte["id"])
    assert journal["texte"].startswith("Nouvelle demande : Ranger mes factures")
    assert any(ev["type"] == "sujets" for ev in vider(m))
    # Aucun statut réel n'a bougé (hors la tâche du Manager, créée au premier message).
    assert {k: v for k, v in _statuts(vault).items() if k != c.etat["tache_tri"]} == avant


def test_deplacer_une_carte_est_un_message_et_ne_change_aucun_statut(config, vault, faux):
    _kanban(config)
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        carte = s.creer("Finir la mère")
        s.lier(carte["id"], "mere")  # le Manager l'a rattachée à une vraie tâche
        avant = _statuts(vault)
        sortie["carte"] = s.demander(carte["id"], "fait")
        sortie["avant"] = avant

    c, _ = relever(config, vault, faux, etapes)
    carte = sortie["carte"]
    assert carte["colonne"] == "a_faire" and carte["demande"] == "fait"  # la colonne reste au Manager
    hors_manager = lambda d: {k: v for k, v in d.items() if k != c.etat["tache_tri"]}  # noqa: E731
    assert hors_manager(_statuts(vault)) == hors_manager(sortie["avant"]) and vault.tache("mere").statut == "a-faire"
    message = faux.lances[-1]["message"]
    assert "[Geste sur le tableau] déplacement demandé : a_faire → fait" in message
    assert "[instruction] Je place ce sujet dans « Fait »." in message
    assert c.fil.etat["messages"][-1]["texte"] == "[Finir la mère] Je place ce sujet dans « Fait »."
    with pytest.raises(Invalide):
        sujets.Sujets(c).demander(carte["id"], "bloquee")


def test_gestes_du_manager_lier_placer_repondre_preciser_et_telegram(config, vault, faux, tg):
    config.interface = ConfigInterface(palier="kanban")
    ecrire(config.vault.racine, "Projets/C2-Beta/taches/beta-faite.md", tache_md(statut="fait", titre="Beta faite"))
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        carte = s.creer("Clore l'année")
        ident = carte["id"]
        # Sujet couvrant deux tâches de deux projets et un projet parent.
        for cible in ("mere", "[[beta-faite]]", "Projets/C1-Alpha"):
            s.lier(ident, cible)
        with pytest.raises(NonTrouve):
            s.lier(ident, "inconnue")  # INV-VAULT-3
        sortie["liee"] = s.lire(ident)
        s.placer(ident, "en_cours")
        sortie["preciser"] = s.repondre(ident, "Pour quelle date ?", colonne="attente")
        s.message(ident, "Avant le 31")
        sortie["reponse"] = s.repondre(ident, "C'est noté, je relance la mère.")
        s.lier(ident, "mere", retirer=True)
        sortie["final"] = s.lire(ident)
        await miroir.vider(c)

    c, _ = relever(config, vault, faux, etapes)
    liee = sortie["liee"]
    assert [(x["id"], x["type"]) for x in liee["liens"]] == [
        ("mere", "tache"), ("beta-faite", "tache"), ("Projets/C1-Alpha", "projet")]
    assert liee["avancement"] == {"faites": 1, "total": 2}
    assert sortie["preciser"]["colonne"] == "attente"
    assert sortie["reponse"]["echanges"][-1] == {**sortie["reponse"]["echanges"][-1], "de": "manager",
                                                 "texte": "C'est noté, je relance la mère."}
    assert [x["id"] for x in sortie["final"]["liens"]] == ["beta-faite", "Projets/C1-Alpha"]
    # INV-MANAGER-2 : la réponse sur la carte paraît au fil et part sur Telegram, une fois.
    paroles = [m["texte"] for m in c.fil.etat["messages"] if m["de"] == "manager" and m.get("sujet")]
    assert paroles == ["[Clore l'année] Pour quelle date ?", "[Clore l'année] C'est noté, je relance la mère."]
    envoyes = [e["text"] for e in tg.envoyes]
    assert sum("[Clore l'année] C'est noté" in x for x in envoyes) == 1
    assert any(x.endswith("[Clore l'année] Avant le 31") for x in envoyes)  # « (depuis GoldenBrain) » en tête


def test_frontmatter_de_l_utilisateur_preserve(config, vault, faux):
    _kanban(config)
    tete = ("---\ntype: sujet\ntitre: Mon sujet à moi\n# note de l'utilisateur\ntags: [perso, 2026]\n"
            "colonne: a_faire\nliens:\n  - \"[[mere]]\"\nperso:  valeur   libre\ncreated: 2026-12-01 09:00\n---\n")
    corps = "\n# Mon sujet à moi\n\nMes notes.\n\n## Échanges\n- 2026-12-01 09:00 — vous : Mon sujet à moi\n"
    chemin = ecrire(config.vault.racine, "Projets/C1-Alpha/sujets/mon-sujet.md", tete + corps)
    sortie = {}

    async def etapes(c):
        s = sujets.Sujets(c)
        assert [x["id"] for x in s.lire("mon-sujet")["liens"]] == ["mere"]
        s.lier("mon-sujet", "enfant")
        s.placer("mon-sujet", "en_cours")
        sortie["carte"] = s.repondre("mon-sujet", "Bien reçu.")

    relever(config, vault, faux, etapes)
    texte = chemin.read_text(encoding="utf-8")
    for ligne in ("titre: Mon sujet à moi\n", "# note de l'utilisateur\n", "tags: [perso, 2026]\n",
                  "perso:  valeur   libre\n", "created: 2026-12-01 09:00\n", "Mes notes.\n"):
        assert ligne in texte
    assert 'liens: ["[[mere]]", "[[enfant]]"]' in texte and "colonne: en_cours" in texte
    assert texte.count("## Échanges") == 1 and texte.rstrip().endswith("manager : Bien reçu.")
    assert sortie["carte"]["avancement"] == {"faites": 0, "total": 2}


def test_routes_gestes_reserves_et_dossier_regle(config, vault, faux):
    _kanban(config)
    config.kanban = ConfigKanban(dossier="Sujets/tableau")
    config.chemin = config.donnees / "config.toml"
    with TestClient(api.creer_app(config, Moteur(config, vault, {"faux": faux})), base_url="http://127.0.0.1:8399") as client:
        assert client.post("/api/sujets", headers={**H, "X-Orch-Tache": "mere"}, json={"texte": "x"}).status_code == 403
        r = client.post("/api/sujets", headers=H, json={"texte": "<b>gras</b> et propre"})
        assert r.status_code == 200
        ident = r.json()["id"]
        assert (config.vault.racine / "Sujets/tableau" / f"{ident}.md").is_file()
        lu = client.get("/api/sujets").json()
        assert lu["colonnes"] == ["a_faire", "en_cours", "attente", "fait"] and lu["sujets"][0]["titre"] == "<b>gras</b> et propre"
        assert client.post(f"/api/sujets/{ident}/deplacer", headers=H, json={"colonne": "en_cours"}).json()["demande"] == "en_cours"
        assert client.post(f"/api/sujets/{ident}/message", headers=H, json={"texte": " "}).status_code == 400
        assert client.get("/api/sujets/inconnu").status_code == 404
        assert client.post("/api/sujets/../message", headers=H, json={"texte": "x"}).status_code in (404, 405)
        # INV-SUJETS-3 : l'utilisateur (sans en-tête) comme une autre tâche sont refusés ; le Manager place.
        tri = client.app.state.telegram.etat["tache_tri"]
        for entetes in (H, {**H, "X-Orch-Tache": "mere"}):
            assert client.post(f"/api/sujets/{ident}/colonne", headers=entetes, json={"colonne": "fait"}).status_code == 403
        r = client.post(f"/api/sujets/{ident}/reponse", headers={**H, "X-Orch-Tache": tri},
                        json={"texte": "C'est fait.", "colonne": "fait"})
        assert r.status_code == 200 and r.json()["colonne"] == "fait" and r.json()["demande"] == ""
        assert client.get("/api/kanban").status_code == 404  # remplacé, pas déprécié


def test_orch_sujet_appelle_les_gestes_du_manager(monkeypatch, capsys):
    appels = []
    carte = {"id": "s", "titre": "S", "colonne": "attente", "demande": "", "echanges": [], "avancement": {"faites": 1, "total": 2},
             "liens": [{"id": "mere"}, {"id": "Projets/C1-Alpha"}]}

    def appeler(methode, chemin, corps=None):
        appels.append((methode, chemin, corps))
        return {"sujets": [carte]} if methode == "GET" else carte

    monkeypatch.setattr(cli, "appeler", appeler)
    monkeypatch.delenv("ORCH_TACHE", raising=False)
    assert cli.main(["sujet", "lister"]) == 0
    assert "s [attente] S — mere, Projets/C1-Alpha (1/2 faites)" in capsys.readouterr().out
    assert cli.main(["sujet", "deplacer", "s", "fait"]) == 1  # geste du Manager : ORCH_TACHE exigé
    monkeypatch.setenv("ORCH_TACHE", "tri")
    for argv in (["sujet", "lier", "s", "mere", "Projets/C1-Alpha"], ["sujet", "delier", "s", "mere"],
                 ["sujet", "deplacer", "s", "en_cours"], ["sujet", "repondre", "s", "Fait.", "--colonne", "fait"],
                 ["sujet", "preciser", "s", "Laquelle ?"]):
        assert cli.main(argv) == 0, argv
    assert [(m, c, b) for m, c, b in appels[1:]] == [
        ("POST", "/sujets/s/lier", {"cible": "mere", "retirer": False}),
        ("POST", "/sujets/s/lier", {"cible": "Projets/C1-Alpha", "retirer": False}),
        ("POST", "/sujets/s/lier", {"cible": "mere", "retirer": True}),
        ("POST", "/sujets/s/colonne", {"colonne": "en_cours"}),
        ("POST", "/sujets/s/reponse", {"texte": "Fait.", "colonne": "fait"}),
        ("POST", "/sujets/s/reponse", {"texte": "Laquelle ?", "colonne": "attente"})]


def test_consigne_du_manager_rattacher_avant_de_creer(config, vault, faux):
    _kanban(config)

    async def lire(c):
        ent = "\n".join(telegram_assistant.entete(c, c.tache_tri(), "Point"))
        assert "Mode d'affichage simplifié" in ent and "Tableau des sujets" in ent
        assert "Rattache avant de créer" in ent and "orch sujet lier" in ent and "orch sujet preciser" in ent
        assert "orch rapprochement" in ent and "crée seulement si rien ne correspond" in ent

    relever(config, vault, faux, lire)
    assert "Rattache d'abord à l'existant" in sujets.GESTES and "ne crée (`orch creer`) que si rien ne correspond" in sujets.GESTES
