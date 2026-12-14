"""Aperçu de `orch arbre` : la sortie est bornée à 8 Ko ; `--tout` rend la liste complète."""

from goldenbrain import cli_arbre


def test_liste_courte_rendue_entiere():
    lignes = ["tâche A", "  tâche B"]
    assert cli_arbre.bound_lines(lignes) == lignes


def test_liste_longue_coupee_avec_mention_de_tout():
    lignes = ["x" * 99] * 200  # ≈ 20 Ko
    rendu = cli_arbre.bound_lines(lignes)
    assert len(rendu) < len(lignes)
    assert "--tout" in rendu[-1]
    assert sum(len(x.encode("utf-8")) + 1 for x in rendu[:-1]) <= cli_arbre.PREVIEW_BYTES


def test_tout_rend_la_liste_complete():
    lignes = ["x" * 99] * 200
    assert cli_arbre.bound_lines(lignes, everything=True) == lignes
