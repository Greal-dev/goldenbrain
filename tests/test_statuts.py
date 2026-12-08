"""INV-STATUT-1 : huit statuts, anciens noms lus à la volée, rien réécrit sur disque."""

import pytest

from conftest import ecrire, tache_md
from orchestrateur import etat_main, statuts
from orchestrateur.moteur import Moteur
from orchestrateur.vault import Invalide, Vault

T = "Projets/C1-Alpha/taches/"
RETOUR = "retour-humain"


def test_les_huit_dans_l_ordre():
    assert statuts.HUIT == ("a-faire", "en-cours", "pause", "en-attente", "bloque", "termine", "valide", "annule")


@pytest.mark.parametrize("brut,fm,attendu", [
    ("a-faire", {}, "a-faire"), ("confier-agent", {}, "a-faire"), ("en-cours", {}, "en-cours"), ("pause", {}, "pause"),
    (RETOUR, {}, "bloque"),  # le retour (question de l'agent) = Bloqué
    ("bloque", {}, "en-attente"), ("bloque", {"waiting-for": "le notaire"}, "en-attente"),
    ("bloque", {"echec_tour": "Quota atteint"}, "bloque"),  # tour en échec : l'IA reprend d'elle-même
    ("bloque", {"waiting-for": "x", "echec_tour": "y"}, "en-attente"),
    ("fait", {}, "termine"), ("termine", {}, "termine"), ("cloture", {}, "valide"), ("valide", {}, "valide"),
    ("abandonne", {}, "annule"), ("annule", {}, "annule"),
    ("retour-aleaume", {}, None), ("n-importe-quoi", {}, None), ("", {}, None)])
def test_correspondance(brut, fm, attendu):
    assert statuts.affiche(brut, fm, RETOUR) == attendu


def test_table_pour_l_interface():
    t = statuts.table("retour-aleaume")
    assert t["huit"] == list(statuts.HUIT) and t["alias"]["retour-aleaume"] == "bloque"
    assert t["alias"]["fait"] == "termine" and t["alias"]["bloque"] == "en-attente" and "retour-humain" not in t["alias"]


def test_saisie_ecrit_la_cle_que_lisent_les_autres_outils():
    for huit, cle in (("a-faire", "a-faire"), ("en-attente", "bloque"), ("bloque", RETOUR), ("termine", "fait"),
                      ("valide", "cloture"), ("annule", "abandonne"), ("pause", "pause")):
        assert statuts.saisi(huit, RETOUR) == cle


@pytest.fixture
def vault_huit(config, racine):
    for nom, st in (("a", "termine"), ("b", RETOUR), ("c", "pause"), ("d", "valide"), ("e", "annule"), ("f", "fait")):
        ecrire(racine, T + f"{nom}.md", tache_md(st, titre=nom))
    return Vault(config.vault)


def test_nouveaux_noms_lus_comme_les_anciennes_cles(vault_huit):
    v = vault_huit
    assert [v.tache(k).statut for k in "abcdef"] == ["fait", RETOUR, "pause", "cloture", "abandonne", "fait"]
    assert v.ouverte(v.tache("b")) and v.ouverte(v.tache("c"))  # le retour (Bloqué) et Pause restent ouverts
    assert not v.ouverte(v.tache("a")) and not v.ouverte(v.tache("d")) and not v.ouverte(v.tache("e"))  # sémantique inchangée


def test_saisi_puis_poser_ecrit_la_cle_historique(vault_huit):
    v = vault_huit
    for demande, cle in (("termine", "fait"), ("en-attente", "bloque"), ("bloque", RETOUR), ("annule", "abandonne"),
                         ("valide", "cloture"), ("pause", "pause")):
        v.poser_statut("f", v.cle_statut(demande))
        assert v.tache("f").fm["statut"] == cle
    with pytest.raises(Invalide):
        v.poser_statut("f", v.cle_statut("retour-aleaume"))  # un nom inconnu reste refusé


def test_lecture_n_ecrit_rien(vault_huit, config):
    avant = {p: p.read_bytes() for p in config.vault.racine.rglob("*.md")}
    v = vault_huit
    v.index(); [v.tache(k).statut for k in "abcdef"]
    assert {p: p.read_bytes() for p in config.vault.racine.rglob("*.md")} == avant  # INV-VAULT-1


def test_pause_est_en_file_sans_travail_ni_demande(config, vault_huit, faux):
    m = Moteur(config, vault_huit, {"faux": faux})
    e = etat_main.lire(m, vault_huit.tache("c"))
    assert e["cle"] == "file" and e["motif"] == "pause"
