"""Sous-agents d'une tâche de développement : compte des traces, relance bornée (INV-SUBAGENT-1)."""

from types import SimpleNamespace

from goldenbrain import subagents
from goldenbrain.moteur import Tour


class FauxVault:
    """Vault temporaire réduit : une tâche dont la fiche est un fichier du tmp_path."""

    def __init__(self, chemin, genre: str) -> None:
        self.chemin, self.genre = chemin, genre

    def tache(self, ident):
        return SimpleNamespace(chemin=self.chemin, fm={"genre": self.genre}, titre="x")


def fiche(tmp_path, texte: str):
    chemin = tmp_path / "fiche.md"
    chemin.write_text(texte, encoding="utf-8")
    return chemin


def tour_avec_sous_agent(debut: int = 0) -> Tour:
    t = Tour("tache", "maintenant", None, traces_start=debut)
    t.subagents.add("a")
    return t


def test_traces_compte_seulement_la_section_traces(tmp_path):
    texte = "## Traces\n- un\n- deux\n\n## Autre\n- pas une trace\n"
    assert subagents.traces(texte) == 2


def test_note_retient_les_demarrages_sans_fin(tmp_path):
    t = Tour("tache", "maintenant", None)
    subagents.note(t, {"sous_agent": {"id": "a"}})
    subagents.note(t, {"sous_agent": {"id": "b", "fin": True}})
    assert t.subagents == {"a"}


def test_verdict_relance_une_fois_puis_bloque_sans_trace(tmp_path):
    vault = FauxVault(fiche(tmp_path, "## Traces\n"), "developpement")
    gate = subagents.Gate()
    assert gate.verdict(vault, "tache", tour_avec_sous_agent()) == "retry"
    assert gate.verdict(vault, "tache", tour_avec_sous_agent()) == "block"


def test_verdict_absent_quand_une_trace_est_ecrite(tmp_path):
    vault = FauxVault(fiche(tmp_path, "## Traces\n- sous-agent a : schéma établi\n"), "developpement")
    assert subagents.Gate().verdict(vault, "tache", tour_avec_sous_agent()) is None


def test_verdict_ignore_une_tache_hors_developpement(tmp_path):
    vault = FauxVault(fiche(tmp_path, "## Traces\n"), "operation")
    assert subagents.Gate().verdict(vault, "tache", tour_avec_sous_agent()) is None


def test_verdict_ignore_un_tour_sans_sous_agent(tmp_path):
    vault = FauxVault(fiche(tmp_path, "## Traces\n"), "developpement")
    assert subagents.Gate().verdict(vault, "tache", Tour("tache", "maintenant", None)) is None
