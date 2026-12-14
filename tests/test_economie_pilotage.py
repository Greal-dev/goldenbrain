"""Tâche de pilotage (rang 8 de l'étude) : pas d'opus ni d'effort xhigh par la seule conception."""

from types import SimpleNamespace

import pytest

from goldenbrain import economie
from goldenbrain.moteur import Moteur

CONF = SimpleNamespace(effort_defaut="high", effort_conception="xhigh", famille_defaut="sonnet")
TEXTE = "Stratégie : architecture et conception du positionnement de GoldenBrain"


def test_pilotage_sans_effort_pose_reste_en_effort_defaut():
    assert economie.effort_voulu({"genre": "pilotage"}, TEXTE, CONF) == "high"


def test_autre_genre_garde_effort_conception():
    assert economie.effort_voulu({"genre": "autre"}, TEXTE, CONF) == "xhigh"


def test_pilotage_n_obtient_pas_opus():
    assert economie.profil(TEXTE, False, False, "sonnet", True)[0] == "sonnet"


def test_hors_pilotage_la_regle_opus_s_applique():
    assert economie.profil(TEXTE, False, False, "sonnet", False)[0] == "opus"


@pytest.mark.parametrize("position,pose,echecs,attendu", [
    ("performance", {}, 0, "moyen"),  # un cran de curseur ne suffit pas
    ("performance_max", {}, 0, "grand"),
    ("performance", {"economie": "performance"}, 0, "grand"),  # posé sur la fiche
    ("performance", {"modele": "grand-special"}, 0, "grand-special"),
    ("performance", {}, 2, "grand"),  # escalade après deux échecs
    ("economie", {}, 0, "petit"),  # vers le bas, le curseur agit toujours
])
def test_curseur_ne_monte_pas_le_pilotage_en_opus(config, vault, faux, position, pose, echecs, attendu):
    config.harnais = {"faux": {"familles": {"rapide": "petit", "sonnet": "moyen", "opus": "grand"}}}
    config.economie.famille_defaut, config.economie.position = "sonnet", position
    m = Moteur(config, vault, {"faux": faux})
    t = vault.tache("mere")
    t.fm.update({"genre": "pilotage", **pose})
    m.economie.echecs["mere"] = echecs
    assert m.economie.decider(t).modele == attendu


def test_curseur_monte_toujours_les_autres_taches(config, vault, faux):
    config.harnais = {"faux": {"familles": {"rapide": "petit", "sonnet": "moyen", "opus": "grand"}}}
    config.economie.famille_defaut, config.economie.position = "sonnet", "performance"
    assert Moteur(config, vault, {"faux": faux}).economie.decider(vault.tache("mere")).modele == "grand"
