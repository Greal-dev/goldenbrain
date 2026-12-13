"""INV-ATTENTE-1 : attente de prérequis calculée (terminé = levé, lien cassé), ligne de déblocage unique
et idempotente, tâche non ouverte ignorée."""

import re
import time

from goldenbrain import fiches, liens, logbook, logbook_files
from conftest import ecrire, tache_md

T = "Projets/C1-Alpha/taches/"


def attente(vault, ident):
    return liens.attente_de(vault.index()[0], ident, vault.cfg.statuts_ouverts)


def traces(vault, ident):
    chemin = vault.tache(ident).chemin
    return fiches.lire(chemin) + logbook_files.read_log(chemin)  # traces au journal, corps inclus


def test_prerequis_ouvert_fait_attendre_et_termine_leve_l_attente(vault):
    liens.lier(vault, "enfant", "prerequis", "mere")
    a = attente(vault, "enfant")
    assert a == {"attend": [{"id": "mere", "titre": "Mère", "statut": "a-faire"}], "casses": []}
    assert attente(vault, "mere") is None
    for fini in ("fait", "abandonne"):  # pas « cloture » : même taille que « a-faire », cache d'index par (mtime, taille)
        vault.poser_statut("mere", fini)
        assert attente(vault, "enfant") is None, fini
        vault.poser_statut("mere", "a-faire")


def test_prerequis_introuvable_est_un_lien_casse_pas_une_attente(vault):
    vault.modifier("enfant", {"prerequis": ["fantome"]})
    assert attente(vault, "enfant") == {"attend": [], "casses": ["fantome"]}
    noeuds = [{"id": k, "type": "tache", "enfants": []} for k in ("enfant", "mere")]
    liens.annoter(noeuds, vault.index()[0], vault.cfg.statuts_ouverts)
    assert "attend" not in noeuds[0] and noeuds[0]["liens_casses"] == 1 and "liens_casses" not in noeuds[1]


def test_tache_fermee_n_attend_pas_et_le_noeud_porte_l_attente(vault):
    liens.lier(vault, "enfant", "prerequis", "mere")
    noeuds = [{"id": "enfant", "type": "tache", "enfants": []}]
    liens.annoter(noeuds, vault.index()[0], vault.cfg.statuts_ouverts)
    assert [p["id"] for p in noeuds[0]["attend"]] == ["mere"] and noeuds[0]["liens_casses"] == 0
    vault.poser_statut("enfant", "abandonne")
    assert attente(vault, "enfant") is None


def test_deblocage_une_ligne_quand_plus_rien_n_attend(vault):
    liens.lier(vault, "petit", "prerequis", "mere")
    liens.lier(vault, "petit", "prerequis", "enfant")
    vault.poser_statut("mere", "fait")
    assert "Prérequis terminé" not in traces(vault, "petit")  # « enfant » attend encore
    vault.poser_statut("enfant", "fait")
    texte = traces(vault, "petit")
    assert texte.count("Prérequis terminé : Enfant — plus rien n'attend") == 1
    assert "## Traces" in texte and vault.tache("petit").statut == "a-faire"  # aucun statut changé


def test_deblocage_idempotent_et_sans_ligne_hors_transition(vault):
    liens.lier(vault, "enfant", "prerequis", "mere")
    vault.poser_statut("mere", "fait")
    vault.poser_statut("mere", "cloture")  # terminé -> terminé : pas de deuxième ligne
    journal = logbook.log_path(vault.tache("enfant").chemin)  # trace d'une minute passée : le texte seul fait foi
    journal.write_text(re.sub(r"- \d{4}-\d\d-\d\d \d\d:\d\d", "- 2026-01-01 08:00", journal.read_text("utf-8")),
                       encoding="utf-8")
    liens.debloquer(vault, "mere")  # rappel direct : la ligne existe déjà
    assert traces(vault, "enfant").count("Prérequis terminé") == 1


def test_deblocage_ignore_la_tache_deja_fermee(vault):
    liens.lier(vault, "enfant", "prerequis", "mere")
    vault.poser_statut("enfant", "abandonne")
    vault.poser_statut("mere", "fait")
    assert "Prérequis terminé" not in traces(vault, "enfant")


def test_arbre_2000_taches_reste_rapide(vault, racine):
    for i in range(2000):
        pre = f"prerequis: [t{i - 1}]\n" if i % 2 else ""
        ecrire(racine, f"{T}t{i}.md", tache_md(extra=pre, titre=f"T{i}"))
    taches = vault.index()[0]
    debut = time.perf_counter()
    res = liens.attentes(taches, vault.cfg.statuts_ouverts)
    assert len(res) == 1000 and time.perf_counter() - debut < 1.0
