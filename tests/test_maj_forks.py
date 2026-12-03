"""Mise à jour depuis un fork (INV-MAJ-5) et d'une copie modifiée « à vos risques » (INV-MAJ-6).

Dépôts temporaires : un « officiel » nu, un fork nu qui en est cloné, la copie de l'utilisateur clonée du fork ;
jamais le vrai dépôt ni le réseau (l'adresse officielle est remplacée par le dépôt nu).
"""

import subprocess

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from orchestrateur import api_maj, mise_a_jour
from orchestrateur.config import ConfigMiseAJour
from orchestrateur.moteur import Moteur
from orchestrateur.vault import ErreurOrch
from orchestrateur.version import Version
from test_mise_a_jour import commit, depots, git  # noqa: F401  (fixture `depots`)

C = ConfigMiseAJour()


@pytest.fixture
def forks(tmp_path, monkeypatch):
    """(officiel nu, fork nu, copie de l'utilisateur dont `origin` = le fork, clone de l'auteur qui publie)."""
    officiel, fork = tmp_path / "officiel.git", tmp_path / "fork.git"
    monkeypatch.setattr(mise_a_jour, "DEPOT_OFFICIEL", str(officiel))
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(officiel))
    auteur = tmp_path / "auteur"
    git(tmp_path, "clone", "-q", str(officiel), str(auteur))
    git(auteur, "checkout", "-q", "-b", "main")
    commit(auteur, "a.txt", "1\n")
    git(auteur, "push", "-q", "origin", "main")
    git(tmp_path, "clone", "-q", "--bare", str(officiel), str(fork))
    local = tmp_path / "local"
    git(tmp_path, "clone", "-q", str(fork), str(local))
    for cle, valeur in (("user.name", "Test"), ("user.email", "t@example.org"), ("commit.gpgsign", "false")):
        git(local, "config", cle, valeur)
    return officiel, fork, local, auteur


def publier(auteur, nom="b.txt", texte="2\n"):
    commit(auteur, nom, texte)
    git(auteur, "push", "-q", "origin", "main")


def branches_sauvegarde(local):
    return git(local, "branch", "--list", "sauvegarde/*", "--format=%(refname:short)").split()


# --- INV-MAJ-5 : source officielle -------------------------------------------------------------

def test_fork_non_modifie_recoit_la_version_officielle(forks):
    officiel, _, local, auteur = forks
    publier(auteur)
    e = mise_a_jour.etat(local, C)
    assert e["distant"] == "goldenbrain" and e["retard"] == 1 and not e["modifiee"]
    assert git(local, "remote", "get-url", "goldenbrain") == str(officiel)
    r = mise_a_jour.appliquer(local, C)
    assert r["appliquee"] and git(local, "rev-parse", "HEAD") == git(auteur, "rev-parse", "HEAD")


def test_installation_d_origine_inchangee_aucun_distant_ajoute(depots):
    _, local, _ = depots
    assert mise_a_jour.etat(local, C)["distant"] == "origin"
    assert git(local, "remote").split() == ["origin"]


def test_distant_regle_sur_le_fork_est_respecte(forks):
    _, fork, local, auteur = forks
    publier(auteur)
    c = ConfigMiseAJour(distant="origin")
    assert mise_a_jour.etat(local, c)["retard"] == 0 and git(local, "remote").split() == ["origin"]
    git(auteur, "push", "-q", str(fork), "main")
    assert mise_a_jour.etat(local, c, recuperer=True)["retard"] == 1


@pytest.mark.parametrize("url", ["ssh://github.com/Greal-dev/goldenbrain", "HTTPS://github.com/Greal-Dev/goldenbrain/"])
def test_origin_officiel_sous_une_autre_ecriture_est_repris(forks, monkeypatch, url):
    _, _, local, _ = forks
    monkeypatch.setattr(mise_a_jour, "DEPOT_OFFICIEL", "https://github.com/Greal-dev/goldenbrain.git")
    git(local, "remote", "set-url", "origin", url)
    assert mise_a_jour.source(local, C).distant == "origin" and git(local, "remote").split() == ["origin"]


def test_sans_reseau_aucun_distant_ajoute(forks):
    _, _, local, _ = forks
    with pytest.raises(ErreurOrch):
        mise_a_jour.etat(local, C, recuperer=False)  # INV-FROID-1 : la lecture préalable n'écrit rien
    assert git(local, "remote").split() == ["origin"]


# --- INV-MAJ-6 : copie modifiée ----------------------------------------------------------------

def modifier(local):
    commit(local, "local.txt", "à moi\n")
    (local / "a.txt").write_text("1\nmodifié\n", encoding="utf-8")


def test_copie_modifiee_signalee_et_refusee_sans_confirmation(forks):
    _, _, local, auteur = forks
    modifier(local)
    publier(auteur)
    e = mise_a_jour.etat(local, C)
    assert e["modifiee"] and e["avance"] == 1 and e["modifies"] == ["a.txt"] and e["retard"] == 1
    avant = git(local, "rev-parse", "HEAD")
    with pytest.raises(mise_a_jour.Refus, match="modifications locales"):
        mise_a_jour.appliquer(local, C)
    assert git(local, "rev-parse", "HEAD") == avant and not branches_sauvegarde(local)


def test_a_vos_risques_sauvegarde_puis_fusion(forks):
    _, _, local, auteur = forks
    modifier(local)
    publier(auteur)
    avant = git(local, "rev-parse", "HEAD")
    r = mise_a_jour.appliquer(local, C, risque=True)
    assert r["appliquee"] and r["retard"] == 0 and r["sauvegarde"].startswith("sauvegarde/avant-maj-")
    assert branches_sauvegarde(local) == [r["sauvegarde"]]
    assert git(local, "show", f"{r['sauvegarde']}:a.txt") == "1\nmodifié"  # les fichiers non enregistrés aussi
    assert git(local, "merge-base", "--is-ancestor", avant, "HEAD") == ""
    assert (local / "b.txt").is_file() and (local / "local.txt").is_file()
    assert (local / "a.txt").read_text(encoding="utf-8") == "1\nmodifié\n"


def test_a_vos_risques_conflit_abandonne_rien_n_est_perdu(forks):
    _, _, local, auteur = forks
    modifier(local)
    publier(auteur, "a.txt", "1\nofficiel\n")
    avant = git(local, "rev-parse", "HEAD")
    with pytest.raises(mise_a_jour.Refus, match="conflit") as refus:
        mise_a_jour.appliquer(local, C, risque=True)
    (sauvegarde,) = branches_sauvegarde(local)
    assert sauvegarde in str(refus.value) and "git merge goldenbrain/main" in str(refus.value)
    assert git(local, "rev-parse", "HEAD") == avant
    assert git(local, "status", "--porcelain", "--untracked-files=no") == "M a.txt"  # comme avant
    assert (local / "a.txt").read_text(encoding="utf-8") == "1\nmodifié\n"
    assert git(local, "show", f"{sauvegarde}:a.txt") == "1\nmodifié"
    assert not (local / ".git" / "MERGE_HEAD").exists()


def test_a_vos_risques_sans_identite_git_configuree(forks, monkeypatch, tmp_path):
    _, _, local, auteur = forks
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "vide"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    git(local, "config", "--unset", "user.name")
    git(local, "config", "--unset", "user.email")
    git(local, "config", "user.useConfigOnly", "true")
    (local / "a.txt").write_text("1\nmodifié\n", encoding="utf-8")
    publier(auteur)
    assert mise_a_jour.appliquer(local, C, risque=True)["appliquee"]


# --- API ---------------------------------------------------------------------------------------

@pytest.fixture
def api(config, vault, faux, forks):
    _, _, local, auteur = forks
    moteur, version, app = Moteur(config, vault, {"faux": faux}), Version(), FastAPI()

    @app.exception_handler(ErreurOrch)
    async def erreur(_: Request, e: ErreurOrch):
        return JSONResponse({"detail": str(e)}, status_code=e.code)

    app.include_router(api_maj.routes(config, moteur, version, local))
    modifier(local)
    publier(auteur)
    with TestClient(app) as c:
        c.config, c.moteur, c.version, c.local = config, moteur, version, local
        yield c


def test_api_a_vos_risques_applique_et_redemarre(api):
    r = api.post("/api/mise-a-jour", json={"risque": True})
    assert r.status_code == 200 and r.json()["redemarre"] and r.json()["sauvegarde"]
    assert api.version.code_sortie == 3 and (api.local / "b.txt").is_file()


def test_api_sans_confirmation_409(api):
    r = api.post("/api/mise-a-jour")
    assert r.status_code == 409 and not branches_sauvegarde(api.local) and api.version.code_sortie == 0


def test_api_a_vos_risques_403_pour_un_agent(api):
    r = api.post("/api/mise-a-jour", json={"risque": True}, headers={"X-Orch-Tache": "t1"})
    assert r.status_code == 403 and not branches_sauvegarde(api.local)


def test_api_a_vos_risques_403_pour_un_appareil_distant(api):
    api.config.executeurs.ecoute = "100.64.0.1"  # le client de test n'est pas 127.0.0.1 : requête distante
    r = api.post("/api/mise-a-jour", json={"risque": True})
    assert r.status_code == 403 and not branches_sauvegarde(api.local)


def test_api_a_vos_risques_409_si_un_tour_tourne(api):
    api.moteur.occupe = lambda: True
    r = api.post("/api/mise-a-jour", json={"risque": True})
    assert r.status_code == 409 and not branches_sauvegarde(api.local) and api.version.code_sortie == 0


def test_git_jamais_par_un_shell(forks, monkeypatch):
    """INV-MAJ-2 : la voie « à vos risques » passe, elle aussi, par des listes d'arguments."""
    vu = []
    reel = subprocess.run

    def espion(args, **kw):
        assert isinstance(args, list) and not kw.get("shell")
        vu.append(args)
        return reel(args, **kw)
    _, _, local, auteur = forks
    modifier(local)
    publier(auteur)
    monkeypatch.setattr(mise_a_jour.subprocess, "run", espion)
    mise_a_jour.appliquer(local, C, risque=True)
    assert any("merge" in a for a in vu) and not any("push" in a or "--hard" in a for a in vu)


# --- INV-MAJ-7 : copie qui suit un autre dépôt (poste de développement) ---------------------------

def test_copie_en_avance_sur_son_origin_dit_le_distant_a_regler(forks):
    _, _, local, auteur = forks
    modifier(local)
    publier(auteur)
    e = mise_a_jour.etat(local, C)
    assert e["modifiee"] and e["autre_depot"] == "origin"
    assert mise_a_jour.etat(local, ConfigMiseAJour(distant="origin"), recuperer=False)["autre_depot"] == ""


def test_copie_non_modifiee_ou_origin_officiel_sans_autre_depot(forks):
    _, _, local, auteur = forks
    publier(auteur)
    assert mise_a_jour.etat(local, C)["autre_depot"] == ""
    git(local, "remote", "set-url", "origin", mise_a_jour.DEPOT_OFFICIEL)
    modifier(local)
    assert mise_a_jour.etat(local, C)["autre_depot"] == ""
