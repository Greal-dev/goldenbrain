"""Développement en tâche unique (INV-UNIQUE-1, INV-UNIQUE-2) : activation, routage d'une demande en ligne,
journal à la livraison, aperçu, mutualisation par statut, exclusions, idempotence, reprise, défaire, liens vers
une fiche archivée, refus des agents et des appareils."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, api_appareils, api_executeurs, cli, fiches, liens, mutualisation, tache_unique, logbook_files
from goldenbrain.moteur import Moteur
from conftest import ecrire, scenario_ok, tache_md

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
ALPHA = "Projets/C1-Alpha"


@pytest.fixture
def moteur(config, vault, faux):
    config.vault.taches.append("Projets/*/*/taches/*.md")  # comme la configuration livrée : `archives/taches` y répond
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(moteur):
    with TestClient(api.creer_app(moteur.config, moteur), base_url=BASE) as c:
        yield c


def activer(client) -> str:
    r = client.post("/api/developpement/reglage", json={"conteneur": ALPHA, "mode": "tache-unique"}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()["tache"]


def lignes(vault, ident):
    return fiches.lire_lignes(fiches.lire(vault.tache(ident).chemin))


def journal(racine) -> str:
    return (racine / ALPHA / tache_unique.JOURNAL).read_text("utf-8")


# --- activation ---------------------------------------------------------------------------------------------
def test_activer_cree_la_tache_unique_et_son_journal_lie(client, vault, racine):
    u = activer(client)
    contexte = (racine / ALPHA / "contexte.md").read_text("utf-8")
    assert "developpement: tache-unique" in contexte and f"tache_unique: {u}" in contexte
    assert contexte.startswith("---\ntype: contexte\ncasquette: C1-Pro\n")  # INV-VAULT-1 : le reste intact
    assert journal(racine).startswith("---\ntype: journal\n") and "# Journal de développement" in journal(racine)
    assert f"[[{ALPHA}/journal-de-developpement]]" in logbook_files.read_with_log(vault.tache(u).chemin)
    vue = client.get("/api/developpement", params={"conteneur": ALPHA}).json()
    assert vue["mode"] == "tache-unique" and vue["perimetre"] == ALPHA and vue["tache"] == u
    assert vue["journal"] == f"{ALPHA}/journal-de-developpement.md"
    assert activer(client) == u  # réactiver ne crée pas une seconde tâche unique


def test_sous_projet_herite_et_peut_se_soustraire(client, vault, racine):
    ecrire(racine, f"{ALPHA}/Sous/contexte.md", "---\ntype: contexte\n---\n")
    ecrire(racine, f"{ALPHA}/Sous/taches/s.md", tache_md(titre="Sous-tâche"))
    vault._index = None
    activer(client)
    assert tache_unique.perimetre(vault, f"{ALPHA}/Sous") == ALPHA
    assert client.post("/api/taches", json={"titre": "Idée du sous-projet", "parent": "s"}, headers=H).json()["tache_unique"]
    (racine / ALPHA / "Sous/contexte.md").write_text("---\ntype: contexte\ndeveloppement: normal\n---\n", "utf-8")
    assert tache_unique.perimetre(vault, f"{ALPHA}/Sous") is None


def test_mode_inconnu_refuse(client):
    r = client.post("/api/developpement/reglage", json={"conteneur": ALPHA, "mode": "tout"}, headers=H)
    assert r.status_code == 400


# --- 403 : geste humain au poste ----------------------------------------------------------------------------
@pytest.mark.parametrize("chemin,corps", [
    ("/api/developpement/reglage", {"conteneur": ALPHA, "mode": "tache-unique"}),
    ("/api/developpement/mutualisation", {"conteneur": ALPHA}),
    ("/api/developpement/mutualisation/defaire", {"conteneur": ALPHA})])
def test_agent_et_jeton_refuses(client, chemin, corps):
    for entete in ({"X-Orch-Tache": "mere"}, {api_executeurs.ENTETE: "jeton"}):
        assert client.post(chemin, json=corps, headers={**H, **entete}).status_code == 403


def test_appareil_distant_refuse(client, monkeypatch):
    monkeypatch.setattr(api_appareils, "refus", lambda *a: None)  # appareil appairé : la garde le laisse passer
    monkeypatch.setattr(api_executeurs, "distante", lambda config, request: True)
    r = client.post("/api/developpement/reglage", json={"conteneur": ALPHA, "mode": "tache-unique"}, headers=H)
    assert r.status_code == 403


# --- routage d'une nouvelle demande -------------------------------------------------------------------------
def test_formulaire_devient_ligne_a_faire_sans_nouvelle_tache(client, vault):
    u = activer(client)
    avant = set(vault.index()[0])
    r = client.post("/api/taches", json={"titre": "Ajouter un export CSV", "description": "Depuis la vue liste, un bouton.",
                                         "conteneur": ALPHA}, headers=H)
    assert r.status_code == 201 and r.json()["id"] == u and r.json()["tache_unique"]
    assert set(vault.index()[0]) == avant
    assert lignes(vault, u)[-1] | {"date": ""} == {"fait": False, "texte": "Ajouter un export CSV", "date": "",
                                                    "auteur": "moi", "lien": ""}
    assert "Ajouter un export CSV : Depuis la vue liste, un bouton." in logbook_files.read_with_log(vault.tache(u).chemin)


def test_nouvelle_tache_sous_une_tache_du_projet_devient_ligne(client, vault):
    u = activer(client)
    r = client.post("/api/taches", json={"titre": "Sous la mère", "parent": "mere"}, headers=H)
    assert r.json()["id"] == u and lignes(vault, u)[-1]["texte"] == "Sous la mère"


def test_orch_creer_devient_ligne_ia(client, vault):
    u = activer(client)
    r = client.post("/api/taches", json={"titre": "Corriger le tri", "description": "Le tri par date est inversé ici.",
                                         "de": "orch", "conteneur": ALPHA}, headers=H)
    assert r.json()["id"] == u and lignes(vault, u)[-1]["auteur"] == "ia"


def test_deleguer_depuis_une_autre_tache_du_perimetre_devient_ligne(client, vault):
    u = activer(client)
    r = client.post("/api/taches", json={"titre": "Relever les quotas", "description": "Objectif : lire les quotas.",
                                         "parent": "mere"}, headers={**H, "X-Orch-Tache": "mere"})
    assert r.json()["id"] == u and lignes(vault, u)[-1]["texte"] == "Relever les quotas"


def test_deleguer_depuis_la_tache_unique_cree_une_sous_tache_repliee(client, vault):
    u = activer(client)
    r = client.post("/api/taches", json={"titre": "Branche export", "description": "Développer l'export sur sa branche.",
                                         "parent": u}, headers={**H, "X-Orch-Tache": u})
    assert r.status_code == 201 and r.json()["id"] != u
    assert vault.detail(r.json()["id"])["parent"] == u  # sous la tâche unique, jamais au premier niveau


def test_hors_perimetre_creation_ordinaire(client, vault):
    activer(client)
    r = client.post("/api/taches", json={"titre": "Tâche Beta neuve", "conteneur": "Projets/C2-Beta"}, headers=H)
    assert r.status_code == 201 and not r.json().get("tache_unique")


def test_demande_rouvre_la_tache_unique_close(client, vault):
    u = activer(client)
    vault.poser_statut(u, "fait")
    client.post("/api/taches", json={"titre": "Encore une idée", "conteneur": ALPHA}, headers=H)
    assert vault.tache(u).statut == "a-faire"


def test_cli_creer_et_deleguer_disent_la_ligne(monkeypatch, capsys):
    rep = {"id": "u1", "titre": "Développement — Alpha", "ligne": 2, "tache_unique": True}
    journal_ = []
    monkeypatch.setattr(cli, "appeler", lambda m, c, corps=None: journal_.append((m, c)) or rep)
    monkeypatch.setenv("ORCH_TACHE", "t1")
    assert cli.main(["creer", "Export", "--description", "Un export CSV de la liste."]) == 0
    assert cli.main(["deleguer", "Quotas", "Objectif : relever les quotas"]) == 0
    sortie = capsys.readouterr().out
    assert sortie.count("demande ajoutée en ligne à u1") == 2
    assert journal_ == [("POST", "/taches"), ("POST", "/taches")]  # ni lien ni lancement après une ligne


# --- journal à la livraison ---------------------------------------------------------------------------------
def test_ligne_cochee_de_la_tache_unique_entre_au_journal(client, vault, racine):
    u = activer(client)
    client.post(f"/api/taches/{u}/lignes", json={"texte": "Bouton d'export"}, headers=H)
    client.post(f"/api/taches/{u}/lignes/basculer", json={"index": 0}, headers=H)
    assert "— Bouton d'export" in journal(racine)


def test_journal_garde_la_plus_recente_entree_en_haut_sous_l_en_tete(client, vault, racine):
    activer(client)
    tache_unique.ajouter_entrees(vault, ALPHA, [tache_unique.entree("Ancienne", "2026-01-02"),
                                                tache_unique.entree("Récente", "2026-03-04")])
    tache_unique.ajouter_entrees(vault, ALPHA, [tache_unique.entree("Moyenne", "2026-02-03")])
    texte = journal(racine)
    assert texte.index("# Journal de développement") < texte.index("— Moyenne") < texte.index("— Récente")
    assert texte.index("— Récente") < texte.index("— Ancienne")
    tache_unique.ajouter_entrees(vault, ALPHA, [tache_unique.entree("Moyenne", "2026-02-03")])
    assert journal(racine).count("— Moyenne") == 1


def test_tache_du_perimetre_terminee_entre_au_journal(client, config, vault, faux, racine):
    activer(client)
    faux.scenario = scenario_ok(rendu="<fiche>\nstatut: terminee\nfait: tout\nresultat: Export livré. Détails.\n"
                                      "essai: ouvrir la liste\nprochain_pas:\n</fiche>")

    async def tour():
        m = Moteur(config, vault, {"faux": faux})
        m.soumettre("enfant", "go")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
    asyncio.run(tour())
    texte = journal(racine)
    assert "— Enfant" in texte and "Export livré." in texte and "Détails" not in texte
    assert "ouvrir la liste" in texte and "[[enfant]]" in texte


# --- mutualisation ------------------------------------------------------------------------------------------
@pytest.fixture
def monde(client, vault, racine):
    for nom, statut, extra, titre in (
            ("close", "cloture", "", "Ancienne close"), ("faite", "fait", "", "Ancienne faite"),
            ("abandon", "abandonne", "", "Ancienne abandonnée"), ("encours", "en-cours", "", "Travail en cours"),
            ("question", "retour-humain", "commentaire: Choisir A ou B ?\n", "Question posée"),
            ("routine", "en-cours", "nature: routine\nprogramme: chaque jour 08:00\n", "Routine du projet"),
            ("integ", "en-cours", "nature: permanente\n", "Intégrer les branches"),
            ("alimentee", "a-faire", "", "Cible alimentée"),
            ("moi", "a-faire", "executant: humain\n", "Menée par moi")):
        ecrire(racine, f"{ALPHA}/taches/{nom}.md", tache_md(statut, extra, titre))
    ecrire(racine, f"{ALPHA}/taches/source.md", tache_md("fait", "alimente: [alimentee]\n", "Source close"))
    ecrire(racine, f"{ALPHA}/taches/attend.md", tache_md("a-faire", "prerequis: [close]\nexecutant: humain\n", "Attend la close"))
    vault._index = None
    return activer(client)


def test_apercu_classe_par_statut_et_liste_les_exclusions(client, monde):
    p = client.get("/api/developpement/mutualisation", params={"conteneur": ALPHA}).json()
    ids = {g: {x["id"] for x in p[g]} for g in ("archiver", "convertir", "questions", "laisser")}
    assert ids["archiver"] == {"close", "faite", "abandon", "source"}
    assert ids["convertir"] == {"encours", "mere", "enfant", "petit"}
    assert ids["questions"] == {"question"}
    motifs = {x["id"]: x["motif"] for x in p["laisser"]}
    assert motifs == {"routine": "routine", "integ": "permanente", "alimentee": "integration", "moi": "humain",
                      "attend": "humain"}
    assert p["comptes"]["fait"] == 2 and monde not in str(p["archiver"] + p["convertir"])


def test_tour_actif_jamais_touche(client, moteur, monde):
    moteur.etats["encours"] = "en_cours"
    p = mutualisation.apercu(moteur, ALPHA)
    assert {"id": "encours", "titre": "Travail en cours", "statut": "en-cours", "motif": "tour"} in p["laisser"]


def test_mutualiser_range_journal_lignes_questions_et_archive_verbatim(client, vault, racine, monde):
    octets = (racine / ALPHA / "taches/close.md").read_bytes()
    r = client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H)
    assert r.status_code == 200 and r.json()["total"] == 9
    assert (racine / ALPHA / "archives/taches/close.md").read_bytes() == octets  # INV-VAULT-1 : tel quel
    assert not (racine / ALPHA / "taches/close.md").exists()
    texte = journal(racine)
    assert all(f"[[{k}]]" in texte for k in ("close", "faite", "abandon", "source")) and "— Ancienne close" in texte
    ls = {x["lien"]: x for x in lignes(vault, monde)}
    assert {"[[encours]]", "[[mere]]", "[[enfant]]", "[[petit]]"} <= set(ls) and not ls["[[mere]]"]["fait"]
    corps = fiches.lire(vault.tache(monde).chemin)
    assert corps.index("## Questions en attente") < corps.index("orchestrateur:lignes")
    assert "- Choisir A ou B ? — [[question]]" in corps
    restantes = {k for k, t in vault.index()[0].items() if t.conteneur == ALPHA}
    assert restantes == {monde, "routine", "integ", "alimentee", "moi", "attend"}
    arbre = client.get("/api/arbre").text
    assert "Ancienne close" not in arbre and "Travail en cours" not in arbre


def test_lien_vers_une_fiche_archivee_ni_casse_ni_attente_et_lisible(client, vault, monde):
    client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H)
    assert liens.attente_de(vault.index()[0], "attend", vault.cfg.statuts_ouverts) is None
    vue = client.get("/api/taches/attend").json()["liens"]
    assert vue["attend"] == [] and vue["casses"] == []
    lu = client.get("/api/taches/close")
    assert lu.status_code == 200 and lu.json()["archivee"] and lu.json()["titre"] == "Ancienne close"
    assert cli.rendre_tache(lu.json())[0] == "# Ancienne close"


def test_mutualiser_est_idempotent(client, vault, racine, monde):
    client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H)
    avant = (journal(racine), fiches.lire(vault.tache(monde).chemin))
    r = client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H)
    assert r.json()["total"] == 0
    assert (journal(racine), fiches.lire(vault.tache(monde).chemin)) == avant


def test_reprise_apres_coupure(client, moteur, vault, racine, monde, monkeypatch):
    vrai, n = mutualisation.os.rename, []

    def coupe(a, b):
        if len(n) == 3:
            raise KeyboardInterrupt("coupure")
        n.append(a)
        vrai(a, b)
    monkeypatch.setattr(mutualisation.os, "rename", coupe)
    with pytest.raises(KeyboardInterrupt):
        mutualisation.mutualiser(moteur, ALPHA)
    monkeypatch.setattr(mutualisation.os, "rename", vrai)
    assert mutualisation.etat(moteur, ALPHA)["etat"] == "en_cours"
    r = mutualisation.mutualiser(moteur, ALPHA)
    assert r["total"] == 9 and len(list((racine / ALPHA / "archives/taches").glob("*.md"))) == 9
    assert journal(racine).count("[[close]]") == 1
    assert sum(x["lien"] == "[[mere]]" for x in lignes(vault, monde)) == 1


def test_defaire_remet_tout_en_place(client, vault, racine, monde):
    avant_u = fiches.lire(vault.tache(monde).chemin)
    avant_j = journal(racine)
    client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H)
    assert client.get("/api/developpement", params={"conteneur": ALPHA}).json()["mutualisation"]["annulable"]
    r = client.post("/api/developpement/mutualisation/defaire", json={"conteneur": ALPHA}, headers=H)
    assert r.status_code == 200
    assert (racine / ALPHA / "taches/close.md").is_file() and not (racine / ALPHA / "archives").exists()
    assert fiches.lire(vault.tache(monde).chemin) == avant_u and journal(racine) == avant_j
    assert "close" in vault.index()[0]


def test_defaire_refuse_apres_une_nouvelle_ecriture(client, vault, monde):
    client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H)
    client.post("/api/taches", json={"titre": "Demande d'après", "conteneur": ALPHA}, headers=H)
    r = client.post("/api/developpement/mutualisation/defaire", json={"conteneur": ALPHA}, headers=H)
    assert r.status_code == 409 and "close" not in vault.index()[0]


def test_mutualiser_sans_activation_refuse(client):
    assert client.post("/api/developpement/mutualisation", json={"conteneur": ALPHA}, headers=H).status_code == 409


# --- opération et pilotage : jamais convertis -----------------------------------------------------------------
ROUTINE = {"titre": "Routine LinkedIn : repérer des profils actifs et les inviter à tester l'outil",
           "description": "Routine quotidienne : parcourir le fil LinkedIn, repérer qui publie, les contacter puis "
                          "les inviter à donner leur retour, selon le plan de communication."}


@pytest.mark.parametrize("entete,corps", [
    ({}, ROUTINE),  # écran
    ({}, ROUTINE | {"de": "orch"}),  # orch creer, assistant, Telegram, mail
    ({"X-Orch-Tache": "mere"}, ROUTINE),
    ({}, {"titre": "Relancer le client", "description": "Un mail de relance à envoyer."}),
    ({}, {"titre": "Choisir la licence", "description": "Décision à prendre sur la diffusion."}),
    ({}, {"titre": "Sujet libre", "description": "Sans aucun indice ici.", "genre": "pilotage"})])
def test_operation_et_pilotage_restent_des_taches(client, vault, entete, corps):
    u = activer(client)
    avant = lignes(vault, u)
    r = client.post("/api/taches", json=corps | {"conteneur": ALPHA}, headers={**H, **entete})
    assert r.status_code == 201 and not r.json().get("tache_unique"), r.text
    t = vault.tache(r.json()["id"])
    assert t.conteneur == ALPHA and t.fm["genre"] in ("operation", "pilotage") and lignes(vault, u) == avant


def test_agent_non_refuse_pour_melange_avec_la_tache_unique(client, vault, racine):
    ecrire(racine, f"{ALPHA}/Neuf/contexte.md", "---\ntype: contexte\n---\n")
    vault._index = None
    u = client.post("/api/developpement/reglage", json={"conteneur": f"{ALPHA}/Neuf", "mode": "tache-unique"},
                    headers=H).json()["tache"]
    ecrire(racine, f"{ALPHA}/Neuf/taches/code.md", tache_md(extra="genre: developpement\n", titre="Corriger le code"))
    vault._index = None
    r = client.post("/api/taches", json=ROUTINE | {"conteneur": f"{ALPHA}/Neuf", "de": "orch"}, headers=H)
    assert r.status_code == 201 and r.json()["id"] != u, r.text


@pytest.mark.parametrize("corps", [
    {"titre": "Corriger le bug des routines", "description": "La routine de relance envoie deux mails au contact."},
    {"titre": "Idée en vrac", "description": "Sans aucun indice ici."},  # indéterminée : comportement d'avant
    {"titre": "Envoyer le mail", "description": "Texte.", "genre": "developpement"}])
def test_developpement_et_indetermine_deviennent_des_lignes(client, vault, corps):
    u = activer(client)
    r = client.post("/api/taches", json=corps | {"conteneur": ALPHA}, headers=H)
    assert r.json()["id"] == u and r.json()["tache_unique"]


def test_sous_tache_indeterminee_suit_sa_mere_hors_developpement(client, vault, racine):
    ecrire(racine, f"{ALPHA}/taches/veille.md", tache_md(extra="nature: routine\n", titre="Tour du matin"))
    vault._index = None
    activer(client)
    r = client.post("/api/taches", json={"titre": "Préparer la liste", "parent": "veille",
                                         "description": "Écrire la liste du matin."},
                    headers={**H, "X-Orch-Tache": "veille"})
    assert r.status_code == 201 and not r.json().get("tache_unique"), r.text


def test_mutualiser_laisse_operation_et_pilotage_ouverts(client, vault, racine):
    for nom, extra, titre in (("post", "genre: pilotage\n", "Annonce"), ("relance", "", "Relancer le contact")):
        ecrire(racine, f"{ALPHA}/taches/{nom}.md", tache_md("a-faire", extra, titre))
    vault._index = None
    activer(client)
    p = client.get("/api/developpement/mutualisation", params={"conteneur": ALPHA}).json()
    motifs = {x["id"]: x["motif"] for x in p["laisser"]}
    assert motifs["post"] == motifs["relance"] == "hors_developpement"
    assert not {"post", "relance"} & {x["id"] for g in ("convertir", "questions") for x in p[g]}


# --- création répétée à l'identique ---------------------------------------------------------------------------
def test_creation_repetee_ni_seconde_ligne_ni_second_message(client, moteur, vault, monkeypatch):
    u = activer(client)
    envois = []
    monkeypatch.setattr(moteur, "soumettre", lambda ident, texte, *a, **k: envois.append(ident))
    corps = {"titre": "Ajouter un export", "description": "Un export CSV de la liste.", "conteneur": ALPHA,
             "lancer": True, "de": "orch"}
    un = client.post("/api/taches", json=corps, headers=H).json()
    deux = client.post("/api/taches", json=corps, headers=H).json()
    assert deux["doublon"] and deux["ligne"] == un["ligne"] and envois == [u]
    assert [x["texte"] for x in lignes(vault, u)] == ["Ajouter un export"]
    assert logbook_files.read_with_log(vault.tache(u).chemin).count("Un export CSV de la liste.") == 1
    # une description différente, ou la même demande après livraison, reste une demande neuve
    client.post("/api/taches", json=corps | {"description": "Aussi en tableur."}, headers=H)
    assert len(lignes(vault, u)) == 2 and envois == [u, u]
    for i in (0, 1):
        client.post(f"/api/taches/{u}/lignes/basculer", json={"index": i}, headers=H)
    assert not client.post("/api/taches", json=corps, headers=H).json().get("doublon")
