"""Renommeur d'identifiants (INV-IDENT-1) : jetons contre chaînes, portée, collisions, application, dette.

Faux dépôts temporaires (`tmp_path`) ; le vrai `src/` n'est jamais écrit.
"""

import ast
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import identifiants  # noqa: E402
import renommeur  # noqa: E402

LEX = {"lire": ("read", ""), "fichier": ("file", ""), "tache": ("task", "D"), "nombre": ("number", ""),
       "taille": ("size", ""), "max": ("max", "")}


def remplace(source: str, table: dict[str, str]) -> tuple[str, dict]:
    remplacements, laisses = renommeur.dans_module(source, table)
    return renommeur.appliquer_a(source, remplacements), dict(laisses)


def test_traduire_garde_le_style_et_le_terme_du_domaine():
    assert renommeur.traduire("_lire_fichier", LEX) == "_read_file"
    assert renommeur.traduire("TAILLE_MAX", LEX) == "SIZE_MAX"
    assert renommeur.traduire("LireFichier", LEX) == "ReadFile"
    assert renommeur.traduire("lire_tache", LEX) == "read_tache"  # domaine toléré : conservé tel quel


def test_table_refuse_un_nouveau_nom_qui_n_est_pas_un_identifiant(tmp_path):
    t = tmp_path / "t.txt"
    t.write_text("# commentaire\nm.py | a | 1x\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        renommeur.lire_table(t)
    t.write_text("# commentaire\n\nm.py | a | b\n", encoding="utf-8")
    assert renommeur.lire_table(t) == {"m.py": {"a": "b"}}


def test_les_chaines_ne_sont_jamais_modifiees_et_sont_signalees():
    source = 'def f(statut):\n    d = {"statut": statut}\n    return f"{statut}-statut"\n'
    sortie, _ = remplace(source, {"statut": "status"})
    assert 'd = {"statut": status}' in sortie        # clé de dictionnaire : classe C, intacte
    assert 'f"{status}-statut"' in sortie            # expression de f-string : jeton NOM, renommée
    assert renommeur.chaines_a_relire(source, {"statut": "status"})["statut"] == 2


def test_commentaires_ne_sont_pas_touches():
    sortie, _ = remplace("x = 1  # lire x\nlire = x\n", {"lire": "read"})
    assert "# lire x" in sortie and "read = x" in sortie


def test_attribut_etranger_est_laisse_mais_l_attribut_declare_est_renomme():
    source = (
        "class C:\n    def __init__(self):\n        self.cible = 1\n\n    def f(self, autre):\n"
        "        return self.cible + autre.cible + autre.nom\n"
    )
    sortie, laisses = remplace(source, {"cible": "target", "nom": "name"})
    assert "self.target + autre.target" in sortie    # `cible` est déclaré par le module : tout accès suit
    assert "autre.nom" in sortie                      # `nom` n'est pas déclaré ici : attribut d'ailleurs
    assert laisses == {"nom": 1}


def test_mot_cle_d_un_appel_etranger_est_laisse_mais_pas_celui_d_un_parametre_declare():
    source = "def f(texte):\n    return g(texte=texte, cle=1)\n"
    sortie, laisses = remplace(source, {"texte": "text", "cle": "key"})
    assert "def f(text)" in sortie and "g(text=text, cle=1)" in sortie
    assert laisses == {"cle": 1}


def test_collision_avec_un_nom_du_module_est_refusee_pas_avec_un_attribut_etranger():
    source = "import os\n\n\ndef f(chemin, path):\n    return os.path.join(chemin, sorted(key=len))\n"
    msgs = renommeur.collisions(source, {"chemin": "path"})
    assert msgs and "`path` existe déjà" in msgs[0]
    assert renommeur.collisions("import os\n\n\ndef f(chemin):\n    return os.path.join(chemin)\n", {"chemin": "path"}) == []
    assert renommeur.collisions("def f(cle):\n    return sorted([], key=len)\n", {"cle": "key"}) == []


@pytest.fixture
def depot(tmp_path, monkeypatch):
    """Faux dépôt : module cible, importeurs, test et dette de référence ; renvoie (racine, chemins)."""
    pkg = tmp_path / "src" / "goldenbrain"
    (pkg / "sous").mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    (tmp_path / "scripts").mkdir()
    ecrits = {
        "m.py": 'def lire_fichier(chemin):\n    """Lit `lire_fichier`."""\n    return {"chemin": chemin}\n\n\nTAILLE = 3\n',
        "a.py": "from goldenbrain.m import lire_fichier\n\nlire_fichier('x')\n",
        "b.py": "from goldenbrain import m\n\nm.lire_fichier('x')\nm.TAILLE\n",
        "sous/c.py": "from .. import m as mod\n\nmod.lire_fichier('x')\n",
        "d.py": "import goldenbrain.m\n\ngoldenbrain.m.lire_fichier('x')\n",
        "autre.py": "def lire_fichier():\n    pass\n\n\nlire_fichier()\n",   # même nom, autre module : intact
    }
    for nom, source in ecrits.items():
        (pkg / nom).write_text(source, encoding="utf-8")
    (tmp_path / "tests" / "test_m.py").write_text(
        "from goldenbrain.m import lire_fichier\n\n\ndef test_x():\n    assert lire_fichier(1)\n", encoding="utf-8")
    monkeypatch.setattr(renommeur, "RACINE", tmp_path)
    monkeypatch.setattr(identifiants, "RACINE", tmp_path)
    monkeypatch.setattr(identifiants, "REFERENCE", tmp_path / "ref.txt")
    identifiants.ecrire_reference({"m.py": {"lire_fichier"}, "autre.py": {"lire_fichier"}})
    return tmp_path, pkg


def test_plan_a_blanc_n_ecrit_rien(depot):
    racine, pkg = depot
    avant = (pkg / "m.py").read_text("utf-8")
    rapport, erreurs = renommeur.traiter({"m.py": {"lire_fichier": "read_file"}}, ecrire=False)
    assert erreurs == [] and (pkg / "m.py").read_text("utf-8") == avant
    assert "hors module" in rapport[0]


def test_application_suit_les_importeurs_et_resserre_la_dette(depot):
    racine, pkg = depot
    rapport, erreurs = renommeur.traiter({"m.py": {"lire_fichier": "read_file"}}, ecrire=True)
    assert erreurs == []
    assert "def read_file(chemin)" in (pkg / "m.py").read_text("utf-8")
    assert '"""Lit `lire_fichier`."""' in (pkg / "m.py").read_text("utf-8")   # chaîne : intacte
    assert "read_file('x')" in (pkg / "a.py").read_text("utf-8")
    assert "from goldenbrain.m import read_file" in (pkg / "a.py").read_text("utf-8")
    assert "m.read_file('x')" in (pkg / "b.py").read_text("utf-8")
    assert "mod.read_file('x')" in (pkg / "sous" / "c.py").read_text("utf-8")
    assert "goldenbrain.m.read_file('x')" in (pkg / "d.py").read_text("utf-8")
    assert "import read_file" in (racine / "tests" / "test_m.py").read_text("utf-8")
    assert "lire_fichier" in (pkg / "autre.py").read_text("utf-8")          # un autre module n'est pas touché
    assert identifiants.lire_reference() == {"autre.py": {"lire_fichier"}}   # cliquet : seule la dette de `m` baisse


def test_nom_non_declare_collision_et_nom_encore_francais_bloquent_toute_ecriture(depot):
    racine, pkg = depot
    avant = (pkg / "m.py").read_text("utf-8")
    _, erreurs = renommeur.traiter({"m.py": {"inconnu": "unknown"}}, ecrire=True)
    assert any("n'est pas déclaré" in e for e in erreurs)
    _, erreurs = renommeur.traiter({"m.py": {"lire_fichier": "TAILLE"}}, ecrire=True)
    assert any("existe déjà" in e for e in erreurs)
    _, erreurs = renommeur.traiter({"m.py": {"lire_fichier": "lire_tout"}}, ecrire=True)
    assert any("reste français" in e for e in erreurs)
    assert (pkg / "m.py").read_text("utf-8") == avant
    assert identifiants.lire_reference()["m.py"] == {"lire_fichier"}


def test_le_renommage_preserve_la_syntaxe_de_tous_les_fichiers(depot):
    racine, pkg = depot
    renommeur.traiter({"m.py": {"lire_fichier": "read_file"}}, ecrire=True)
    for f in [*pkg.rglob("*.py"), *(racine / "tests").rglob("*.py")]:
        ast.parse(f.read_text("utf-8"))


def test_table_du_lot_1_est_coherente_avec_le_depot():
    """Chaque ancien nom est encore déclaré par son module (lot 1 à appliquer) ou déjà remplacé (appliqué)."""
    table = renommeur.lire_table(Path(renommeur.RENOMMAGES / "lot1.txt"))
    assert table, "table du lot 1 vide"
    lex = identifiants.lexique()
    for module, noms in table.items():
        declares = set(identifiants.declarations(ast.parse((renommeur.RACINE / "src/goldenbrain" / module).read_text("utf-8"))))
        for ancien, nouveau in noms.items():
            assert ancien in declares or nouveau in declares, f"{module} : ni `{ancien}` ni `{nouveau}`"
            assert not identifiants.est_francais(nouveau, lex), f"{module} : `{nouveau}` reste français"
        assert len(set(noms.values())) == len(noms), f"{module} : deux anciens noms vers le même nouveau"


def test_les_constantes_de_format_restent_en_francais():
    """Classe C du plan 4b : clés du frontmatter, marqueurs et statuts ne sont pas des identifiants à renommer."""
    from goldenbrain import fiches
    assert "statut" in fiches.CLES_GEREES and "projet" in fiches.CLES_GEREES
