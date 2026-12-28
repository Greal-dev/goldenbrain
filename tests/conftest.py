import copy
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from gb import config  # noqa: E402
from gb.api import Application, creer_serveur  # noqa: E402

FAUX = str(Path(__file__).resolve().parent / "faux_harnais.py")

TACHE = """---
type: tache
created: 2026-12-01
statut: a-faire
tags: [a, b]
priorite: haute
---

# Ranger le grenier

Trier les cartons.

## Registre

- 2026-12-02 10:00 · moi · Cartons comptés : 12.
"""


@pytest.fixture
def app(tmp_path, monkeypatch):
    cerveau = tmp_path / "cerveau"
    for rel, contenu in {
        "AGENTS.md": "# Racine\n",
        "taches/pilotage.md": "---\nstatut: en-cours\n---\n\n# Pilotage général\n",
        "Maison/taches/grenier.md": TACHE,
        "Maison/Jardin/taches/tailler.md": "---\nstatut: a-faire\n---\n\n# Tailler la haie\n",
        "Maison/Jardin/plan.md": "# Plan\n",
        "Maison/comptes.csv": "a;b\n",
        "Travail/note.md": "# Note\n",
    }.items():
        p = cerveau / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(contenu, "utf-8", newline="\n")
    monkeypatch.setenv("GB_ETAT", str(tmp_path / "etat"))
    cfg = copy.deepcopy(config.DEFAUTS)
    cfg["cerveau"].update(racine=str(cerveau), nom="Test")
    cfg["hygiene"]["proteges"] = ["*.csv"]
    cfg["serveur"]["port"] = 0
    cfg["harnais"]["faux"] = {"commande": [sys.executable, FAUX, "{prompt}"], "format": "claude",
                              "reprise": ["--resume", "{session}"], "autonomie": []}
    cfg["profils"] = {
        "a": {"harnais": "faux", "env": {"FAUX_NOM": "a", "FAUX_LIMITE": str(tmp_path / "limite-a")}},
        "b": {"harnais": "faux", "env": {"FAUX_NOM": "b"}},
    }
    cfg["ordre"] = ["a", "b"]
    a = Application(cfg)
    a.tmp = tmp_path
    return a


@pytest.fixture
def serveur(app):
    s = creer_serveur(app, 0)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"127.0.0.1:{s.server_address[1]}"
    s.shutdown()
