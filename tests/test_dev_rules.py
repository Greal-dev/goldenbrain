"""INV-REGLES-1 : les règles de développement ne pèsent que sur les tours qui en relèvent."""
import json
from types import SimpleNamespace

from goldenbrain import dev_rules
from goldenbrain.harnais.claude import HarnaisClaude


def _rules(tmp_path):
    root = tmp_path / "rules"
    root.mkdir()
    (root / "dev.md").write_text('---\npaths:\n  - "**/*.py"\n---\n\nrègle', encoding="utf-8")
    (root / "toujours.md").write_text("# Règle transverse\n\npaths: cité hors en-tête\n", encoding="utf-8")
    return root


def _task(titre, genre=""):
    return SimpleNamespace(titre=titre, fm={"genre": genre})


def test_exclues_hors_developpement(tmp_path):
    root = _rules(tmp_path)
    conf = dev_rules.for_turn({}, "claude", _task("Suivre le loyer", "operation"), root)
    assert conf[dev_rules.KEY] == [str(root / "dev.md")]


def test_gardees_sinon(tmp_path):
    root = _rules(tmp_path)
    pilotage = _task("Choisir le nom", "pilotage")
    assert dev_rules.for_turn({}, "claude", _task("Corriger l'API", "developpement"), root) == {}
    assert dev_rules.for_turn({}, "claude", _task("Regarder cela"), root) == {}
    assert dev_rules.for_turn({}, "codex", pilotage, root) == {}
    assert dev_rules.for_turn({"distant": {"nom": "x"}}, "claude", pilotage, root) == {"distant": {"nom": "x"}}


def test_reglage_passe_a_claude(monkeypatch):
    monkeypatch.setattr("shutil.which", lambda nom: f"/bin/{nom}")
    argv = HarnaisClaude({dev_rules.KEY: ["/regles/dev.md"]})._argv(None, False, "")
    assert json.loads(argv[argv.index("--settings") + 1]) == {"claudeMdExcludes": ["/regles/dev.md"]}
    assert "--settings" not in HarnaisClaude({})._argv(None, False, "")


def test_un_seul_reglage_avec_la_garde(tmp_path, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda nom: f"/bin/{nom}")
    h = HarnaisClaude({dev_rules.KEY: ["/regles/dev.md"], "mcp_dossier": str(tmp_path),
                       "mcp_garde": {"serveurs": ["ventes"]}})
    h.garde_fichiers = h._garde_ecrire()
    argv = h._argv(None, False, "")
    assert argv.count("--settings") == 1
    reglages = json.loads(h.garde_reglages.read_text(encoding="utf-8"))
    assert reglages["claudeMdExcludes"] == ["/regles/dev.md"] and reglages["hooks"]["PreToolUse"]
