"""Identifiants du code Python : relevé par `ast`, détection du français, garde de la porte (palier 4b).

Rôle : recenser les identifiants déclarés dans `src/goldenbrain` (def, class, paramètres, variables,
attributs de `self`, alias d'import), reconnaître ceux qui portent un mot français, et comparer ce relevé
à la liste de référence `scripts/identifiants_francais.txt` : la porte laisse passer la dette recensée,
refuse tout identifiant français nouveau (cliquet : la liste ne fait que rétrécir, `renommeur.py` la
met à jour). Aucune dépendance : bibliothèque standard seule.
Frontières : lit le code, n'écrit que la liste de référence (commande `ecrire`) ; ne touche jamais une
chaîne (clés du frontmatter, statuts, marqueurs : classe C du plan 4b, jamais renommés).
Invariants : INV-IDENT-1 (identifiants en anglais, dette recensée, cliquet).
Le lexique est une donnée versionnée (`scripts/lexique_identifiants.txt`), pas un dictionnaire du poste :
la porte donne le même verdict sur tous les postes.
"""

import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
PAQUET = "src/goldenbrain"
LEXIQUE = RACINE / "scripts" / "lexique_identifiants.txt"
REFERENCE = RACINE / "scripts" / "identifiants_francais.txt"
FRONTIERE_MAJUSCULE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
DOMAINE, HOMOGRAPHE = "D", "H"


def mots(identifiant: str) -> list[str]:
    """Mots d'un identifiant en minuscules : `lireTache_v2` → `lire`, `tache`, `v2`."""
    return [m.lower() for part in identifiant.split("_") for m in FRONTIERE_MAJUSCULE.split(part) if m]


def lexique(chemin: Path | None = None) -> dict[str, tuple[str, str]]:
    """`mot | traduction | drapeaux` → {mot: (traduction, drapeaux)}. `D` : terme du domaine toléré
    (décision b du plan 4b) ; `H` : homographe, la traduction se relit à chaque emploi."""
    donnees = {}
    for ligne in (chemin or LEXIQUE).read_text("utf-8").splitlines():
        if ligne.strip() and not ligne.startswith("#"):
            champs = [c.strip() for c in ligne.split("|")]
            donnees[champs[0]] = (champs[1], champs[2] if len(champs) > 2 else "")
    return donnees


def est_francais(identifiant: str, lex: dict[str, tuple[str, str]]) -> bool:
    """Vrai si un mot de l'identifiant est du lexique français et n'est pas un terme du domaine toléré."""
    return any(m in lex and DOMAINE not in lex[m][1] for m in mots(identifiant))


def declarations(arbre: ast.AST) -> dict[str, list[int]]:
    """Identifiants déclarés par un module → lignes de déclaration (dunder et `_` exclus)."""
    trouves = defaultdict(list)

    def noter(nom: str, ligne: int) -> None:
        if nom and not (nom.startswith("__") and nom.endswith("__")) and nom.strip("_"):
            trouves[nom].append(ligne)

    for n in ast.walk(arbre):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            noter(n.name, n.lineno)
        elif isinstance(n, ast.arg):
            noter(n.arg, n.lineno)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            noter(n.id, n.lineno)
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) \
                and isinstance(n.value, ast.Name) and n.value.id in {"self", "cls"}:
            noter(n.attr, n.lineno)
        elif isinstance(n, ast.alias) and n.asname:
            noter(n.asname, getattr(n, "lineno", 0))
        elif isinstance(n, ast.ExceptHandler) and n.name:
            noter(n.name, n.lineno)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for nom in n.names:
                noter(nom, n.lineno)
    return trouves


def fichiers(racine: Path | None = None) -> list[Path]:
    racine = racine or RACINE
    return sorted((racine / PAQUET).rglob("*.py"))


def releve(racine: Path | None = None, lex: dict[str, tuple[str, str]] | None = None) -> dict[str, set[str]]:
    """Identifiants français par module (chemin relatif au paquet : `harnais/claude.py`)."""
    racine = racine or RACINE
    lex = lexique() if lex is None else lex
    sortie = {}
    for f in fichiers(racine):
        arbre = ast.parse(f.read_text("utf-8"))
        francais = {nom for nom in declarations(arbre) if est_francais(nom, lex)}
        if francais:
            sortie[f.relative_to(racine / PAQUET).as_posix()] = francais
    return sortie


def lire_reference(chemin: Path | None = None) -> dict[str, set[str]]:
    chemin = chemin or REFERENCE
    sortie = defaultdict(set)
    if chemin.is_file():
        for ligne in chemin.read_text("utf-8").splitlines():
            if ligne.strip() and not ligne.startswith("#") and "\t" in ligne:
                module, nom = ligne.split("\t", 1)
                sortie[module].add(nom.strip())
    return sortie


def ecrire_reference(donnees: dict[str, set[str]], chemin: Path | None = None) -> None:
    chemin = chemin or REFERENCE
    corps = [f"{m}\t{nom}" for m in sorted(donnees) for nom in sorted(donnees[m])]
    entete = ["# Dette d'identifiants français recensée (INV-IDENT-1) : module<TAB>identifiant.",
              "# Cliquet : la porte refuse tout identifiant français absent de cette liste ; elle ne fait que rétrécir.",
              "# Mise à jour : `python scripts/renommeur.py appliquer …` (rename) ou `python scripts/identifiants.py ecrire`."]
    chemin.write_text("\n".join(entete + corps) + "\n", encoding="utf-8")


def controles(racine: Path | None = None) -> list[str]:
    """INV-IDENT-1 : un identifiant français nouveau (hors liste de référence) fait échouer la porte."""
    lex, ref = lexique(), lire_reference()
    erreurs = []
    for module, noms in sorted(releve(racine, lex).items()):
        for nom in sorted(noms - ref.get(module, set())):
            mots_fr = ", ".join(f"{m}→{lex[m][0]}" for m in mots(nom) if m in lex and DOMAINE not in lex[m][1])
            erreurs.append(f"{PAQUET}/{module} : identifiant français nouveau `{nom}` ({mots_fr}) : "
                           "le nommer en anglais (INV-IDENT-1)")
    return erreurs


def reste(racine: Path | None = None) -> dict[str, set[str]]:
    """Entrées de la liste de référence qui ne sont plus des identifiants français (à retirer)."""
    actuel = releve(racine)
    return {m: noms - actuel.get(m, set()) for m, noms in lire_reference().items() if noms - actuel.get(m, set())}


def main(argv: list[str]) -> int:
    commande = argv[0] if argv else "controle"
    if commande == "ecrire":
        ecrire_reference(releve())
        print(f"{sum(len(v) for v in releve().values())} identifiants français recensés dans {REFERENCE.name}")
        return 0
    if commande == "controle":
        for e in controles():
            print(f"CONTRÔLE : {e}")
        for m, noms in sorted(reste().items()):
            print(f"AVERTISSEMENT : {m} : {len(noms)} entrée(s) périmée(s) de la liste (`ecrire` la resserre)")
        return 1 if controles() else 0
    print(f"commande inconnue : {commande} (controle | ecrire)")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
