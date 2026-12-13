"""Session neuve par lot d'intégration (INV-LOT-1) : sans clé rien ne change, avec clé la session est
neuve et l'amorce porte les branches du ticket, relance GoldenBrain conservée, plafond, reçu."""

import asyncio
import re
from types import SimpleNamespace

from goldenbrain import logbook_files, lot
from goldenbrain.moteur import Moteur

from test_compactage import finir

BRANCHE_TICKET = "gb/un-lot-cible"


def _ticket(vault, branches: str):
    vault.modifier("enfant", {}, {"fait": f"travail sur {branches}"})


def _lot(vault, session: str | None):
    maj = {"session_par_lot": "oui"} if session is None else {"session": session, "session_par_lot": "oui"}
    vault.modifier("mere", maj)


def _soumet(m: Moteur, *args, **kw):
    # Moteur.soumettre a besoin d'une boucle asyncio active (reveil._lancer_boucle).
    async def jouer():
        m.soumettre(*args, **kw)
        await finir(m)

    asyncio.run(jouer())


def test_sans_cle_la_session_est_conservee(config, vault, faux):
    vault.modifier("mere", {"session": "ancienne"})
    m = Moteur(config, vault, {"faux": faux})
    _soumet(m, "mere", "Intègre la branche")
    assert faux.lances[0]["session"] == "ancienne"
    assert "Reçu de lot" not in logbook_files.read_with_log(vault.tache("mere").chemin)


def test_avec_cle_session_neuve_et_amorce_des_branches(config, vault, faux):
    _ticket(vault, BRANCHE_TICKET)
    _lot(vault, "ancienne")
    m = Moteur(config, vault, {"faux": faux})
    _soumet(m, "mere", "Intègre le ticket", de="enfant")
    lancement = faux.lances[0]
    assert lancement["session"] is None  # session neuve : la clé de lot l'impose
    assert BRANCHE_TICKET in lancement["message"] and "Intègre le ticket" in lancement["message"]
    recus = [x for x in logbook_files.trace_lines(vault.tache("mere").chemin) if "Reçu de lot" in x]
    assert len(recus) == 1 and re.match(r"- \d{4}-\d\d-\d\d \d\d:\d\d — ", recus[0])  # une trace datée, au journal


def test_relance_goldenbrain_garde_la_session(config, vault, faux):
    _lot(vault, "ancienne")
    m = Moteur(config, vault, {"faux": faux})
    _soumet(m, "mere", "[GoldenBrain — conclus] Donne ta fiche")
    assert faux.lances[0]["session"] == "ancienne"


def test_amorce_ecarte_les_branches_anciennes_au_plafond(vault, config):
    m = Moteur(config, vault, {})
    _ticket(vault, " ".join(f"gb/{'b' * 190}-{i:03d}" for i in range(150)))
    texte = lot.primer(m, SimpleNamespace(de="enfant"), "suite")
    prefixe = texte[: texte.index("suite")]
    assert len(prefixe) <= lot.LIMIT + 2
    assert "-149" in prefixe  # la plus récente reste
    assert "-000" not in prefixe  # la plus ancienne est écartée
    assert texte.endswith("suite")


def test_actif_exige_oui_et_relance_gb_ne_debute_pas_de_lot():
    assert lot.enabled({"session_par_lot": "oui"})
    assert not lot.enabled({})
    assert not lot.enabled({"session_par_lot": "non"})
    assert not lot.starts_batch({"session_par_lot": "oui"}, "[GoldenBrain — fiche manquante]")
    assert lot.starts_batch({"session_par_lot": "oui"}, "Intègre")
