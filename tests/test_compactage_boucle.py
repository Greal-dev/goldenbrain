"""INV-COMPACT-2 : fenêtre lue dans le result, plancher au socle, relance d'un compactage en boucle.

Faux exécutable Python et faux harnais : jamais le vrai claude ; vault temporaire.
"""

import asyncio
import sys

from conftest import FauxHarnais, scenario_ok
from orchestrateur.config import ConfigCompactage
from orchestrateur.harnais import Evenement
from orchestrateur.harnais.claude import HarnaisClaude
from orchestrateur.moteur import Moteur
from test_compactage import finir

FAUX_CLAUDE_BOUCLE = r'''
import json, sys
sys.stdin.read()
def emettre(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()
def appel(n):
    emettre({"type": "assistant", "session_id": "s-9", "message": {"content": [], "usage": {
        "input_tokens": 1, "cache_read_input_tokens": n - 1, "cache_creation_input_tokens": 0}}})
emettre({"type": "system", "subtype": "init", "session_id": "s-9"})
appel(160000)
emettre({"type": "system", "subtype": "compact_boundary", "session_id": "s-9"})
appel(78000)
appel(95000)
emettre({"type": "result", "subtype": "success", "is_error": True, "session_id": "s-9",
         "api_error": "autocompact_thrashing", "terminal_reason": "rapid_refill_breaker",
         "result": "Autocompact is thrashing", "modelUsage": {
             "claude-sonnet-5-5": {"contextWindow": 1000000}, "claude-haiku-5-5": {"contextWindow": 200000}}})
'''


def test_fenetre_socle_et_boucle_lus_dans_le_result_claude(tmp_path):
    """Régression (07/12) : la fenêtre réelle (1 M) était ignorée et le socle jamais mesuré."""
    script = tmp_path / "faux_claude.py"
    script.write_text(FAUX_CLAUDE_BOUCLE, encoding="utf-8")
    h = HarnaisClaude({"commande": sys.executable, "dossier": str(tmp_path), "arguments": [str(script)]})

    async def tour():
        return [ev async for ev in h.lancer("x", session="abc", deriver=False, consigne="", env={})]
    erreur = asyncio.run(tour())[-1]
    assert erreur.type == "erreur"
    # Séance reprise : le premier appel n'est pas le socle ; le premier après compactage l'est.
    assert erreur.mesure == {"contexte": 95_000, "cout": None, "fenetre": 1_000_000, "socle": 78_000,
                             "boucle": True}


def test_seuil_inferieur_au_socle_releve_au_plancher(config, vault, faux):
    """Régression (07/12) : seuil de 90 k sous un socle de 63-78 k, Claude Code coupait le tour
    (autocompact_thrashing). Le plancher (1,5 × socle) prime sur le plafond."""
    m = Moteur(config, vault, {"faux": faux})
    t = vault.tache("mere")
    config.compactage = ConfigCompactage(pct=45, plafond=100_000)
    assert m.seuil_de(t, "faux", "")["seuil"] == 90_000  # fenêtre inconnue 200 k, 45 %
    m._socles["mere"] = 80_000
    s = m.seuil_de(t, "faux", "")
    assert (s["plancher"], s["seuil"]) == (120_000, 120_000)  # le plancher l'emporte sur le plafond de 100 k
    config.compactage = ConfigCompactage(pct=45, plafond=150_000)
    assert m.seuil_de(t, "faux", "sonnet")["seuil"] == 150_000  # plafond au-dessus du plancher : il tient
    m._fenetres_lues["faux"] = 1_000_000  # fenêtre rapportée par le harnais : prime sur la table
    assert m.seuil_de(t, "faux", "")["fenetre"] == 1_000_000


def _boucle(n_boucles: int):
    """Faux harnais : `n_boucles` tours coupés pour compactage en boucle, puis des tours réussis."""
    class Boucle(FauxHarnais):
        lances, arrets, liberer, posees = [], [], None, []
        compactage = None

        async def lancer(self, message, *, session, deriver, consigne, env, modele=""):
            type(self).lances.append({"message": message, "session": session})
            type(self).posees.append(self.compactage)
            if len(type(self).lances) <= n_boucles:
                yield Evenement("session", session="s-1")
                yield Evenement("erreur", texte="Autocompact is thrashing", mesure={
                    "contexte": 95_000, "socle": 80_000, "fenetre": 1_000_000, "boucle": True})
            else:
                for ev in scenario_ok("s-2"):
                    yield ev
    return Boucle


def _jouer(config, vault, classe):
    async def scenario():
        m = Moteur(config, vault, {"faux": classe})
        m.soumettre("mere", "avance")
        await finir(m)
        return m
    return asyncio.run(scenario())


def test_compactage_en_boucle_relance_avec_seuil_releve(config, vault):
    config.compactage = ConfigCompactage(pct=45, plafond=150_000)
    classe = _boucle(1)
    _jouer(config, vault, classe)
    assert len(classe.lances) == 2
    assert "compactage en boucle" in classe.lances[1]["message"] and classe.lances[1]["session"] == "s-1"
    # 1er tour : fenêtre inconnue 200 k -> 90 k ; relance : fenêtre lue 1 M, plafond 150 k doublé.
    assert classe.posees[0][1] == 90_000 and classe.posees[1][1] == 300_000
    assert vault.tache("mere").statut != "bloque"


def test_compactage_en_boucle_deux_fois_ouvre_une_conversation_neuve(config, vault):
    classe = _boucle(2)
    _jouer(config, vault, classe)
    assert len(classe.lances) == 3
    assert classe.lances[2]["session"] is None and classe.lances[2]["message"].startswith("[Nouvelle conversation")
    assert "avance" in classe.lances[2]["message"] and vault.tache("mere").statut != "bloque"


def test_compactage_en_boucle_trois_fois_reste_un_echec_sans_boucle_de_relances(config, vault):
    classe = _boucle(5)
    _jouer(config, vault, classe)
    assert len(classe.lances) == 3 and vault.tache("mere").statut == "bloque"
