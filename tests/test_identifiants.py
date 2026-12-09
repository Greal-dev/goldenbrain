"""Identifiants en anglais (INV-IDENT-1) : lexique, détection, cliquet de la porte.

Arbres temporaires (`tmp_path`) ; la liste de référence et le lexique réels ne sont lus qu'en lecture seule.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import identifiants  # noqa: E402


@pytest.fixture
def arbre(tmp_path, monkeypatch):
    """Faux dépôt : `src/goldenbrain/` + une liste de référence vide ; renvoie une fonction d'écriture de module."""
    (tmp_path / identifiants.PAQUET).mkdir(parents=True)
    monkeypatch.setattr(identifiants, "RACINE", tmp_path)
    monkeypatch.setattr(identifiants, "REFERENCE", tmp_path / "ref.txt")

    def ecrire(nom: str, source: str) -> None:
        f = tmp_path / identifiants.PAQUET / nom
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(source, encoding="utf-8")

    return ecrire


def test_mots_decoupe_snake_camel_et_majuscules():
    assert identifiants.mots("_lire_fiche") == ["lire", "fiche"]
    assert identifiants.mots("TailleMax") == ["taille", "max"]
    assert identifiants.mots("MAX_LIGNES") == ["max", "lignes"]
    assert identifiants.mots("HTTPServeur") == ["http", "serveur"]


def test_lexique_reel_est_bien_forme_et_lit_les_drapeaux():
    lex = identifiants.lexique()
    assert lex["tache"] == ("task", "D")
    assert all(trad and "|" not in trad for trad, _ in lex.values())


def test_est_francais_un_mot_du_lexique_et_pas_un_terme_du_domaine():
    lex = {"lire": ("read", ""), "tache": ("task", "D")}
    assert identifiants.est_francais("lire_fichier", lex)
    assert not identifiants.est_francais("read_file", lex)
    assert not identifiants.est_francais("tache_courante", lex)  # drapeau D : toléré
    assert identifiants.est_francais("lire_tache", lex)


def test_declarations_couvrent_defs_classes_parametres_et_affectations():
    import ast
    arbre = ast.parse("X_FR = 1\nclass Cle:\n    def lire(self, chemin):\n        self.reste = chemin\n        ici = 1\n")
    noms = set(identifiants.declarations(arbre))
    assert {"X_FR", "Cle", "lire", "chemin", "reste", "ici"} <= noms


def test_dunder_et_soulignes_ne_comptent_pas():
    import ast
    noms = set(identifiants.declarations(ast.parse("__all__ = []\n_ = 1\ndef __init__(self): pass\n")))
    assert noms.isdisjoint({"__all__", "_", "__init__"})


def test_nouveau_identifiant_francais_fait_echouer_le_controle(arbre):
    arbre("m.py", "def lire_fichier(chemin):\n    return chemin\n")
    erreurs = identifiants.controles()
    assert any("lire_fichier" in e and "INV-IDENT-1" in e for e in erreurs)
    assert any("src/goldenbrain/m.py" in e for e in erreurs)


def test_identifiants_anglais_passent(arbre):
    arbre("m.py", "def read_file(path):\n    return path\n")
    assert identifiants.controles() == []


def test_dette_recensee_est_toleree_mais_pas_ce_qui_s_y_ajoute(arbre):
    arbre("m.py", "def lire_fichier(chemin):\n    return chemin\n")
    identifiants.ecrire_reference(identifiants.releve())
    assert identifiants.controles() == []
    arbre("m.py", "def lire_fichier(chemin):\n    return chemin\n\n\ndef ecrire_fichier(chemin):\n    return chemin\n")
    erreurs = identifiants.controles()
    assert len(erreurs) == 1 and "ecrire_fichier" in erreurs[0]


def test_sous_dossier_est_nomme_par_son_chemin_relatif(arbre):
    arbre("harnais/x.py", "def lire_fichier():\n    pass\n")
    assert list(identifiants.releve()) == ["harnais/x.py"]


def test_entree_perimee_est_signalee_par_reste(arbre):
    arbre("m.py", "def read_file(path):\n    return path\n")
    identifiants.ecrire_reference({"m.py": {"lire_fichier"}})
    assert identifiants.reste() == {"m.py": {"lire_fichier"}}
    assert identifiants.controles() == []


def test_ecrire_puis_lire_reference_est_stable(arbre):
    donnees = {"b.py": {"y", "x"}, "a.py": {"z"}}
    identifiants.ecrire_reference(donnees)
    assert identifiants.lire_reference() == donnees
    texte = identifiants.REFERENCE.read_text("utf-8")
    assert texte.index("a.py") < texte.index("b.py")


def test_la_liste_de_reference_livree_est_a_jour():
    """Le dépôt lui-même respecte le cliquet : aucun identifiant français nouveau dans `src/`."""
    assert identifiants.controles() == []
