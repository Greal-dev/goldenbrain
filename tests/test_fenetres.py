"""Garde des fenêtres d'agents (INV-FENETRES-1..3) : faux affichage X et faux /proc dans tmp_path, jamais de vrai
`xdotool` ni de vraie fenêtre."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from orchestrateur import api, fenetres
from orchestrateur.config_fenetres import ConfigFenetres
from orchestrateur.harnais import processus
from orchestrateur.moteur import Moteur

AGENT, CHROME, HUMAIN, ENFANT_HUMAIN = 4100, 4200, 5100, 5200


class FauxX:
    """Affichage X simulé : fenêtre -> (pid, bureau 0-based, titre) ; journal des commandes reçues."""

    def __init__(self, fenetres_: dict[int, tuple[int, int, str]]):
        self.f = {w: list(v) for w, v in fenetres_.items()}
        self.appels: list[list[str]] = []

    def __call__(self, argv: list[str]) -> str | None:
        self.appels.append(argv)
        if argv[:2] == ["xprop", "-root"]:
            return "_NET_CLIENT_LIST(WINDOW): window id # " + ", ".join(hex(w) for w in self.f) + "\n"
        w = int(argv[2])
        if w not in self.f:
            return None
        match argv[1]:
            case "getwindowpid":
                return f"{self.f[w][0]}\n"
            case "get_desktop_for_window":
                return f"{self.f[w][1]}\n"
            case "getwindowname":
                return self.f[w][2] + "\n"
            case "set_desktop_for_window":
                self.f[w][1] = int(argv[3])
                return ""
        return None

    def deplacements(self) -> list[list[str]]:
        return [a for a in self.appels if a[1:2] == ["set_desktop_for_window"]]


def faux_proc(base: Path) -> Path:
    """Arbre simulé : 4100 (agent, ORCH_TACHE=t1) -> 4200 (Chrome, environnement nettoyé) ;
    5100 (session de l'utilisateur) -> 5200 ; aucun ne porte ORCH_TACHE côté utilisateur."""
    proc = base / "proc"
    for pid, ppid, env in ((AGENT, 1, b"PATH=/bin\0ORCH_TACHE=t1\0"), (CHROME, AGENT, b"PATH=/bin\0"),
                           (HUMAIN, 1, b"PATH=/bin\0"), (ENFANT_HUMAIN, HUMAIN, b"HOME=/h\0")):
        d = proc / str(pid)
        d.mkdir(parents=True)
        (d / "environ").write_bytes(env)
        (d / "stat").write_text(f"{pid} (nom (bizarre)) S {ppid} 1 1 0\n", encoding="utf-8")
    return proc


def garde(tmp_path, fx, bureau=4, quel=lambda _o: "/usr/bin/x", environ=None, linux=True):
    vault = SimpleNamespace(tache=lambda i: SimpleNamespace(titre=f"Tâche {i}"))
    m = SimpleNamespace(config=SimpleNamespace(fenetres=ConfigFenetres(bureau)), vault=vault)
    return fenetres.Fenetres(m, x=fx, proc=faux_proc(tmp_path), quel=quel,
                             environ={"DISPLAY": ":0"} if environ is None else environ, linux=linux)


def test_fenetre_d_agent_sur_le_bureau_1_va_au_bureau_4(tmp_path):
    fx = FauxX({0x100: (AGENT, 0, "Terminal de l'agent")})
    g = garde(tmp_path, fx)
    assert g.passe() == 1
    assert fx.deplacements() == [["xdotool", "set_desktop_for_window", str(0x100), "3"]]
    e = g.etat()
    assert e["active"] and e["raison"] == "" and e["deplacees"] == 1 and e["bureau"] == 4
    assert e["derniere"]["titre"] == "Terminal de l'agent" and e["derniere"]["tache"] == "t1"
    assert e["derniere"]["titre_tache"] == "Tâche t1" and e["derniere"]["pid"] == AGENT


def test_fenetre_d_un_descendant_chrome_d_un_agent_est_deplacee(tmp_path):
    fx = FauxX({0x200: (CHROME, 1, "x" * 200)})
    g = garde(tmp_path, fx)
    assert g.passe() == 1 and fx.f[0x200][1] == 3
    assert len(g.derniere["titre"]) == fenetres.TITRE_MAX + 1  # titre tronqué, suivi de « … »


def test_fenetre_sans_orch_tache_dans_son_ascendance_jamais_touchee(tmp_path):
    fx = FauxX({0x300: (HUMAIN, 0, "Navigateur"), 0x301: (ENFANT_HUMAIN, 0, "Lecteur"), 0x302: (999, 0, "Sorti")})
    g = garde(tmp_path, fx)
    assert g.passe() == 0 and g.passe() == 0
    assert fx.deplacements() == [] and g.deplacees == 0 and g.derniere is None
    assert not any(a[1:2] == ["get_desktop_for_window"] for a in fx.appels)  # ni même son bureau lu


def test_fenetre_d_agent_deja_sur_le_bureau_cible_rien(tmp_path):
    fx = FauxX({0x100: (AGENT, 3, "Déjà rangée")})
    g = garde(tmp_path, fx)
    assert g.passe() == 0 and fx.deplacements() == [] and g.deplacees == 0


def test_fenetre_ramenee_sur_le_bureau_1_redeplacee_et_pid_lu_une_seule_fois(tmp_path):
    fx = FauxX({0x100: (AGENT, 0, "Agent")})
    g = garde(tmp_path, fx)
    g.passe()
    fx.f[0x100][1] = 0
    assert g.passe() == 1 and g.deplacees == 2
    assert sum(a[1:2] == ["getwindowpid"] for a in fx.appels) == 1


def test_serveur_lui_meme_jamais_touche(tmp_path, monkeypatch):
    fx = FauxX({0x100: (AGENT, 0, "Serveur")})
    g = garde(tmp_path, fx)
    monkeypatch.setattr(fenetres.os, "getpid", lambda: AGENT)
    assert g.passe() == 0 and fx.deplacements() == []


@pytest.mark.parametrize("reglage, attendu", [
    ({"quel": lambda _o: None}, "outils_absents"),
    ({"environ": {}}, "sans_affichage"),
    ({"linux": False}, "hors_linux"),
    ({"bureau": 0}, "desactivee"),
])
def test_garde_inactive_sans_erreur_ni_appel_x(tmp_path, caplog, reglage, attendu):
    fx = FauxX({0x100: (AGENT, 0, "Agent")})
    g = garde(tmp_path, fx, **reglage)
    with caplog.at_level(logging.INFO, logger="orchestrateur.fenetres"):
        g.demarrer()
        g.fermer()
    assert g.raison() == attendu and g._fil is None
    assert g.passe() == 0 and fx.appels == []
    assert g.etat() == {"bureau": 0 if attendu == "desactivee" else 4, "active": False, "raison": attendu,
                        "deplacees": 0, "derniere": None}
    assert sum("garde inactive" in r.getMessage() for r in caplog.records) == 1


def test_fil_demarre_et_s_arrete_avec_le_serveur(tmp_path, monkeypatch):
    monkeypatch.setattr(fenetres, "PAS_S", 0.01)
    fx = FauxX({0x100: (AGENT, 0, "Agent")})
    g = garde(tmp_path, fx)
    g.demarrer()
    fil = g._fil
    assert fil is not None and fil.is_alive()
    for _ in range(300):
        if g.deplacees:
            break
        fil.join(0.01)
    g.fermer()
    assert g.deplacees == 1 and not fil.is_alive()


def test_orch_bureau_expose_aux_tours_d_agent_seulement(tmp_path):
    g = garde(tmp_path, FauxX({}), quel=lambda _o: None)  # outils absents : le bureau reste dit aux agents
    assert processus.environnement({"ORCH_TACHE": "t1"}).get("ORCH_BUREAU") is None  # serveur non démarré
    g.demarrer()
    try:
        assert processus.environnement({"ORCH_TACHE": "t1"})["ORCH_BUREAU"] == "4"
        assert "ORCH_BUREAU" not in fenetres.env_tour({})
    finally:
        g.fermer()
    assert fenetres.BUREAU == 0
    g0 = garde(tmp_path / "b", FauxX({}), bureau=0)
    g0.demarrer()
    assert fenetres.env_tour({"ORCH_TACHE": "t1"}) == {}


def test_config_fenetres_defaut_et_bornes():
    assert ConfigFenetres().bureau == 4 and ConfigFenetres(0).bureau == 0
    for faux in (-1, 37, True, "4", 2.5):
        with pytest.raises(ValueError):
            ConfigFenetres(faux)


def test_route_fenetres_forme(config, vault, faux):
    m = Moteur(config, vault, {"faux": faux})
    c = TestClient(api.creer_app(config, m), base_url="http://127.0.0.1:8399")
    r = c.get("/api/fenetres")
    assert r.status_code == 200
    assert set(r.json()) == {"bureau", "active", "raison", "deplacees", "derniere"}
    assert r.json()["raison"] in ("sans_affichage", "hors_linux")  # conftest : jamais d'affichage réel en test
