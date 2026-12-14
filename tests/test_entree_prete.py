"""INV-EXEC-13 : la consigne est lisible dès le lancement, même boucle du serveur bloquée."""
import asyncio
import sys
import time

import pytest

from goldenbrain.harnais import processus
from goldenbrain.harnais.claude import HarnaisClaude
from goldenbrain.harnais.processus import Processus

# Comme Claude : sans consigne au bout d'un court délai, il part sans elle.
FAUX = """import json, os, sys, threading
recu = []
t = threading.Thread(target=lambda: recu.append(sys.stdin.buffer.read().decode("utf-8")), daemon=True)
t.start(); t.join(1)
print(json.dumps({"type": "result", "subtype": "success", "result": recu[0] if recu else "SANS CONSIGNE"}), flush=True)
os._exit(0)
"""
MESSAGE = "bonjour « été »\n" + "x" * 200_000  # au-delà de la capacité d'un tube


@pytest.fixture
def boucle_bloquee(monkeypatch):
    vrai = asyncio.create_subprocess_exec

    async def lent(*a, **k):
        proc = await vrai(*a, **k)
        time.sleep(2.5)  # volontairement bloquant : le serveur saturé ne rend pas la main
        return proc
    monkeypatch.setattr(asyncio, "create_subprocess_exec", lent)


@pytest.fixture
def script(tmp_path):
    f = tmp_path / "faux.py"
    f.write_text(FAUX, encoding="utf-8")
    return f


def test_claude_recoit_sa_consigne_boucle_bloquee(boucle_bloquee, script, tmp_path, monkeypatch):
    h = HarnaisClaude({"dossier": str(tmp_path), "transcripts": str(tmp_path)})
    monkeypatch.setattr(h, "_argv", lambda *a, **k: [sys.executable, str(script)])

    async def jouer():
        return [ev async for ev in h.lancer(MESSAGE, session=None, deriver=False, consigne="", env={})]
    assert asyncio.run(jouer())[-1].texte == MESSAGE.strip()


def test_autres_assistants_recoivent_leur_consigne_boucle_bloquee(boucle_bloquee, script, tmp_path):
    async def jouer():
        return [x async for x in Processus().lignes([sys.executable, str(script)], MESSAGE, str(tmp_path), {})]
    assert asyncio.run(jouer())[-1]["result"] == MESSAGE


def test_consigne_vide_rend_une_fin_de_fichier():
    with processus.ready_stdin("") as f:
        assert f.read() == b""
