"""Garde des outils d'un connecteur déclaré (lot 3, commits 2 et 3 : accord humain) : liste blanche, hook PreToolUse, fermeture par défaut.

Le hook s'exécute réellement (shell et interpréteur du test) ; le binaire Claude n'est jamais lancé : les
essais sur le vrai binaire sont consignés dans la fiche. Aucun secret ici : la liste ne porte que des noms.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from orchestrateur import connecteurs, connecteurs_registre as registre
from orchestrateur.harnais import garde_mcp
from orchestrateur.harnais.claude import HarnaisClaude

SCRIPT = Path(garde_mcp.__file__)


def appel(nom: str) -> str:
    return json.dumps({"tool_name": nom, "tool_input": {"arg": "valeur"}})


SH = shutil.which("sh")  # absent d'un poste Windows sans Git Bash : les essais de shell s'ignorent alors
sans_shell = pytest.mark.skipif(SH is None, reason="shell POSIX (sh) introuvable")


def decision_du_shell(liste: Path, appel_json: str, commande: str | None = None) -> tuple[int, str]:
    """Lance la commande du hook comme le fait Claude (shell) et rend (code de sortie, sortie).

    Chemins en `/` (as_posix) : un antislash serait lu par le shell, sous Windows (Git Bash)."""
    commande = commande or (f'"{Path(sys.executable).as_posix()}" "{SCRIPT.as_posix()}" '
                            f'"{liste.as_posix()}" || exit 2')
    r = subprocess.run([SH, "-c", commande], input=appel_json, capture_output=True, text=True,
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


@sans_shell
def test_hook_reel_autorise_la_lecture_et_refuse_l_ecriture(tmp_path):
    liste = tmp_path / "garde.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"]}), encoding="utf-8")
    code, sortie = decision_du_shell(liste, appel("mcp__faux__lire_note"))
    assert code == 0 and json.loads(sortie)["hookSpecificOutput"]["permissionDecision"] == "allow"
    code, sortie = decision_du_shell(liste, appel("mcp__faux__ecrire_note"))
    assert code == 0 and json.loads(sortie)["hookSpecificOutput"]["permissionDecision"] == "deny"


@sans_shell
def test_interpreteur_absent_bloque_l_appel_par_la_sortie_2(tmp_path):
    liste = tmp_path / "garde.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"]}), encoding="utf-8")
    code, _ = decision_du_shell(liste, appel("mcp__faux__lire_note"),
                                commande=f'"{tmp_path.as_posix()}/inexistant" "{SCRIPT.as_posix()}" '
                                         f'"{liste.as_posix()}" || exit 2')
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
    assert garde["soumis"] == ["mcp__faux__ecrire_note", "mcp__faux__frobnicate"]  # INV-CONN-4 : écriture et inconnu attendent l'accord


def test_connecteur_jamais_sonde_n_expose_aucun_outil():
    garde = connecteurs._garde([entree_declaree([])])["mcp_garde"]
    assert garde["autorises"] == [] and garde["soumis"] == [] and garde["serveurs"] == ["faux"]
    assert connecteurs._garde([]) == {}


def test_harnais_ecrit_liste_et_reglage_a_0600_puis_les_efface(tmp_path, monkeypatch):
    conf = {"mcp_serveurs": {"faux": {"command": "python3"}}, "mcp_dossier": str(tmp_path / "etat"),
            "mcp_garde": {"serveurs": ["faux"], "autorises": ["mcp__faux__lire_note"],
                          "soumis": ["mcp__faux__ecrire_note"]}}
    h = HarnaisClaude(conf)
    fichiers = h._garde_ecrire()
    liste, reglages = fichiers
    for f in fichiers:
        if os.name != "nt":
            assert stat.S_IMODE(f.stat().st_mode) == 0o600
    assert json.loads(liste.read_text(encoding="utf-8")) == {
        "autorises": ["mcp__faux__lire_note"], "soumis": ["mcp__faux__ecrire_note"],
        "accords": str(tmp_path / "etat" / "accords")}
    hooks = json.loads(reglages.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert hooks[0]["matcher"] == "mcp__faux__.*"
    assert hooks[0]["hooks"][0]["command"].endswith("|| exit 2")
    assert hooks[0]["hooks"][0]["timeout"] > garde_mcp.DELAI_ACCORD  # sinon Claude coupe l'attente avant le refus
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


# --- INV-CONN-4 : accord humain -----------------------------------------------------------------

def liste_soumise(tmp_path: Path) -> Path:
    accords = tmp_path / "accords"
    liste = tmp_path / "liste.json"
    liste.write_text(json.dumps({"autorises": ["mcp__faux__lire_note"], "soumis": ["mcp__faux__ecrire_note"],
                                 "accords": str(accords)}), encoding="utf-8")
    return liste


def repondre_quand_demande(accords: Path, contenu: str) -> threading.Thread:
    """Joue la personne : attend la demande déposée par le hook, puis écrit la réponse."""
    def agir():
        for _ in range(200):
            demandes = list(accords.glob("*.demande.json")) if accords.exists() else []
            if demandes:
                (accords / demandes[0].name.replace(".demande.json", ".reponse")).write_text(contenu, encoding="utf-8")
                return
            time.sleep(0.02)
    t = threading.Thread(target=agir)
    t.start()
    return t


def test_outil_soumis_passe_seulement_sur_oui_de_la_personne(tmp_path, monkeypatch):
    liste = liste_soumise(tmp_path)
    monkeypatch.setattr(garde_mcp, "PAS", 0.02)
    t = repondre_quand_demande(tmp_path / "accords", "oui")
    assert garde_mcp.decision(str(liste), appel("mcp__faux__ecrire_note")) == {"permissionDecision": "allow"}
    t.join()
    assert not list((tmp_path / "accords").iterdir())  # la réponse sert une fois, la demande est retirée


@pytest.mark.parametrize("reponse", ["non", "", "OUI", "oui oui", "oui\nnon", "true"])
def test_toute_reponse_autre_que_oui_refuse(tmp_path, reponse):
    accords = tmp_path / "accords"
    t = repondre_quand_demande(accords, reponse)
    assert garde_mcp.demander(str(accords), json.loads(appel("mcp__faux__ecrire_note")), delai=2, pas=0.02) is False
    t.join()


def test_silence_passe_le_delai_vaut_refus_et_nettoie(tmp_path):
    accords = tmp_path / "accords"
    debut = time.monotonic()
    assert garde_mcp.demander(str(accords), json.loads(appel("mcp__faux__ecrire_note")), delai=0.3, pas=0.05) is False
    assert time.monotonic() - debut < 5
    assert not list(accords.iterdir())


def test_demande_deposee_porte_l_outil_les_arguments_complets_et_la_tache(tmp_path, monkeypatch):
    accords = tmp_path / "accords"
    monkeypatch.setenv("ORCH_TACHE", "2026-12-06-essai")
    vu = {}

    def lire():
        for _ in range(200):
            d = list(accords.glob("*.demande.json")) if accords.exists() else []
            if d:
                vu.update(json.loads(d[0].read_text(encoding="utf-8")))
                if os.name != "nt":
                    vu["mode"] = stat.S_IMODE(d[0].stat().st_mode)
                return
            time.sleep(0.02)
    t = threading.Thread(target=lire)
    t.start()
    gros = {"tool_name": "mcp__faux__ecrire_note", "tool_input": {"texte": "x" * 5000}}
    garde_mcp.demander(str(accords), gros, delai=1, pas=0.02)
    t.join()
    assert vu["outil"] == "mcp__faux__ecrire_note" and vu["tache"] == "2026-12-06-essai"
    assert "tronque" not in vu
    assert vu["arguments"] == json.dumps({"texte": "x" * 5000}, ensure_ascii=False)
    assert vu.get("mode", 0o600) == 0o600


def test_arguments_au_dela_de_la_limite_refuses_sans_demande(tmp_path, monkeypatch):
    liste = liste_soumise(tmp_path)
    accords = tmp_path / "accords"
    monkeypatch.setattr(garde_mcp, "PAS", 0.02)
    trop_long = {"tool_name": "mcp__faux__ecrire_note", "tool_input": {"texte": "x" * garde_mcp.LIMITE_ARGUMENTS}}
    decision = garde_mcp.decision(str(liste), json.dumps(trop_long))
    assert decision["permissionDecision"] == "deny"
    assert "arguments trop longs pour être jugés" in decision["permissionDecisionReason"]
    assert not accords.exists() or not list(accords.iterdir())  # aucune demande d'accord déposée


def test_arguments_juste_sous_la_limite_demandent_l_accord(tmp_path, monkeypatch):
    liste = liste_soumise(tmp_path)
    monkeypatch.setattr(garde_mcp, "PAS", 0.02)
    juste = {"tool_name": "mcp__faux__ecrire_note", "tool_input": {"texte": "x" * 19900}}
    t = repondre_quand_demande(tmp_path / "accords", "oui")
    assert garde_mcp.decision(str(liste), json.dumps(juste)) == {"permissionDecision": "allow"}
    t.join()


def test_outil_hors_liste_ou_dossier_d_accords_absent_refuse_sans_attendre(tmp_path):
    liste = liste_soumise(tmp_path)
    assert garde_mcp.decision(str(liste), appel("mcp__faux__inconnu"))["permissionDecision"] == "deny"
    sans_dossier = tmp_path / "sans.json"
    sans_dossier.write_text(json.dumps({"autorises": [], "soumis": ["mcp__faux__ecrire_note"]}), encoding="utf-8")
    assert garde_mcp.decision(str(sans_dossier), appel("mcp__faux__ecrire_note"))["permissionDecision"] == "deny"
