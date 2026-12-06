"""Le serveur doit s'importer sous Windows : `os.statvfs` n'y existe pas (essais publics rouges, 05/12)."""

import os
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"
CODE = """
import os
from pathlib import Path
if hasattr(os, "statvfs"):
    del os.statvfs
from orchestrateur import hygiene
from orchestrateur.harnais import processus
print(hygiene.sysh.occupation(Path(".")))
"""


def test_import_sans_statvfs_comme_sous_windows():
    r = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, encoding="utf-8", timeout=60,
                       env={**os.environ, "PYTHONPATH": str(SRC)})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "(0, 0)"
