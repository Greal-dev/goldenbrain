"""Documents liés (INV-DOCS-1) : détection au point unique des événements d'outils, règle « document », traces, lien
manuel, agrégat d'un projet avec filtre par tâche, archives, suppression d'une tâche, document introuvable, 403."""

import asyncio
import threading

import pytest
from fastapi.testclient import TestClient

from goldenbrain import api, api_appareils, documents, resultat
from goldenbrain.config import ConfigDocuments
from goldenbrain.harnais import Evenement
from goldenbrain.moteur import Moteur
from conftest import OFF_LOOP, RENDU, ecrire, tache_md

BASE = "http://127.0.0.1:8399"
H = {"X-Orchestrateur": "1"}
AGENT = {**H, "X-Orch-Tache": "mere"}
ALPHA = "Projets/C1-Alpha"


def claude(*blocs) -> Evenement:
    """Événement `outil` tel que l'adaptateur Claude le produit : un message assistant, ses blocs `tool_use`."""
    brut = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": n, "input": e} for n, e in blocs]}}
    return Evenement("outil", texte=blocs[0][0], brut=brut)


def jouer(m: Moteur, faux, evenements: list, ident: str = "mere") -> None:
    faux.scenario = [Evenement("session", session="s-1"), *evenements, Evenement("fin", session="s-1", texte=RENDU)]

    async def tour():
        m.soumettre(ident, "travaille")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
    asyncio.run(tour())


@pytest.fixture
def externe(tmp_path):
    d = tmp_path / "bureau"
    d.mkdir()
    return d


@pytest.fixture
def moteur(config, vault, faux):
    config.documents.temporaires = []  # le vault de test vit sous /tmp : la règle des temporaires a son propre test
    return Moteur(config, vault, {"faux": faux})


@pytest.fixture
def client(config, moteur):
    with TestClient(api.creer_app(config, moteur), base_url=BASE) as c:
        yield c


def releve(client, de="mere"):
    r = client.get("/api/documents", params={"de": de})
    assert r.status_code == 200, r.text
    return r.json()


def par_nom(r) -> dict:
    return {x["nom"]: x for x in r["documents"]}


# --- détection : écriture, modification, lecture après recherche, bruit exclu ----------------------------------
def test_detection_sur_les_evenements_d_outils_du_tour(moteur, faux, externe, racine):
    (externe / "existant.docx").write_bytes(b"x")
    (externe / "lu.pdf").write_bytes(b"x")
    (externe / "avant.pdf").write_bytes(b"x")
    ecrire(racine, f"{ALPHA}/annexe.pdf", "x")
    jouer(moteur, faux, [
        claude(("Read", {"file_path": str(externe / "avant.pdf")})),  # lecture directe : consulté
        claude(("Write", {"file_path": str(externe / "neuf.xlsx")})),  # absent : créé
        claude(("Write", {"file_path": str(externe / "existant.docx")})),  # présent : modifié
        claude(("Edit", {"file_path": str(externe / "note.txt")})),
        claude(("Grep", {"pattern": "facture"}), ("Read", {"file_path": str(externe / "lu.pdf")})),  # même message : deux blocs
        claude(("Read", {"file_path": str(racine / ALPHA / "annexe.pdf")})),
        claude(("Write", {"file_path": str(externe / "script.py")})),  # bruit de code
        claude(("Write", {"file_path": str(externe / "node_modules" / "x.md")})),
        claude(("Write", {"file_path": str(externe / ".git" / "x.txt")})),
        claude(("Edit", {"file_path": str(racine / ALPHA / "taches" / "mere.md")})),  # fiche du vault : onglet Notes
    ])
    docs = par_nom(releve_direct(moteur))
    assert {k: v["nature"] for k, v in docs.items()} == {
        "neuf.xlsx": "cree", "existant.docx": "modifie", "note.txt": "modifie", "lu.pdf": "consulte", "annexe.pdf": "consulte", "avant.pdf": "consulte"}
    assert docs["lu.pdf"]["tache"] == "mere" and docs["lu.pdf"]["existe"] is True and docs["neuf.xlsx"]["existe"] is False


def releve_direct(moteur, de="mere"):
    return documents.releve(moteur, de)


def test_detection_codex_et_dossier_de_travail_exclu(moteur, faux, externe, racine):
    depot = externe / "depot"
    depot.mkdir()
    ecrire(racine, f"{ALPHA}/contexte.md", f"---\ntype: contexte\ncasquette: C1-Pro\ndepot: {depot}\nnom: Alpha\n---\n")
    jouer(moteur, faux, [
        Evenement("outil", texte="file_change", brut={"type": "item.completed", "item": {"id": "i1", "type": "file_change", "changes": [
            {"path": str(externe / "rapport.odt"), "kind": "add"}, {"path": str(externe / "vieux.csv"), "kind": "update"},
            {"path": str(externe / "parti.pdf"), "kind": "delete"}, {"path": str(depot / "README.md"), "kind": "update"},
            {"path": "docs/guide.md", "kind": "add"}]}}),  # relatif : sous le dossier de travail, exclu
    ])
    assert {k: v["nature"] for k, v in par_nom(releve_direct(moteur)).items()} == {"rapport.odt": "cree", "vieux.csv": "modifie"}


def test_regle_document_temporaires_par_defaut_et_reglage(config, racine):
    from dataclasses import replace
    defaut = replace(config, documents=ConfigDocuments())
    assert not documents.est_document(defaut, "/tmp/rapport.pdf", racine)
    assert not documents.est_document(defaut, "/var/tmp/rapport.pdf", racine)
    assert documents.est_document(defaut, "/srv/partage/rapport.pdf", racine)
    assert not documents.est_document(defaut, "/srv/partage/app.js", racine)
    assert not documents.est_document(defaut, "relatif/rapport.pdf", racine)
    regle = replace(config, documents=ConfigDocuments(extensions=["pdf"], exclure=["*/Telechargements/*"], temporaires=[]))
    assert not documents.est_document(regle, "/srv/Telechargements/x.pdf", racine)
    assert not documents.est_document(regle, "/srv/partage/x.docx", racine)


def test_une_erreur_de_detection_ne_touche_pas_le_tour(moteur, faux, monkeypatch):
    monkeypatch.setattr(documents, "_gestes", lambda *a: 1 / 0)
    jouer(moteur, faux, [claude(("Write", {"file_path": "/srv/x.pdf"}))])
    assert moteur.vault.tache("mere").fm["statut"] == "retour-humain"


# --- traces ------------------------------------------------------------------------------------------------------
def test_traces_integrees_anciennes_et_nouvelles(client, racine, externe):
    (externe / "devis.pdf").write_bytes(b"x")
    fiche = racine / ALPHA / "taches" / "enfant.md"
    fiche.write_text(fiche.read_text("utf-8") + f"\n## Traces\n- 2026-11-01 10:00 — ancien travail — `{externe / 'ancien.xlsx'}`\n", encoding="utf-8")
    r = client.post("/api/taches/mere/traces", json={"texte": "devis rédigé", "documents": [str(externe / "devis.pdf"), str(externe / "calcul.py")]}, headers=H)
    assert r.status_code == 200, r.text
    assert set(par_nom(releve(client, "mere"))) == {"devis.pdf", "ancien.xlsx"}  # la descendance compte ; le .py, non
    assert set(par_nom(releve(client, "enfant"))) == {"ancien.xlsx"}


# --- ajout manuel, retrait, introuvable ----------------------------------------------------------------------------
def test_lier_a_la_main_retirer_et_introuvable(client, moteur, externe, racine):
    f = externe / "Contrat signé.pdf"
    f.write_bytes(b"x")
    r = client.post("/api/documents/lier", json={"tache": "mere", "chemin": f.as_uri()}, headers=H)  # glissé : file://…
    assert r.status_code == 200, r.text
    assert par_nom(r.json())["Contrat signé.pdf"]["nature"] == "manuel"
    ecrire(racine, f"{ALPHA}/notes/compte-rendu.md", "# CR\n")
    r = client.post("/api/documents/lier", json={"tache": "mere", "chemin": f"{ALPHA}/notes/compte-rendu.md"}, headers=H)
    assert par_nom(r.json())["compte-rendu.md"]["note"] == f"{ALPHA}/notes/compte-rendu.md"  # note liée à la main : ouverte dans GoldenBrain
    assert client.post("/api/documents/lier", json={"tache": "mere", "chemin": str(externe / "absent.pdf")}, headers=H).status_code == 400
    f.unlink()
    x = par_nom(releve(client))["Contrat signé.pdf"]
    assert x["existe"] is False  # disparu du disque : servi « introuvable », jamais retiré d'office
    autre = externe / "garde.pdf"
    autre.write_bytes(b"x")
    documents.noter(moteur, "mere", [(str(autre), "modifie")])
    r = client.post("/api/documents/retirer", json={"tache": "mere", "chemin": str(autre)}, headers=H)
    assert r.status_code == 200 and "garde.pdf" not in par_nom(r.json())
    assert autre.is_file()  # le lien part, le fichier reste
    documents.noter(moteur, "mere", [(str(autre), "cree")])
    assert "garde.pdf" not in par_nom(releve(client))  # la détection ne ramène pas un lien retiré


# --- agrégat d'un projet, filtre par tâche, archives ----------------------------------------------------------------
def test_agregat_projet_par_tache_et_archives(client, moteur, externe, racine):
    for nom in ("a.pdf", "b.pdf", "c.pdf"):
        (externe / nom).write_bytes(b"x")
    documents.noter(moteur, "mere", [(str(externe / "a.pdf"), "cree")])
    documents.noter(moteur, "petit", [(str(externe / "b.pdf"), "modifie")])
    ecrire(racine, f"{ALPHA}/archives/taches/ancienne.md",
           tache_md(statut="fait", titre="Ancienne") + f"\n## Traces\n- 2026-10-01 — fait — `{externe / 'c.pdf'}`\n")
    documents.noter(moteur, "doublon", [(str(externe / "a.pdf"), "cree")])  # autre projet (C2-Beta) : hors agrégat
    r = releve(client, ALPHA)
    assert {(x["nom"], x["tache"]) for x in r["documents"]} == {("a.pdf", "mere"), ("b.pdf", "petit"), ("c.pdf", "ancienne")}
    assert {x["id"]: x["n"] for x in r["taches"]} == {"mere": 1, "petit": 1, "ancienne": 1}
    assert [x["date"] for x in r["documents"]] == sorted((x["date"] for x in r["documents"]), reverse=True)
    assert client.get("/api/documents", params={"de": "inexistant"}).status_code == 404


# --- suppression d'une tâche : fichiers intacts, entrées conservées ------------------------------------------------
def test_suppression_de_tache_garde_fichiers_et_entrees(client, moteur, externe, racine):
    f = externe / "plan.pdf"
    f.write_bytes(b"x")
    ecrire(racine, f"{ALPHA}/taches/jetable.md", tache_md(extra='parent: "[[mere]]"\n', titre="Jetable"))
    documents.noter(moteur, "jetable", [(str(f), "cree")])
    r = client.post("/api/taches/jetable/supprimer", json={}, headers=H)
    assert r.status_code == 200, r.text
    assert not (racine / ALPHA / "taches" / "jetable.md").exists() and f.is_file()
    for de in (ALPHA, "mere"):
        x = par_nom(releve(client, de))["plan.pdf"]
        assert x["supprimee"] is True and x["titre"] == "Jetable"


# --- gestes humains du poste : 403 ----------------------------------------------------------------------------------
def test_ouvrir_poste_seul_et_refuse_aux_agents(client, moteur, externe, monkeypatch):
    f = externe / "ouvrable.pdf"
    f.write_bytes(b"x")
    documents.noter(moteur, "enfant", [(str(f), "cree")])
    ouverts = []
    monkeypatch.setattr(resultat, "ouvrir_systeme", lambda c, url=False: ouverts.append(c))
    for route, corps in (("ouvrir", {"de": ALPHA, "chemin": str(f)}), ("lier", {"tache": "mere", "chemin": str(f)}),
                         ("retirer", {"tache": "enfant", "chemin": str(f)})):
        assert client.post(f"/api/documents/{route}", json=corps, headers=AGENT).status_code == 403
        assert api_appareils.POSTE_SEUL and f"/api/documents/{route}".startswith(api_appareils.POSTE_SEUL)  # appareil distant : 403
    assert not "/api/documents".startswith(api_appareils.POSTE_SEUL)  # la liste se lit comme les notes liées
    r = client.post("/api/documents/ouvrir", json={"de": ALPHA, "chemin": str(f)}, headers=H)
    assert r.status_code == 200, r.text
    assert ouverts == [str(f)]
    assert client.post("/api/documents/ouvrir", json={"de": "mere", "chemin": str(externe / "libre.pdf")}, headers=H).status_code == 404
    f.unlink()
    assert client.post("/api/documents/ouvrir", json={"de": ALPHA, "chemin": str(f)}, headers=H).status_code == 409
    assert ouverts == [str(f)]


# --- fichiers cités dans le texte d'un message de l'agent -----------------------------------------------------
def test_fichier_cite_dans_un_message_entre_au_registre(moteur, faux, racine, externe):
    ecrire(racine, f"{ALPHA}/etat.pdf", "x")
    ecrire(racine, f"{ALPHA}/rapport.docx", "x")
    (externe / "dehors.pdf").write_bytes(b"x")
    texte = (f"- [etat.pdf]({racine / ALPHA / 'etat.pdf'})\n- {ALPHA}/rapport.docx\n- [absent]({racine / ALPHA / 'absent.pdf'})\n"
             f"- [dehors]({externe / 'dehors.pdf'})\n- [web](https://exemple.org/a.pdf)")
    jouer(moteur, faux, [Evenement("texte", texte=texte)])
    jouer(moteur, faux, [Evenement("texte", texte=texte)])  # pas de doublon
    docs = documents.releve(moteur, "mere")["documents"]
    assert sorted((d["nom"], d["nature"]) for d in docs) == [("etat.pdf", "cite"), ("rapport.docx", "cite")]


# --- le disque ne fige jamais le serveur -----------------------------------------------------------------------
@pytest.mark.parametrize("module, name, step", [
    (documents, "releve", "start"), (documents.lecteur, "resoudre", "text"), (documents, "_gestes", "tool")])
def test_un_disque_lent_ne_fige_pas_la_boucle(moteur, faux, racine, monkeypatch, module, name, step):
    """Disque réseau muet (silences de 15 à 53 s constatés) : l'accès attend un feu vert que seule la boucle donne."""
    ecrire(racine, f"{ALPHA}/etat.pdf", "x")
    monkeypatch.setattr(documents, "off_loop", OFF_LOOP)
    entered, released, served, real = threading.Event(), threading.Event(), [], getattr(module, name)

    def slow(*a, **k):
        entered.set()
        served.append(released.wait(2))
        return real(*a, **k)
    monkeypatch.setattr(module, name, slow)
    faux.scenario = [Evenement("session", session="s-1"),
                     *([Evenement("texte", texte=f"- {ALPHA}/etat.pdf")] if step == "text" else []),
                     *([claude(("Write", {"file_path": str(racine / ALPHA / "etat.pdf")}))] if step == "tool" else []),
                     Evenement("fin", session="s-1", texte=RENDU)]

    async def turn():
        moteur.soumettre("mere", "travaille")
        while any(not b.done() for b in moteur.boucles.values()):
            if entered.is_set():
                released.set()
            await asyncio.sleep(0.005)
    asyncio.run(turn())
    assert served and all(served)
    monkeypatch.undo()
    if step != "start":
        assert [d["nom"] for d in documents.releve(moteur, "mere")["documents"]] == ["etat.pdf"]


def test_arret_pendant_la_preparation_ne_lance_rien(moteur, faux, monkeypatch):
    """INV-EXEC-1 : l'arrêt demandé avant que le processus existe vaut aussi ; le harnais n'est pas lancé ensuite."""
    monkeypatch.setattr(documents, "off_loop", OFF_LOOP)
    entered, released = threading.Event(), threading.Event()

    def slow(*_a):
        entered.set()
        released.wait(5)
        return ""
    monkeypatch.setattr(documents, "consigne", slow)

    async def turn():
        moteur.soumettre("mere", "travaille")
        while not entered.is_set():
            await asyncio.sleep(0.005)
        await moteur.arreter("mere")
        released.set()
        while any(not b.done() for b in moteur.boucles.values()):
            await asyncio.sleep(0.005)
    asyncio.run(turn())
    assert faux.lances == [] and moteur.etat_de("mere") == "interrompu"
