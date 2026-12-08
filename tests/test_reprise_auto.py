"""Reprise automatique (INV-REPRISE-1) et enregistrement d'étape (INV-REPRISE-2) : tests de régression."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from orchestrateur import depot, echecs, etape, reprise_auto


def faux_moteur(reprises=0, ouverte=True):
    vault = SimpleNamespace(tache=lambda i: i, ouverte=lambda t: ouverte)
    return SimpleNamespace(vault=vault, interrompus={"t": {"reprises": reprises}}, actifs={}, files={}, attente={},
                           etat_de=lambda i: "interrompu", tours={})


@pytest.fixture(autouse=True)
def sans_note(monkeypatch):
    monkeypatch.setattr(etape, "noter", lambda *a, **k: None)


def test_tour_arrete_par_la_regulation_memoire_repart_seul_sans_changer_le_statut():
    r = reprise_auto.RepriseAuto(faux_moteur())
    assert r.marquer("t", SimpleNamespace(arret="ram", depuis=None)) is True
    assert "t" in r.pendantes


def test_arret_humain_ne_reprend_jamais_seul():
    r = reprise_auto.RepriseAuto(faux_moteur())
    assert r.marquer("t", SimpleNamespace(arret="humain", depuis=None)) is False
    assert not r.pendantes


def test_apres_trois_reprises_le_tour_n_est_plus_repris_d_office():
    r = reprise_auto.RepriseAuto(faux_moteur(reprises=reprise_auto.MAX_REPRISES))
    assert r.permis("t") is False
    assert r.marquer("t", SimpleNamespace(arret="ram", depuis=None)) is False


def test_tache_terminee_n_est_jamais_reprise():
    assert reprise_auto.RepriseAuto(faux_moteur(ouverte=False)).permis("t") is False


@pytest.mark.parametrize("motif", ["No response from API", "API Error: 503 Service Unavailable", "overloaded_error"])
def test_erreur_no_response_from_api_est_passagere(motif):
    assert echecs.est_passagere(motif)


def test_quota_epuise_n_est_pas_une_erreur_passagere():
    assert not echecs.est_passagere("You've hit your usage limit, quota exceeded")


def depot_git(tmp_path):
    def git(*a, d=tmp_path / "depot"):
        subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True, encoding="utf-8")
    (tmp_path / "depot").mkdir()
    git("init", "-q", "-b", "mvp")
    git("commit", "-q", "--allow-empty", "-m", "base")
    arbre = tmp_path / "arbre"
    git("worktree", "add", "-q", "-b", "gb/x", str(arbre))
    return tmp_path / "depot", arbre


def moteur_etape(tmp_path, *evenements):
    journal = tmp_path / "journal" / "2026-01-01"
    journal.mkdir(parents=True, exist_ok=True)
    (journal / "t-000000.jsonl").write_text("\n".join(json.dumps(e) for e in evenements), encoding="utf-8")
    return SimpleNamespace(vault=None, config=SimpleNamespace(donnees=tmp_path))


def outil(nom, **entree):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": nom, "input": entree}]}}


def test_etape_retrouve_l_arbre_modifie_et_sa_branche(tmp_path, monkeypatch):
    principal, arbre = depot_git(tmp_path)
    monkeypatch.setattr(depot, "dossier_de_travail", lambda v, i: (str(principal), "test"))
    (arbre / "f.txt").write_text("x", encoding="utf-8")
    info = etape.retrouver(moteur_etape(tmp_path, outil("Write", file_path=str(arbre / "f.txt"))), "t")
    assert info["branche"] == "gb/x" and info["sale"] is True and Path(info["arbre"]) == arbre  # git rend des « / » (Windows)


def test_etape_ne_designe_pas_l_arbre_plus_recent_d_une_autre_tache(tmp_path, monkeypatch):
    principal, arbre = depot_git(tmp_path)
    autre = tmp_path / "autre"
    subprocess.run(["git", "-C", str(principal), "worktree", "add", "-q", "-b", "gb/y", str(autre)], check=True,
                   capture_output=True)
    monkeypatch.setattr(depot, "dossier_de_travail", lambda v, i: (str(principal), "test"))
    (autre / "g.txt").write_text("x", encoding="utf-8")  # plus récent et modifié, mais seulement lu
    m = moteur_etape(tmp_path, outil("Bash", command=f"cd {arbre.as_posix()} && git commit -qm etape"),
                     outil("Read", file_path=str(autre / "g.txt")),
                     outil("Bash", command=f"git -C {autre.as_posix()} status; git -C {autre.as_posix()} log -1"),
                     {"type": "orch_message", "texte": f"git -C {autre} commit"},
                     outil("Bash", command=f"cat {autre}/g.txt"))
    assert etape.retrouver(m, "t")["branche"] == "gb/x"


def test_etape_sans_geste_d_ecriture_ne_designe_aucun_arbre(tmp_path, monkeypatch):
    principal, arbre = depot_git(tmp_path)
    monkeypatch.setattr(depot, "dossier_de_travail", lambda v, i: (str(principal), "test"))
    (arbre / "f.txt").write_text("x", encoding="utf-8")
    assert etape.retrouver(moteur_etape(tmp_path, outil("Bash", command=f"ls {arbre}")), "t") is None


@pytest.mark.parametrize("commande", [
    "W={arbre}; git -C $W add -A",
    "git worktree add -q -b gb/z {arbre} origin/mvp",
    "bash -lc 'cd {arbre} && git commit -m x'",
    "git -C {arbre} commit -F - <<'FIN'\nl'essai ; cd /ailleurs\nFIN",
])
def test_etape_lit_les_formes_courantes_d_une_commande_qui_ecrit(tmp_path, commande):
    arbre = tmp_path / "arbre"
    assert etape._cibles_shell(commande.format(arbre=arbre.as_posix()), tmp_path) == [arbre]


@pytest.mark.parametrize("evenement", [
    {"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "a/f"}]}},
    {"type": "item.completed", "item": {"type": "command_execution", "command": "git -C a/f add ."}},
    {"type": "tool_use", "part": {"tool": "edit", "state": {"input": {"filePath": "a/f"}}}},
])
def test_etape_lit_les_gestes_des_autres_harnais(tmp_path, evenement):
    assert list(etape._cibles(evenement, tmp_path)) == [tmp_path / "a" / "f"]


def test_etape_sans_arbre_actif_ne_note_rien(tmp_path, monkeypatch):
    principal = tmp_path / "d"
    principal.mkdir()
    subprocess.run(["git", "-C", str(principal), "init", "-q"], check=True, capture_output=True)
    monkeypatch.setattr(depot, "dossier_de_travail", lambda v, i: (str(principal), "test"))
    assert etape.retrouver(moteur_etape(tmp_path), "t") is None


def test_un_commentaire_ne_fait_pas_designer_l_arbre_seulement_lu(tmp_path):
    commande = "cd /lu && git log # lu\ncd /mien\ngit \\\n  add -A"
    assert [c.as_posix() for c in etape._cibles_shell(commande, tmp_path)] == [(tmp_path / "/mien").as_posix()]  # « /mien » prend le lecteur de tmp_path sous Windows


def test_etape_lit_la_commande_d_antigravity(tmp_path):
    evenement = {"event": "step_update", "step_update": {"tool_info": {
        "name": "run_command", "parameters": {"CommandLine": "git -C a add ."}}}}
    assert list(etape._cibles(evenement, tmp_path)) == [tmp_path / "a"]
