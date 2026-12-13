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
    source = "def f(texte, n=0):\n    f(texte=texte, n=1)\n    return g(texte=texte, cle=1)\n"
    sortie, laisses = remplace(source, {"texte": "text", "cle": "key"})
    assert "def f(text, n=0)" in sortie and "f(text=text, n=1)" in sortie
    assert "g(texte=text, cle=1)" in sortie
    assert laisses == {"texte": 1, "cle": 1}


def test_mot_cle_d_une_methode_heritee_ou_importee_garde_l_etiquette_de_sa_signature():
    """`soumettre` vient d'une autre classe : renommer `sauts=` chez l'appelant seul donne un TypeError."""
    source = ("from .x import envoyer\n\n\n@dataclass\nclass Saut:\n    sauts: int = 0\n\n\nclass M:\n"
              "    def relayer(self, cible, sauts=0):\n        self.soumettre(cible, sauts=sauts)\n"
              "        envoyer(é := cible, sauts=sauts)\n        self.relayer(cible, sauts=sauts)\n"
              "        return Saut(sauts=sauts)\n")
    sortie, laisses = remplace(source, {"sauts": "hops"})
    assert "def relayer(self, cible, hops=0)" in sortie and "    hops: int = 0" in sortie
    assert "self.soumettre(cible, sauts=hops)" in sortie and "envoyer(é := cible, sauts=hops)" in sortie
    assert "self.relayer(cible, hops=hops)" in sortie and "Saut(hops=hops)" in sortie
    assert laisses == {"sauts": 2}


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


INDEX = (
    "from dataclasses import dataclass\n\nfrom .notes import resoudre\n\n\n"
    "@dataclass\nclass Entree:\n    titre: str\n    texte: str = ''\n\n\n"
    "class Index:\n    def __init__(self, racine):\n        self.racine = racine\n\n"
    "    def resoudre(self, lien, depuis=''):\n        return resoudre(lien, depuis)\n\n"
    "    def entrees(self):\n        return [Entree(titre='a', texte='b')]\n\n\n"
    "def lister(index, limite=3):\n    return [e.titre for e in index.entrees()][:limite]\n"
)
TABLE_INDEX = {"resoudre": "resolve", "titre": "title", "racine": "root", "depuis": "since", "limite": "limit",
               "entrees": "entries", "lister": "list_all"}


def ecrire_module(pkg: Path, nom: str, source: str) -> Path:
    (pkg / nom).write_text(source, encoding="utf-8")
    return pkg / nom


def ecrire_table(racine: Path, *lignes: str) -> Path:
    t = racine / "t.txt"
    t.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return t


def test_directive_de_recepteurs_est_lue_a_part_de_la_table(tmp_path):
    t = ecrire_table(tmp_path, "m.py | a | b", "m.py | @src/goldenbrain/x.py | index, self.index")
    assert renommeur.lire_table(t) == {"m.py": {"a": "b"}}
    assert renommeur.read_receivers(t) == {"m.py": {"src/goldenbrain/x.py": {"index", "self.index"}}}


def test_champ_de_dataclass_et_ses_lectures_suivent():
    sortie, _ = remplace(INDEX, {"titre": "title"})
    assert "    title: str\n" in sortie and "Entree(title='a', texte='b')" in sortie and "e.title for e" in sortie


def test_homonyme_importe_reste_intact_quand_la_methode_de_meme_nom_est_renommee():
    sortie, laisses = remplace(INDEX, {"resoudre": "resolve"})
    assert "from .notes import resoudre" in sortie and "return resoudre(lien, depuis)" in sortie
    assert "def resolve(self, lien" in sortie
    assert laisses == {"resoudre": 2}


def test_acces_par_instance_ne_suit_que_les_porteurs_declares(depot):
    """Colonnes en caractères : l'accent qui précède l'accès ne décale pas le remplacement."""
    _, pkg = depot
    ecrire_module(pkg, "index.py", INDEX)
    usage = ecrire_module(pkg, "usage.py", "def f(index, vault):\n"
                          "    return 'été', index.resoudre('x', depuis='y'), vault.resoudre('x', depuis='y'), index.racine\n")
    receivers = {"index.py": {"src/goldenbrain/usage.py": {"index"}}}
    _, erreurs = renommeur.traiter({"index.py": TABLE_INDEX}, True, receivers)
    assert erreurs == []
    assert "'été', index.resolve('x', since='y'), vault.resoudre('x', depuis='y'), index.root" in usage.read_text("utf-8")


def test_directive_sans_effet_bloque_l_application(depot):
    _, pkg = depot
    avant = ecrire_module(pkg, "index.py", INDEX).read_text("utf-8")
    ecrire_module(pkg, "usage.py", "x = 1\n")
    for cible in ("src/goldenbrain/usage.py", "src/goldenbrain/absent.py"):
        _, erreurs = renommeur.traiter({"index.py": TABLE_INDEX}, True, {"index.py": {cible: {"index"}}})
        assert erreurs == [f"index.py : directive `@{cible}` sans effet"]
    assert (pkg / "index.py").read_text("utf-8") == avant


def test_mot_cle_d_un_appel_venu_d_un_autre_fichier_suit_le_parametre(depot):
    """`lister` garde son nom ici : seul son paramètre change, et l'appelant doit suivre."""
    _, pkg = depot
    ecrire_module(pkg, "index.py", INDEX)
    nomme = ecrire_module(pkg, "nomme.py", "from .index import lister\n\nlister([], limite=2)\nsorted([], limite=2)\n")
    qualifie = ecrire_module(pkg, "qualifie.py", "from . import index\n\nindex.lister([], limite=2)\n")
    _, erreurs = renommeur.traiter({"index.py": {"limite": "limit"}}, True)
    assert erreurs == []
    assert "lister([], limit=2)\nsorted([], limite=2)" in nomme.read_text("utf-8")
    assert "index.lister([], limit=2)" in qualifie.read_text("utf-8")


def test_import_avec_alias_change_le_nom_importe_et_garde_l_alias(depot):
    _, pkg = depot
    f = ecrire_module(pkg, "alias.py", "from .m import TAILLE, lire_fichier as lf\n\nlf(TAILLE)\n")
    _, erreurs = renommeur.traiter({"m.py": {"lire_fichier": "read_file"}}, True)
    assert erreurs == []
    assert f.read_text("utf-8") == "from .m import TAILLE, read_file as lf\n\nlf(TAILLE)\n"


def test_deux_modules_d_un_lot_dans_le_meme_fichier_ne_se_decalent_pas(depot):
    """Un seul passage d'écriture par fichier, module du lot importeur d'un autre compris."""
    _, pkg = depot
    ecrire_module(pkg, "index.py", INDEX)
    lot = ecrire_module(pkg, "lot.py", "from .m import lire_fichier\n\n\ndef ouvrir(chemin):\n"
                        "    return lire_fichier(chemin), lire_fichier(chemin)\n")
    commun = ecrire_module(pkg, "commun.py", "from .index import lister\nfrom .m import lire_fichier\n\n"
                           "x = lire_fichier('a'), lister([], limite=1), lire_fichier('b')\n")
    table = {"m.py": {"lire_fichier": "read_file"}, "index.py": {"lister": "list_all", "limite": "limit"},
             "lot.py": {"ouvrir": "open_it", "chemin": "path"}}
    _, erreurs = renommeur.traiter(table, True)
    assert erreurs == []
    assert "x = read_file('a'), list_all([], limit=1), read_file('b')" in commun.read_text("utf-8")
    assert lot.read_text("utf-8") == ("from .m import read_file\n\n\ndef open_it(path):\n"
                                      "    return read_file(path), read_file(path)\n")


def test_porteurs_non_declares_sont_signales_pour_relecture(depot):
    _, pkg = depot
    ecrire_module(pkg, "index.py", INDEX)
    ecrire_module(pkg, "usage.py", "def f(index, vault):\n    index.entrees()\n    vault.entrees()\n")
    trouves = renommeur.undeclared_receivers("index.py", TABLE_INDEX, {"src/goldenbrain/usage.py": {"index"}})
    assert dict(trouves) == {("src/goldenbrain/usage.py", "vault", "entrees"): 1}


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
