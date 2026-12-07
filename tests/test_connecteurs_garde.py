"""Garde des outils d'un connecteur déclaré (lot 3, commit 2) : liste blanche, hook PreToolUse, fermeture par défaut.

Le hook s'exécute réellement (shell et interpréteur du test) ; le binaire Claude n'est jamais lancé : les
essais sur le vrai binaire sont consignés dans la fiche. Aucun secret ici : la liste ne porte que des noms.
"""

from __future__ import annotations

import asyncio
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from orchestrateur import connecteurs, connecteurs_registre as registre
from orchestrateur.harnais import garde_mcp
from orchestrateur.harnais.claude import HarnaisClaude

SCRIPT = Path(garde_mcp.__file__)


def appel(nom: str) -> str:
    return json.dumps({"tool_name": nom, "tool_input": {"arg": "valeur"}})


def decision_du_shell(liste: Path, appel_json: str, commande: str | None = None) -> tuple[int, str]:
    """Lance la commande du hook comme le fait Claude (shell) et rend (code de sortie, sortie)."""
    commande = commande or f'"{sys.executable}" "{SCRIPT}" "{liste}" || exit 2'
    r = subprocess.run(["/bin/sh", "-c", commande], input=appel_json, capture_output=True, text=True,
                       encoding="utf-8", timeout=30)
    return r.returncode, r.stdout


def test_decision_autorise_seulement_les_noms_de_la_liste(tmp_path):
    liste = tmp_path / "garde.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"]}), encoding="utf-8")
    assert garde_mcp.decision(str(liste), appel("mcp__faux__lire_note")) == {"permissionDecision": "allow"}
    for nom in ("mcp__faux__ecrire_note", "mcp__faux__lire_note_x", "mcp__faux__LIRE_NOTE", "mcp__faux__",
                "mcp__autre__lire_note", ""):
        assert garde_mcp.decision(str(liste), appel(nom))["permissionDecision"] == "deny", nom


@pytest.mark.parametrize("entree", ["pas du json", "[]", json.dumps({"tool_name": 3}), json.dumps({"autre": 1})])
def test_entree_illisible_refusee(tmp_path, entree):
    liste = tmp_path / "garde.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"]}), encoding="utf-8")
    assert garde_mcp.decision(str(liste), entree)["permissionDecision"] == "deny"


def test_liste_absente_ou_corrompue_refuse_tout(tmp_path):
    assert garde_mcp.decision(str(tmp_path / "absente.json"), appel("mcp__faux__lire_note"))["permissionDecision"] == "deny"
    corrompue = tmp_path / "corrompue.json"
    corrompue.write_text("{pas du json", encoding="utf-8")
    assert garde_mcp.decision(str(corrompue), appel("mcp__faux__lire_note"))["permissionDecision"] == "deny"


def test_hook_reel_autorise_la_lecture_et_refuse_l_ecriture(tmp_path):
    liste = tmp_path / "garde.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"]}), encoding="utf-8")
    code, sortie = decision_du_shell(liste, appel("mcp__faux__lire_note"))
    assert code == 0 and json.loads(sortie)["hookSpecificOutput"]["permissionDecision"] == "allow"
    code, sortie = decision_du_shell(liste, appel("mcp__faux__ecrire_note"))
    assert code == 0 and json.loads(sortie)["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_interpreteur_absent_bloque_l_appel_par_la_sortie_2(tmp_path):
    liste = tmp_path / "garde.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"]}), encoding="utf-8")
    code, _ = decision_du_shell(liste, appel("mcp__faux__lire_note"),
                                commande=f'"{tmp_path}/inexistant" "{SCRIPT}" "{liste}" || exit 2')
    assert code == 2  # Claude traite la sortie 2 comme un blocage : jamais un passage par défaut


def entree_declaree(vus: list[str], surcharges: dict[str, str] | None = None) -> registre.Entree:
    e = registre.valider({"nom": "faux", "transport": "stdio", "commande": "python3", "arguments": [],
                          "secrets": [], "vus": vus})
    return registre.Entree(**{**e.__dict__, "surcharges": surcharges or {}})


def test_liste_blanche_du_tour_ne_contient_que_les_lectures_vues_et_classees():
    propres = [entree_declaree(["get_user", "ecrire_note", "get_and_delete", "frobnicate"],
                               surcharges={"get_and_delete": "lecture"})]
    garde = connecteurs._garde(propres)["mcp_garde"]
    assert garde["serveurs"] == ["faux"]
    assert garde["autorises"] == ["mcp__faux__get_and_delete", "mcp__faux__get_user"]


def test_connecteur_jamais_sonde_n_expose_aucun_outil():
    garde = connecteurs._garde([entree_declaree([])])["mcp_garde"]
    assert garde["autorises"] == [] and garde["serveurs"] == ["faux"]
    assert connecteurs._garde([]) == {}


def test_harnais_ecrit_liste_et_reglage_a_0600_puis_les_efface(tmp_path, monkeypatch):
    conf = {"mcp_serveurs": {"faux": {"command": "python3"}}, "mcp_dossier": str(tmp_path / "etat"),
            "mcp_garde": {"serveurs": ["faux"], "autorises": ["mcp__faux__lire_note"]}}
    h = HarnaisClaude(conf)
    fichiers = h._garde_ecrire()
    liste, reglages = fichiers
    for f in fichiers:
        if os.name != "nt":
            assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert json.loads(liste.read_text(encoding="utf-8")) == {"autorises": ["mcp__faux__lire_note"]}
    hooks = json.loads(reglages.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert hooks[0]["matcher"] == "mcp__faux__.*"
    assert hooks[0]["hooks"][0]["command"].endswith("|| exit 2")
    h.garde_reglages = reglages
    # Le binaire n'est jamais lancé : un exécutable simulé évite de dépendre du PATH du poste (CI sans claude).
    monkeypatch.setattr("orchestrateur.harnais.claude.shutil.which", lambda nom: f"/usr/bin/{nom}")
    argv = h._argv("s", False, "", "")
    assert argv[argv.index("--settings") + 1] == str(reglages)
    # Fin de tour : le lancement efface la liste et le réglage, même si le tour échoue.
    async def tour_factice(self, *a, **k):
        raise RuntimeError("tour interrompu")
        yield  # pragma: no cover
    monkeypatch.setattr(HarnaisClaude, "_tour", tour_factice)
    h2 = HarnaisClaude({**conf, "mcp_dossier": str(tmp_path / "etat2")})

    async def jouer():
        async for _ in h2.lancer("m", session=None, deriver=False, consigne="", env={}):
            pass
    with pytest.raises(RuntimeError):
        asyncio.run(jouer())
    assert not list((tmp_path / "etat2").glob("mcp-tour-*.json"))
