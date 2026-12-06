"""Paliers de complexité (`chat`, `kanban`, `complet`) : modes, rétrocompatibilité, Kanban 4 colonnes, journal et routage manager."""

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, fiches, telegram_assistant
from orchestrateur.config import ConfigInterface, charger
from orchestrateur.moteur import Moteur
from conftest import ecrire

H = {"X-Orchestrateur": "1"}


def _tache_md(titre: str, statut: str = "a-faire", extra_fm: str = "", corps: str = "") -> str:
    return (f"---\ntype: tache\ntitre: {titre}\nstatut: {statut}\nupdated: 2026-12-05\n{extra_fm}---\n\n"
            f"# {titre}\n\n{corps}")


@pytest.fixture
def client_paliers(config, vault, faux, tmp_path):
    config.chemin = tmp_path / "config.toml"
    config.chemin.write_text('[serveur]\nport = 8399\n', encoding="utf-8")
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url="http://127.0.0.1:8399") as c:
        yield c, app


def test_modes_paliers_et_retrocompatibilite(tmp_path, racine):
    for mode, attendu_palier, attendu_actif in [
        ("chat", "chat", False),
        ("kanban", "kanban", False),
        ("complet", "complet", True),
        ("simple", "complet", False),
        ("avance", "complet", True),
    ]:
        i = ConfigInterface(mode=mode)
        assert i.public()["palier"] == attendu_palier
        assert i.actif("notes") is attendu_actif

    f = tmp_path / "c.toml"
    f.write_text(f'[vault]\nracine = "{racine.as_posix()}"\ntaches = []\n[interface]\nmode = "kanban"\n', encoding="utf-8")
    c = charger(f)
    assert c.interface.mode == "kanban" and c.interface.public()["palier"] == "kanban"


def test_manager_et_agents_gardent_acces_structuration_en_chat_et_kanban(client_paliers):
    c, _ = client_paliers
    # En mode simple : INV-INTERFACE-1 reste strict même avec X-Orch-Tache.
    c.put("/api/interface", headers=H, json={"mode": "simple"})
    assert c.get("/api/vault/notes", headers={**H, "X-Orch-Tache": "mere"}).status_code == 409

    # En paliers chat et kanban : les agents (X-Orch-Tache) peuvent structurer le vault,
    # tandis que les requêtes sans X-Orch-Tache restent soumises au masquage.
    for palier in ("chat", "kanban"):
        r = c.put("/api/interface", headers=H, json={"mode": palier})
        assert r.status_code == 200 and r.json()["palier"] == palier
        assert c.get("/api/alignement", headers=H).status_code == 409
        assert c.get("/api/alignement", headers={**H, "X-Orch-Tache": "mere"}).status_code == 200
        r_lien = c.post("/api/taches/mere/liens", headers={**H, "X-Orch-Tache": "mere"},
                        json={"type": "voir_aussi", "cible": "fille"})
        assert r_lien.status_code != 409


def test_kanban_quatre_colonnes_mapping_exclusions_et_plafond(client_paliers, racine):
    c, app = client_paliers
    # Crée des tâches dans tous les statuts + exclusions (abandonne, pilotage, _meta, tache_tri).
    ecrire(racine, "Projets/C1-Alpha/taches/k-afaire.md", _tache_md("À faire 1", "a-faire"))
    ecrire(racine, "Projets/C1-Alpha/taches/k-confier.md", _tache_md("Confiée", "confier-agent"))
    ecrire(racine, "Projets/C1-Alpha/taches/k-encours.md", _tache_md("En cours 1", "en-cours"))
    ecrire(racine, "Projets/C1-Alpha/taches/k-bloque.md", _tache_md("Bloquée 1", "bloque"))
    ecrire(racine, "Projets/C1-Alpha/taches/k-retour.md",
           _tache_md("Attente humain", app.state.moteur.vault.cfg.statut_retour))
    ecrire(racine, "Projets/C1-Alpha/taches/k-abandon.md", _tache_md("Abandonnée", "abandonne"))
    ecrire(racine, "Projets/C1-Alpha/taches/k-pilotage.md",
           _tache_md("Pilotage", "en-cours", extra_fm="nature: pilotage\n"))
    ecrire(racine, "Projets/C1-Alpha/taches/k-interne.md",
           _tache_md("Système", "a-faire", extra_fm="systeme: true\n"))
    for i in range(4):
        ecrire(racine, f"Projets/C1-Alpha/taches/k-fait-{i}.md",
               _tache_md(f"Terminée {i}", "fait" if i % 2 == 0 else "cloture"))

    # Déclenche la création de la tâche du manager pour vérifier son exclusion.
    tri = app.state.telegram.tache_tri()

    r = c.get("/api/kanban?limite_terminees=2")
    assert r.status_code == 200
    data = r.json()
    cols = {col["id"]: col for col in data["colonnes"]}
    assert list(cols.keys()) == ["a_faire", "en_cours", "bloquee", "terminee"]

    ids_af = {x["id"] for x in cols["a_faire"]["taches"]}
    ids_ec = {x["id"] for x in cols["en_cours"]["taches"]}
    ids_bl = {x["id"] for x in cols["bloquee"]["taches"]}
    ids_tm = {x["id"] for x in cols["terminee"]["taches"]}
    tous_ids = ids_af | ids_ec | ids_bl | ids_tm

    assert {"k-afaire", "k-confier"} <= ids_af
    assert "k-encours" in ids_ec
    assert {"k-bloque", "k-retour"} <= ids_bl
    assert cols["terminee"]["total"] >= 4
    assert len(cols["terminee"]["taches"]) == 2
    assert cols["terminee"]["tronquee"] is True
    assert tri not in tous_ids
    assert "k-abandon" not in tous_ids
    assert "k-pilotage" not in tous_ids
    assert "k-interne" not in tous_ids

    # INV-PALIER-2 : aucune arborescence exposée sur les cartes.
    carte_retour = next(x for x in cols["bloquee"]["taches"] if x["id"] == "k-retour")
    assert carte_retour["attente_humain"] is True
    for cle_interdite in ("conteneur", "fil_ariane", "casquette", "operation"):
        assert cle_interdite not in carte_retour


def test_kanban_detail_journal_chronologique_et_404(client_paliers, racine):
    c, _ = client_paliers
    corps = (
        "## Traces\n"
        "- 2026-12-04 09:00 — Première étape enregistrée\n"
        "- 2026-12-05 11:30 — Validation préparée\n\n"
        f"{fiches.NOTES_DEBUT}\n## Notes\n"
        "<!-- note 2026-12-04 14:15 -->\nPenser à vérifier la mise en page.\n"
        f"{fiches.NOTES_FIN}\n\n"
        f"{fiches.DEBUT}\n## Fiche\n"
        "- **Fait** : maquette validée\n"
        "- **Situation** : prête pour essai\n"
        "- **Prochain pas** : passer en revue\n"
        f"{fiches.FIN}\n"
    )
    ecrire(racine, "Projets/C1-Alpha/taches/k-journal.md", _tache_md("Carte journal", "en-cours", corps=corps))

    assert c.get("/api/kanban/taches/inconnue").status_code == 404
    r = c.get("/api/kanban/taches/k-journal")
    assert r.status_code == 200
    d = r.json()
    assert d["id"] == "k-journal" and d["colonne"] == "en_cours"
    assert d["fiche"]["situation"] == "prête pour essai"
    types = [e["type"] for e in d["journal"]]
    dates = [e["quand"] for e in d["journal"]]
    assert types == ["trace", "note", "trace"]
    assert dates == sorted(dates)
    assert "Penser à vérifier la mise en page." in d["journal"][1]["texte"]


def test_manager_message_avec_tache_kanban_et_consigne_palier(client_paliers, faux):
    c, app = client_paliers
    c.put("/api/interface", headers=H, json={"mode": "kanban"})

    # Tâche inconnue refusée (INV-VAULT-3).
    assert c.post("/api/manager/message", headers=H, json={"texte": "Relance", "tache": "inexistante"}).status_code == 404

    # Vérifier la consigne enrichie avant la première session du manager.
    tri = app.state.telegram.tache_tri()
    ent = "\n".join(telegram_assistant.entete(app.state.telegram, tri, "Point"))
    assert "Mode d'affichage simplifié" in ent
    assert "orch creer" in ent and "ne remonte pas le refus" in ent  # frictions du pilote (rangement, index)

    # Tâche connue : préfixe [Tâche visée depuis le Kanban] et mise à jour de `derniere`.
    r = c.post("/api/manager/message", headers=H, json={"texte": "Fais un point", "tache": "mere"})
    assert r.status_code == 200
    msg = r.json()
    assert msg["tache"] == "mere" and msg["tache_titre"]
    assert app.state.telegram.etat.get("derniere") == "mere"
