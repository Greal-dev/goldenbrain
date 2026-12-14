"""INV-CONTROLE-1 : « terminée » n'est retenue que si le contrôle requis par le projet passe ;
verdict, référence de l'état vérifié et journal conservés ; verdict périmé si l'état change."""

import asyncio
import os
import subprocess

import pytest

from conftest import ecrire, scenario_ok, tache_md
from goldenbrain import controle
from goldenbrain.moteur import Moteur

VERIF = "import pathlib, sys\nsys.exit(0 if pathlib.Path('ok.txt').read_text().strip() == 'ok' else 3)\n"


def rendu(statut="terminee", extra=""):
    return f"Fini.\n<fiche>\nstatut: {statut}\nfait: livré\n{extra}situation: prête\n</fiche>"


def git(d, *args):
    subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True)


@pytest.fixture
def depot_git(tmp_path):
    d = tmp_path / "depot"
    d.mkdir()
    git(d, "init", "-q")
    (d / "verif.py").write_text(VERIF, encoding="utf-8")
    (d / "ok.txt").write_text("faux", encoding="utf-8")
    git(d, "add", ".")
    git(d, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    return d


def declarer(racine, depot, commande='"{python} verif.py"'):
    ecrire(racine, "Projets/C1-Alpha/contexte.md",
           f"---\ntype: contexte\ncasquette: C1-Pro\nnom: Alpha\ndepot: \"{depot}\"\n"
           f"controle: {commande}\n---\n")


def tour(config, vault, faux, texte=None, ident="mere"):
    faux.scenario = scenario_ok(rendu=texte or rendu())

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        m.soumettre(ident, "go")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        return m

    return asyncio.run(scenario())


def test_echec_puis_correction_puis_modification_rend_le_verdict_perime(
        racine, config, vault, faux, depot_git):
    declarer(racine, depot_git)
    m = tour(config, vault, faux)
    t = vault.tache("mere")
    assert t.statut == "retour-humain"  # l'échec garde la tâche ouverte, rendue à l'utilisateur
    v = m.controle_vue("mere")["verdict"]
    assert v["verdict"] == "echoue" and "code 3" in v["cause"] and v["journal"]
    assert str(t.fm["controle"]).startswith("échoué le ")

    (depot_git / "ok.txt").write_text("ok", encoding="utf-8")
    git(depot_git, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "corrige")
    vault.poser_statut("mere", "en-cours")
    m = tour(config, vault, faux)
    assert vault.tache("mere").statut == "fait"  # « terminée », jamais « clôturée » d'office
    v = m.controle_vue("mere")["verdict"]
    assert v["verdict"] == "reussi" and v["perime"] is False and "@" in v["reference"]

    (depot_git / "ok.txt").write_text("ok modifié", encoding="utf-8")
    assert m.controle_vue("mere")["verdict"]["perime"] is True


def test_sans_controle_declare_aucune_preuve_et_fin_retenue(config, vault, faux):
    m = tour(config, vault, faux)
    assert vault.tache("mere").statut == "fait"
    assert m.controle_vue("mere") is None and "controle" not in vault.tache("mere").fm


def test_pas_de_controle_si_l_agent_ne_declare_pas_terminee(racine, config, vault, faux, depot_git):
    declarer(racine, depot_git)
    m = tour(config, vault, faux, rendu("en_cours"))
    assert vault.tache("mere").statut == "retour-humain"  # INV-MAIN-3 : en_cours sans attente, renvoyé 2 fois puis rendu à l'humain
    assert m.controle_vue("mere")["verdict"] is None  # requis, jamais lancé


def test_controle_dossier_hors_du_depot_refuse(racine, config, vault, faux, depot_git, tmp_path):
    declarer(racine, depot_git)
    m = tour(config, vault, faux, rendu(extra=f"controle_dossier: {tmp_path}\n"))
    assert vault.tache("mere").statut == "retour-humain"
    assert "hors du dossier du code" in m.controle_vue("mere")["verdict"]["cause"]


def test_controle_dossier_dans_le_depot_est_celui_verifie(racine, config, vault, faux, depot_git):
    arbre = depot_git / "arbres" / "gb-x"
    arbre.mkdir(parents=True)
    (arbre / "verif.py").write_text(VERIF, encoding="utf-8")
    (arbre / "ok.txt").write_text("ok", encoding="utf-8")
    declarer(racine, depot_git)
    m = tour(config, vault, faux, rendu(extra="controle_dossier: arbres/gb-x\n"))
    assert vault.tache("mere").statut == "fait"
    assert m.controle_vue("mere")["verdict"]["dossier"] == str(arbre.resolve())


def test_controle_dossier_d_un_arbre_de_travail_hors_du_dossier_est_verifie(racine, config, vault, faux,
                                                                            depot_git, tmp_path):
    arbre = tmp_path / "arbre-externe"
    git(depot_git, "worktree", "add", "-q", "-b", "gb/externe", str(arbre))
    (arbre / "verif.py").write_text(VERIF, encoding="utf-8")
    (arbre / "ok.txt").write_text("ok", encoding="utf-8")
    declarer(racine, depot_git)
    m = tour(config, vault, faux, rendu(extra=f"controle_dossier: {arbre}\n"))
    assert vault.tache("mere").statut == "fait"
    assert m.controle_vue("mere")["verdict"]["dossier"] == str(arbre.resolve())


@pytest.mark.skipif(os.name == "nt", reason="lien symbolique réservé sous Windows")
def test_arbre_remplace_par_un_lien_n_ouvre_pas_d_autres_dossiers(depot_git, tmp_path):
    arbre, ailleurs = tmp_path / "arbre-externe", tmp_path / "ailleurs"
    git(depot_git, "worktree", "add", "-q", "-b", "gb/externe", str(arbre))
    arbre.rename(tmp_path / "range")
    ailleurs.mkdir()
    arbre.symlink_to(ailleurs, target_is_directory=True)
    with pytest.raises(ValueError):
        controle.dossier_verifie(str(depot_git), rendu(extra=f"controle_dossier: {arbre}\n"))


def test_commande_introuvable_est_un_echec_lisible(racine, config, vault, faux, depot_git):
    declarer(racine, depot_git, "commande-qui-n-existe-pas")
    m = tour(config, vault, faux)
    assert vault.tache("mere").statut == "retour-humain"
    assert "non lancée" in m.controle_vue("mere")["verdict"]["cause"]


def test_delai_depasse_tue_le_controle(racine, config, vault, faux, depot_git):
    (depot_git / "lent.py").write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    declarer(racine, depot_git, '"{python} lent.py"')
    config.moteur.controle_duree_s = 1
    m = tour(config, vault, faux)
    assert "durée maximale" in m.controle_vue("mere")["verdict"]["cause"]
    assert m.poste.actuelle() is None  # le poste tenu pendant le contrôle est rendu


def test_tache_permanente_jamais_controlee(racine, config, vault, faux, depot_git):
    declarer(racine, depot_git)
    ecrire(racine, "Projets/C1-Alpha/taches/perm.md",
           "---\ntype: tache\nstatut: a-faire\nnature: permanente\n---\n\n# Perm\n")
    m = tour(config, vault, faux, ident="perm")
    assert vault.tache("perm").statut == "en-cours"
    assert m.controle_vue("perm")["verdict"] is None


def test_verdict_persiste_au_redemarrage(racine, config, vault, faux, depot_git):
    declarer(racine, depot_git)
    tour(config, vault, faux)
    relu = controle.Controles(config.donnees / "etat" / "controles.json")
    assert relu.dernier("mere")["verdict"] == "echoue"


def test_argv_sans_shell_et_interprete_du_serveur():
    import sys
    a = controle.argv('{python} "scripts/check.py" --vite')
    assert a[0] == sys.executable and a[1:] == ["scripts/check.py", "--vite"]


def _contextes(racine, parent: str, fils: str):
    """Projet Alpha (parent) et sous-conteneur Sous (fils) portant une tâche `fille`."""
    pre = "---\ntype: contexte\ncasquette: C1\n"
    ecrire(racine, "Projets/C1-Alpha/contexte.md", f"{pre}nom: Alpha\n{parent}---\n")
    ecrire(racine, "Projets/C1-Alpha/Sous/contexte.md", f"{pre}nom: Sous\nparent: C1 > C1-Alpha\n{fils}---\n")
    ecrire(racine, "Projets/C1-Alpha/Sous/taches/fille.md", tache_md(titre="Fille"))


@pytest.fixture
def vault_imbrique(vault):
    vault.cfg.taches.append("Projets/*/*/taches/*.md")
    return vault


def test_duree_heritee_du_conteneur_parent(racine, vault_imbrique):
    _contextes(racine, "controle_duree_s: 5400\n", "")
    assert controle.duree(vault_imbrique, "fille", 1800) == 5400


def test_duree_du_conteneur_le_plus_proche_prioritaire(racine, vault_imbrique):
    _contextes(racine, "controle_duree_s: 5400\n", "controle_duree_s: 3000\n")
    assert controle.duree(vault_imbrique, "fille", 1800) == 3000


def test_duree_illisible_repli_sur_le_reglage_global(racine, vault_imbrique, caplog):
    _contextes(racine, "controle_duree_s: 5400\n", "controle_duree_s: bientot\n")
    assert controle.duree(vault_imbrique, "fille", 1800) == 1800
    assert "illisible" in caplog.text


def test_duree_absente_reglage_global(racine, vault_imbrique):
    _contextes(racine, "", "")
    assert controle.duree(vault_imbrique, "fille", 1234) == 1234


def test_duree_bornee_entre_60_s_et_4_h(racine, vault_imbrique):
    _contextes(racine, "controle_duree_s: 5\n", "")
    assert controle.duree(vault_imbrique, "fille", 1800) == 60
    _contextes(racine, "controle_duree_s: 999999\n", "")
    assert controle.duree(vault_imbrique, "fille", 1800) == 4 * 3600


def test_delai_depasse_dit_duree_derniere_ligne_et_remede(racine, config, vault, faux, depot_git):
    (depot_git / "lent.py").write_text(
        "import time\nprint('etape 7 sur 9', flush=True)\ntime.sleep(30)\n", encoding="utf-8")
    declarer(racine, depot_git, '"{python} lent.py"')
    config.moteur.controle_duree_s = 2
    m = tour(config, vault, faux)
    cause = m.controle_vue("mere")["verdict"]["cause"]
    assert "(2 s)" in cause and "etape 7 sur 9" in cause and "controle_duree_s:" in cause


def test_attente_de_poste_non_comptee_dans_la_duree(racine, config, vault, faux, depot_git):
    (depot_git / "court.py").write_text("import time\ntime.sleep(1.5)\n", encoding="utf-8")
    declarer(racine, depot_git, '"{python} court.py"')
    config.moteur.controle_duree_s = 3
    faux.scenario = scenario_ok(rendu=rendu())

    async def scenario():
        m = Moteur(config, vault, {"faux": faux})
        m.INTERVALLE_CONTROLE_S = 0.05
        m.poste.demander("autre", "épreuve")  # le poste est tenu : le contrôle attend son tour
        m.soumettre("mere", "go")
        await asyncio.sleep(3.5)  # plus que la durée maximale : si l'attente comptait, il serait tué
        m.poste.rendre("autre")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
        return m

    m = asyncio.run(scenario())
    assert m.controle_vue("mere")["verdict"]["verdict"] == "reussi"


# INV-CONTROLE-2 : une tâche qui n'a touché aucun fichier du dépôt ne lance pas la porte.
@pytest.fixture
def depot_ancien(racine, depot_git):
    """Dépôt dont l'unique commit précède la tâche ; la tâche `mere` est créée aujourd'hui."""
    env = {**os.environ, "GIT_COMMITTER_DATE": "2020-01-01T00:00:00", "GIT_AUTHOR_DATE": "2020-01-01T00:00:00"}
    subprocess.run(["git", "-C", str(depot_git), "-c", "user.name=t", "-c", "user.email=t@t", "commit",
                    "-q", "--amend", "--no-edit", "--date=2020-01-01T00:00:00"], check=True, env=env,
                   capture_output=True)
    declarer(racine, depot_git)
    p = racine / "Projets/C1-Alpha/taches/mere.md"
    p.write_text(p.read_text(encoding="utf-8").replace("type: tache\n", "type: tache\ncreated: 2026-12-05\n"),
                 encoding="utf-8")
    return depot_git


def test_aucun_changement_ne_lance_pas_la_porte(config, vault, faux, depot_ancien):
    m = tour(config, vault, faux)  # verif.py échouerait (ok.txt = « faux ») : le verdict absent prouve qu'il n'a pas tourné
    assert vault.tache("mere").statut == "fait"
    assert m.controle_vue("mere")["verdict"] is None
    assert "sans objet" in str(vault.tache("mere").fm["controle"])


def test_modification_non_validee_lance_la_porte(config, vault, faux, depot_ancien):
    (depot_ancien / "neuf.txt").write_text("x", encoding="utf-8")
    m = tour(config, vault, faux)
    assert m.controle_vue("mere")["verdict"]["verdict"] == "echoue"


def test_commit_nouveau_lance_la_porte(config, vault, faux, depot_ancien):
    (depot_ancien / "ok.txt").write_text("ok", encoding="utf-8")
    git(depot_ancien, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qam", "travail")
    m = tour(config, vault, faux)
    assert m.controle_vue("mere")["verdict"]["verdict"] == "reussi"


def test_branche_de_tache_lance_la_porte(config, vault, faux, depot_ancien):
    git(depot_ancien, "branch", "gb-mere")
    m = tour(config, vault, faux)
    assert m.controle_vue("mere")["verdict"]["verdict"] == "echoue"


def test_git_en_erreur_lance_la_porte(config, vault, faux, depot_ancien, monkeypatch):
    monkeypatch.setattr(controle, "_git", lambda *a, **k: None)
    m = tour(config, vault, faux)
    assert m.controle_vue("mere")["verdict"] is not None


def test_case_vide_renvoyee_sans_lancer_le_controle(racine, config, vault, faux, depot_git):
    """INV-CASES-1 : une fin qui sera renvoyée ne coûte pas une épreuve."""
    (depot_git / "ok.txt").write_text("ok", encoding="utf-8")
    declarer(racine, depot_git)
    m = tour(config, vault, faux, rendu(extra="sous_taches:\n- [x] lire\n- [ ] écrire\n"))
    assert vault.tache("mere").statut == "retour-humain"
    assert m.controle_vue("mere")["verdict"] is None


def test_fin_refusee_deux_fois_rend_la_tache_sans_nouveau_renvoi(racine, config, vault, faux, depot_git):
    # Constat du 13/12 : une fin « terminée » refusée revenait sans fin, le compteur de renvois étant remis à zéro.
    declarer(racine, depot_git)
    m = Moteur(config, vault, {"faux": faux})

    # INV-CASES-1 : sans case, la fin serait d'abord renvoyée sans contrôle ; une case cochée isole le refus.
    faux.scenario = scenario_ok(rendu=rendu(extra="sous_taches:\n- [x] livrer\n"))  # le contrôle refuse à chaque fin

    async def scenario():
        m.soumettre("mere", "go")
        while any(not b.done() for b in m.boucles.values()):
            await asyncio.gather(*m.boucles.values(), return_exceptions=True)
    asyncio.run(scenario())
    assert len(faux.lances) == 2  # la fin refusée, un renvoi, puis la deuxième fin refusée rend la tâche
    assert vault.tache("mere").statut == "retour-humain" and not m.attente_muette.epuise("mere")
    assert m.attente_muette.refusals["mere"] == 2
