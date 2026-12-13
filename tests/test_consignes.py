"""Consignes et skills (INV-CONSIGNES-1) : inventaire, lecture, écriture avec copie de secours, refus (traversée,
lien sortant, binaire, secret, agent, appareil distant), tâche « Optimiser » créée et lancée avec sa mission."""

import time

import pytest
from fastapi.testclient import TestClient

from conftest import PORT, ecrire
from goldenbrain import api, api_executeurs, consignes
from goldenbrain.moteur import Moteur

H = {"X-Orchestrateur": "1"}
ROUTE = "/api/consignes"


@pytest.fixture
def maison(tmp_path, monkeypatch):
    m = tmp_path / "maison"
    ecrire(m, ".claude/CLAUDE.md", "# Global\n")
    ecrire(m, ".claude/rules/style.md", "Style.\n")
    ecrire(m, ".claude/skills/revue/SKILL.md", "---\nname: revue\ndescription: Relire du code\n---\n# Revue\n")
    ecrire(m, ".claude/skills/revue/references/guide.md", "Guide.\n")
    ecrire(m, ".claude/skills/revue/scripts/lancer.sh", "echo ok\n")
    ecrire(m, ".claude/skills/revue/.env", "CLE=xyz\n")
    (m / ".claude/skills/revue/image.bin").write_bytes(b"\x89PNG\x00\x01")
    ecrire(m, ".codex/AGENTS.md", "# Codex\n")
    monkeypatch.setenv("ORCH_ACCUEIL_HOME", str(m))
    return m


@pytest.fixture
def client(config, vault, faux, maison):
    app = api.creer_app(config, Moteur(config, vault, {"faux": faux}))
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as c:
        yield c


def _skill(inv, nom="revue"):
    return next(s for s in inv["skills"] if s["nom"] == nom)


def test_inventaire_assistants_regles_skills_et_projet(vault, maison, racine, tmp_path):
    code = tmp_path / "code"
    ecrire(code, "AGENTS.md", "# Projet\n")
    ecrire(racine, "Projets/C1-Alpha/contexte.md",
           f"---\ntype: contexte\ncasquette: C1-Pro\nnom: Alpha\ndepot: {code}\n---\n")
    inv = consignes.inventaire(vault)
    claude = next(a for a in inv["assistants"] if a["id"] == "claude")
    assert [f["rel"] for f in claude["fichiers"]] == ["CLAUDE.md", "rules/style.md"]
    assert {a["id"] for a in inv["assistants"]} == {"claude", "codex"}  # assistants absents du poste : rien
    s = _skill(inv)
    assert s["description"] == "Relire du code" and s["harnais"] == "claude"
    rels = {f["rel"]: f for f in s["fichiers"]}
    assert {"SKILL.md", "references/guide.md", "scripts/lancer.sh", ".env"} <= set(rels) and rels[".env"]["secret"]
    projet = next(p for p in inv["projets"] if p["conteneur"] == "Projets/C1-Alpha")
    assert [f["rel"] for f in projet["fichiers"]] == ["AGENTS.md"]


def test_lecture_ecriture_avec_copie_de_secours_et_fins_de_ligne(vault, maison, config):
    chemin = maison / ".claude/rules/style.md"
    chemin.write_bytes(b"Ligne 1\r\nLigne 2\r\n")
    assert consignes.lire(vault, str(chemin))["texte"] == "Ligne 1\r\nLigne 2\r\n"
    r = consignes.ecrire(vault, str(chemin), "Ligne 1\nNouvelle\n", config.donnees)
    assert chemin.read_bytes() == b"Ligne 1\r\nNouvelle\r\n"  # la zone de texte rend des « \n »
    copies = list((config.donnees / "etat" / "consignes-sauvegardes").iterdir())
    assert len(copies) == 1 and copies[0].read_bytes() == b"Ligne 1\r\nLigne 2\r\n" and r["sauvegarde"] == str(copies[0])


def test_refus_hors_inventaire_et_traversee(vault, maison, tmp_path):
    ailleurs = ecrire(tmp_path, "ailleurs.md", "x")
    with pytest.raises(consignes.Refus):
        consignes.lire(vault, str(ailleurs))
    with pytest.raises(consignes.Invalide):
        consignes.lire(vault, str(maison / ".claude/skills/revue/../../CLAUDE.md"))


def test_refus_secret_et_binaire_en_lecture_seule(vault, maison, config):
    with pytest.raises(consignes.Refus):
        consignes.lire(vault, str(maison / ".claude/skills/revue/.env"))
    image = str(maison / ".claude/skills/revue/image.bin")
    lu = consignes.lire(vault, image)
    assert lu["lecture_seule"] and lu["texte"] == ""
    with pytest.raises(consignes.Refus):
        consignes.ecrire(vault, image, "x", config.donnees)


def test_volumineux_en_lecture_seule(vault, maison, config):
    gros = maison / ".claude/rules/gros.md"
    gros.write_text("a" * (consignes.MAX_OCTETS + 10), encoding="utf-8")
    lu = consignes.lire(vault, str(gros))
    assert lu["lecture_seule"] and len(lu["texte"]) == consignes.MAX_OCTETS
    with pytest.raises(consignes.Refus):
        consignes.ecrire(vault, str(gros), "court", config.donnees)


def test_lien_symbolique_sortant_ni_lu_ni_ecrit(vault, maison, tmp_path, config):
    dehors = ecrire(tmp_path, "dehors/secret-pas-dit.md", "intime\n")
    lien = maison / ".claude/rules/lien.md"
    lien.symlink_to(dehors)
    f = next(x for x in next(a for a in consignes.inventaire(vault)["assistants"] if a["id"] == "claude")["fichiers"]
             if x["rel"] == "rules/lien.md")
    assert f["sortant"]
    for geste in (lambda: consignes.lire(vault, str(lien)), lambda: consignes.ecrire(vault, str(lien), "x", config.donnees)):
        with pytest.raises(consignes.Refus):
            geste()
    assert dehors.read_text(encoding="utf-8") == "intime\n"


def test_routes_lecture_ecriture(client, maison):
    inv = client.get(ROUTE).json()
    chemin = str(maison / ".claude/CLAUDE.md")
    assert client.get(ROUTE + "/fichier", params={"chemin": chemin}).json()["texte"] == "# Global\n"
    assert client.put(ROUTE + "/fichier", json={"chemin": chemin, "texte": "# Neuf\n"}).status_code == 403  # sans en-tête
    r = client.put(ROUTE + "/fichier", json={"chemin": chemin, "texte": "# Neuf\n"}, headers=H)
    assert r.status_code == 200 and r.json()["texte"] == "# Neuf\n" and _skill(inv)["fichiers"]


def test_agent_refuse_403_lecture_comprise(client, maison):
    chemin = str(maison / ".claude/CLAUDE.md")
    for entete in ({"X-Orch-Tache": "mere"}, {api_executeurs.ENTETE: "jeton"}):
        e = {**H, **entete}
        assert client.get(ROUTE, headers=e).status_code == 403
        assert client.get(ROUTE + "/fichier", params={"chemin": chemin}, headers=e).status_code == 403
        assert client.put(ROUTE + "/fichier", json={"chemin": chemin, "texte": "x"}, headers=e).status_code == 403
        assert client.post(ROUTE + "/optimiser", json={"chemin": chemin}, headers=e).status_code == 403
    assert (maison / ".claude/CLAUDE.md").read_text(encoding="utf-8") == "# Global\n"


def test_appareil_distant_refuse_403(config, vault, faux, maison):
    from goldenbrain.config_distant import ConfigDistant, ConfigExecuteurs
    from test_appareils import ECOUTE, appairer
    config.executeurs = ConfigExecuteurs(ecoute=ECOUTE)
    config.distant = ConfigDistant(appareils=True)
    tel = appairer(api.creer_app(config, Moteur(config, vault, {"faux": faux})))
    assert tel.get(ROUTE).status_code == 403
    assert tel.post(ROUTE + "/optimiser", headers=H, json={"chemin": str(maison / ".claude/CLAUDE.md")}).status_code == 403


def test_optimiser_un_skill_cree_et_lance_la_tache_avec_sa_mission(client, maison, vault, faux, config):
    dossier = str(maison / ".claude/skills/revue")
    r = client.post(ROUTE + "/optimiser", json={"chemin": dossier}, headers=H)
    assert r.status_code == 201
    t = vault.tache(r.json()["id"])
    assert t.titre == "Optimiser le skill « revue »" and t.conteneur == config.vault.arrivee
    for _ in range(200):  # le tour démarre dans la boucle du serveur : on lui en laisse le temps
        if faux.lances:
            break
        client.get("/api/etat")
        time.sleep(0.01)
    mission = faux.lances[0]["message"]
    assert dossier in mission and "SKILL.md" in mission and "orch proposer" in mission and "goldenbrain:reflexes" in mission


def test_optimiser_dans_le_conteneur_regle_et_refus_hors_inventaire(client, maison, vault, config, tmp_path):
    config.consignes_conteneur = "Projets/C2-Beta"
    r = client.post(ROUTE + "/optimiser", json={"chemin": str(maison / ".codex/AGENTS.md")}, headers=H)
    assert vault.tache(r.json()["id"]).conteneur == "Projets/C2-Beta"
    autre = ecrire(tmp_path, "x.md", "x")
    assert client.post(ROUTE + "/optimiser", json={"chemin": str(autre)}, headers=H).status_code == 403
    assert client.post(ROUTE + "/optimiser", json={"chemin": str(maison / ".claude/skills/revue/.env")}, headers=H).status_code == 403


def test_skill_installe_par_lien_lisible_modifiable_et_optimisable(vault, maison, tmp_path, config, client):
    # Régression : un lot de skills installé par liens symboliques de dossier apparaissait « non ouvert ».
    lot = ecrire(tmp_path, "lot/outil/SKILL.md", "---\nname: outil\ndescription: Du lot\n---\n").parent
    ecrire(lot, "scripts/x.py", "print(1)\n")
    (maison / ".claude/skills/outil").symlink_to(lot, target_is_directory=True)
    s = _skill(consignes.inventaire(vault), "outil")
    assert s["description"] == "Du lot" and {f["rel"] for f in s["fichiers"]} == {"SKILL.md", "scripts/x.py"}
    chemin = str(maison / ".claude/skills/outil/scripts/x.py")
    assert consignes.lire(vault, chemin)["texte"] == "print(1)\n"
    consignes.ecrire(vault, chemin, "print(2)\n", config.donnees)
    assert (lot / "scripts/x.py").read_text(encoding="utf-8") == "print(2)\n"
    assert client.post(ROUTE + "/optimiser", json={"chemin": s["dossier"]}, headers=H).status_code == 201


def test_lien_interne_d_un_skill_qui_sort_refuse(vault, maison, tmp_path, config):
    dehors = ecrire(tmp_path, "ailleurs/note.md", "intime\n")
    lien = maison / ".claude/skills/revue/references/fuite.md"
    lien.symlink_to(dehors)
    f = next(x for x in _skill(consignes.inventaire(vault))["fichiers"] if x["rel"] == "references/fuite.md")
    assert f["sortant"]
    for geste in (lambda: consignes.lire(vault, str(lien)), lambda: consignes.ecrire(vault, str(lien), "x", config.donnees)):
        with pytest.raises(consignes.Refus):
            geste()
    assert dehors.read_text(encoding="utf-8") == "intime\n"


def test_fichier_global_en_lien_vers_des_dotfiles_admis(vault, maison, tmp_path, config):
    vrai = ecrire(tmp_path, "dotfiles/CLAUDE.md", "# Dotfiles\n")
    (maison / ".claude/CLAUDE.md").unlink()
    (maison / ".claude/CLAUDE.md").symlink_to(vrai)
    chemin = str(maison / ".claude/CLAUDE.md")
    assert consignes.lire(vault, chemin)["texte"] == "# Dotfiles\n"
    consignes.ecrire(vault, chemin, "# Retouché\n", config.donnees)
    assert vrai.read_text(encoding="utf-8") == "# Retouché\n" and (maison / ".claude/CLAUDE.md").is_symlink()
    with pytest.raises(consignes.Invalide):  # `..` toujours refusé, même sous une racine admise
        consignes.lire(vault, str(maison / ".claude/skills/../CLAUDE.md"))


@pytest.fixture
def clone(maison, tmp_path):
    """Faux clone de configuration (familles + catalogue) exposé à plat par liens dans le faux ~/.claude."""
    c = tmp_path / "clone" / "skills"
    for fam, nom, desc in [("general", "alpha", "Desc alpha"), ("avant-vente", "beta", "Desc beta"), ("nouvelle", "gamma", "Desc gamma")]:
        ecrire(c, f"{fam}/{nom}/SKILL.md", f"---\nname: {nom}\ndescription: {desc}\n---\n")
        (maison / ".claude/skills" / nom).symlink_to(c / fam / nom, target_is_directory=True)
    ecrire(c, "CATALOGUE.md", "# Catalogue\n\n| Skill | Rôle | Déclencheur | Origine | Dossier |\n|---|---|---|---|---|\n"
           "| `alpha` | Rôle du catalogue | quand on dit alpha | debian | general |\n| `beta` | Rôle beta | — | debian | avant-vente |\n")
    return c


def test_familles_deduites_des_liens_et_famille_nouvelle_decouverte(vault, clone):
    inv = consignes.inventaire(vault)
    assert {s["nom"]: s["famille"] for s in inv["skills"]} == {"alpha": "general", "beta": "avant-vente", "gamma": "nouvelle", "revue": ""}
    assert _skill(inv, "gamma")["synchro"]


def test_skill_local_seul_classe_autres_et_signale(vault, clone):
    s = _skill(consignes.inventaire(vault), "revue")
    assert s["famille"] == "" and not s["synchro"] and s["role"] == "Relire du code"


def test_catalogue_prioritaire_sur_la_description_sinon_description(vault, clone):
    inv = consignes.inventaire(vault)
    a = _skill(inv, "alpha")
    assert (a["role"], a["declencheur"]) == ("Rôle du catalogue", "quand on dit alpha")
    assert (_skill(inv, "beta")["declencheur"], _skill(inv, "gamma")["role"]) == ("", "Desc gamma")


def test_opening_files_reuses_the_recent_inventory(vault, maison, monkeypatch, tmp_path):
    passes = []
    fresh = consignes._fresh_inventory
    monkeypatch.setattr(consignes, "_fresh_inventory", lambda v: passes.append(1) or fresh(v))
    ecrire(maison, ".claude/CLAUDE.md", "# Avant\n")
    path = str(maison / ".claude/CLAUDE.md")
    consignes.inventaire(vault)
    consignes.lire(vault, path)
    consignes.ecrire(vault, path, "# Après\n", tmp_path / "donnees")
    assert consignes.lire(vault, path)["texte"] == "# Après\n"
    assert len(passes) == 1


def test_files_added_or_removed_on_disk_are_seen_at_once(vault, maison):
    ecrire(maison, ".claude/CLAUDE.md", "# Global\n")
    consignes.inventaire(vault)
    ecrire(maison, ".claude/skills/neuf/SKILL.md", "---\nname: neuf\n---\n# Neuf\n")
    path = maison / ".claude/skills/neuf/SKILL.md"
    assert "# Neuf" in consignes.lire(vault, str(path))["texte"]  # absent de l'inventaire retenu : relu
    assert _skill(consignes.inventaire(vault), "neuf")
    path.unlink()
    with pytest.raises(consignes.Refus):  # retenu mais disparu : refus, pas d'erreur interne
        consignes.lire(vault, str(path))
