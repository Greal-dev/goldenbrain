"""Renommeur d'identifiants Python par table FR→EN (palier 4b, lot 0) : plan à blanc, application, relevé.

Rôle : renommer des identifiants d'un module de `src/goldenbrain` selon une table `module | ancien | nouveau`
(`scripts/renommages/lotN.txt`, une ligne relue par un humain). Le remplacement porte sur les seuls jetons
NOM de `tokenize` : une chaîne n'est jamais modifiée (clés du frontmatter, statuts, marqueurs, clés TOML et
des dictionnaires : classe C du plan 4b) ; elle est seulement signalée pour relecture. Les expressions des
f-strings sont des jetons NOM (Python 3.12) et se renomment.
Portée : dans le module, tout jeton ; un attribut (`x.nom`) seulement si le module le déclare (méthode ou
`self.nom = …`) ; un mot-clé d'appel (`f(nom=1)`) seulement si le module déclare ce paramètre. Hors du
module (autres fichiers de `src/`, `tests/`, `scripts/`) : seuls les noms importés de ce module
(`from goldenbrain.m import nom`) et les accès `m.nom` ; le reste est signalé, jamais deviné.
Frontières : n'ajoute aucun mot au lexique, ne renomme ni fichier ni module (lots ultérieurs) ; refuse une
collision avec un nom déjà présent. Après application il retire de `identifiants_francais.txt` les noms
renommés (cliquet : la dette ne fait que rétrécir).
Invariants : INV-IDENT-1.
"""

import ast
import io
import re
import sys
import tokenize
from collections import Counter
from pathlib import Path

import identifiants

RACINE = identifiants.RACINE
RENOMMAGES = RACINE / "scripts" / "renommages"
DOSSIERS = ("src/goldenbrain", "tests", "scripts")


def lire_table(chemin: Path) -> dict[str, dict[str, str]]:
    """`module | ancien | nouveau` → {module: {ancien: nouveau}} ; `#` commente."""
    table: dict[str, dict[str, str]] = {}
    for ligne in chemin.read_text("utf-8").splitlines():
        if ligne.strip() and not ligne.startswith("#"):
            module, ancien, nouveau = (c.strip() for c in ligne.split("|"))
            if not nouveau.isidentifier():
                raise SystemExit(f"{chemin.name} : `{nouveau}` n'est pas un identifiant Python")
            table.setdefault(module, {})[ancien] = nouveau
    return table


def traduire(nom: str, lex: dict[str, tuple[str, str]]) -> str:
    """Proposition de traduction mot à mot, dans le style du nom (snake, MAJUSCULES ou CamelCase).
    Un mot du domaine toléré (drapeau D) reste tel quel ; la proposition se relit toujours."""
    tete = re.match(r"_*", nom).group()
    reste_nom = nom[len(tete):]
    if not reste_nom:
        return nom
    majuscules = reste_nom.isupper() or (reste_nom.upper() == reste_nom)
    camel = "_" not in reste_nom and not reste_nom.islower() and not majuscules
    pieces = []
    for mot in identifiants.mots(reste_nom):
        trad, drapeaux = lex.get(mot, (mot, ""))
        pieces += mot.split("_") if identifiants.DOMAINE in drapeaux else trad.replace("-", " ").split()
    if camel:
        return tete + "".join(p.capitalize() for p in pieces)
    jointure = "_".join(pieces)
    return tete + (jointure.upper() if majuscules else jointure)


def jetons(source: str) -> list[tokenize.TokenInfo]:
    return list(tokenize.generate_tokens(io.StringIO(source).readline))


def significatifs(liste: list[tokenize.TokenInfo]) -> list[int]:
    """Indices des jetons qui comptent (ni espaces, ni retours à la ligne, ni commentaires)."""
    ignores = {tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT}
    return [i for i, t in enumerate(liste) if t.type not in ignores]


def declare(arbre: ast.AST) -> tuple[set[str], set[str]]:
    """(attributs déclarés par le module, paramètres déclarés par le module)."""
    attributs, parametres = set(), set()
    for n in ast.walk(arbre):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            attributs.add(n.name)
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) \
                and isinstance(n.value, ast.Name) and n.value.id in {"self", "cls"}:
            attributs.add(n.attr)
        elif isinstance(n, ast.arg):
            parametres.add(n.arg)
    return attributs, parametres


def dans_module(source: str, table: dict[str, str]) -> tuple[list[tuple[int, int, str, str]], Counter]:
    """Remplacements (ligne, colonne, ancien, nouveau) dans le module lui-même + jetons laissés."""
    liste = jetons(source)
    sig = significatifs(liste)
    attributs, parametres = declare(ast.parse(source))
    profondeur, remplacements, laisses = 0, [], Counter()
    for rang, i in enumerate(sig):
        t = liste[i]
        if t.type == tokenize.OP and t.string in "([{":
            profondeur += 1
        elif t.type == tokenize.OP and t.string in ")]}":
            profondeur -= 1
        if t.type != tokenize.NAME or t.string not in table:
            continue
        avant = liste[sig[rang - 1]] if rang else None
        apres = liste[sig[rang + 1]] if rang + 1 < len(sig) else None
        if avant is not None and avant.string == "." and avant.type == tokenize.OP:
            conserve = t.string not in attributs
        elif profondeur and apres is not None and apres.string == "=" and avant is not None \
                and avant.string in {"(", ","}:
            conserve = t.string not in parametres  # mot-clé d'appel d'une fonction d'ailleurs
        else:
            conserve = False
        if conserve:
            laisses[t.string] += 1
        else:
            remplacements.append((t.start[0], t.start[1], t.string, table[t.string]))
    return remplacements, laisses


def liens_vers(fichier: Path, dotted: str, ancien: set[str]) -> tuple[set[str], set[str], set[str]]:
    """Dans un autre fichier : (noms importés tels quels du module, alias liés au module, chemins `a.b.m`)."""
    importes, alias, chemins = set(), set(), set()
    paquet = fichier.relative_to(RACINE).with_suffix("").parts[1:-1]  # src/goldenbrain/x/y.py → (goldenbrain, x)
    for n in ast.walk(ast.parse(fichier.read_text("utf-8"))):
        if isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                base = ".".join(list(paquet[: len(paquet) - n.level + 1]) + ([n.module] if n.module else []))
            for a in n.names:
                if base == dotted and a.name in ancien and not a.asname:
                    importes.add(a.name)
                elif f"{base}.{a.name}" == dotted:
                    alias.add(a.asname or a.name)
        elif isinstance(n, ast.Import):
            for a in n.names:
                if a.name == dotted:
                    (alias.add(a.asname) if a.asname else chemins.add(a.name))
    return importes, alias, chemins


def hors_module(fichier: Path, dotted: str, table: dict[str, str]) -> list[tuple[int, int, str, str]]:
    importes, alias, chemins = liens_vers(fichier, dotted, set(table))
    if not (importes or alias or chemins):
        return []
    liste = jetons(fichier.read_text("utf-8"))
    sig = significatifs(liste)
    sortie = []
    for rang, i in enumerate(sig):
        t = liste[i]
        if t.type != tokenize.NAME or t.string not in table:
            continue
        pre = [liste[k].string for k in sig[max(0, rang - 2 * len(dotted.split("."))): rang]]
        qualifie = (len(pre) >= 2 and pre[-1] == "." and pre[-2] in alias) or \
            ("".join(pre) == dotted + "." and bool(chemins))
        direct = t.string in importes and not (pre and pre[-1] == ".")
        if qualifie or direct:
            sortie.append((t.start[0], t.start[1], t.string, table[t.string]))
    return sortie


def appliquer_a(source: str, remplacements: list[tuple[int, int, str, str]]) -> str:
    lignes = source.splitlines(keepends=True)
    for ligne, col, ancien, nouveau in sorted(remplacements, reverse=True):
        texte = lignes[ligne - 1]
        assert texte[col: col + len(ancien)] == ancien
        lignes[ligne - 1] = texte[:col] + nouveau + texte[col + len(ancien):]
    return "".join(lignes)


def chaines_a_relire(source: str, table: dict[str, str]) -> Counter:
    """Chaînes qui contiennent un ancien nom comme mot entier (jamais modifiées)."""
    trouves = Counter()
    for t in jetons(source):
        if t.type in {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", -1)}:
            for ancien in table:
                if re.search(rf"\b{re.escape(ancien)}\b", t.string):
                    trouves[ancien] += 1
    return trouves


def collisions(source: str, table: dict[str, str]) -> list[str]:
    # Collision réelle : nom non précédé d'un point (un `os.path` n'est pas un `path` du module) ou déclaré par lui.
    jt = [t for t in jetons(source) if t.type not in {tokenize.NL, tokenize.NEWLINE, tokenize.COMMENT}]
    def etranger(i: int) -> bool:  # attribut d'un autre objet, ou mot-clé d'un appel (`sorted(key=…)`)
        suivant = jt[i + 1].string if i + 1 < len(jt) else ""
        return (i > 0 and jt[i - 1].string == ".") or (suivant == "=" and i > 0 and jt[i - 1].string in {"(", ","})

    presents = {t.string for i, t in enumerate(jt) if t.type == tokenize.NAME and not etranger(i)}
    presents |= set(identifiants.declarations(ast.parse(source)))
    return sorted(f"`{n}` existe déjà (renommage de `{a}`)" for a, n in table.items() if n in presents)


def autres_fichiers(module: str) -> list[Path]:
    propre = RACINE / "src" / "goldenbrain" / module
    return [f for d in DOSSIERS for f in sorted((RACINE / d).rglob("*.py")) if f != propre]


def traiter(table_par_module: dict[str, dict[str, str]], ecrire: bool) -> tuple[list[str], list[str]]:
    """Plan ou application : (rapport, erreurs). `ecrire` : écrit les fichiers et resserre la dette."""
    rapport, erreurs, ecritures = [], [], {}
    for module, table in sorted(table_par_module.items()):
        chemin = RACINE / "src" / "goldenbrain" / module
        source = chemin.read_text("utf-8")
        inconnus = [a for a in table if a not in identifiants.declarations(ast.parse(source))]
        erreurs += [f"{module} : `{a}` n'est pas déclaré dans ce module" for a in inconnus]
        erreurs += [f"{module} : {c}" for c in collisions(source, table)]
        remplacements, laisses = dans_module(source, table)
        ecritures[chemin] = appliquer_a(source, remplacements)
        dotted = "goldenbrain." + module.removesuffix(".py").replace("/", ".")
        ailleurs = 0
        for f in autres_fichiers(module):
            r = hors_module(f, dotted, table)
            if r:
                ailleurs += len(r)
                ecritures[f] = appliquer_a(ecritures.get(f, f.read_text("utf-8")), r)
        chaines = Counter()
        chaines += chaines_a_relire(source, table)
        rapport.append(f"{module} : {len(table)} nom(s), {len(remplacements)} jeton(s) renommé(s) dans le module, "
                       f"{ailleurs} hors module")
        rapport += [f"  à relire : `{a}` laissé {n} fois (attribut ou mot-clé d'ailleurs)" for a, n in sorted(laisses.items())]
        rapport += [f"  chaîne à relire : `{a}` dans {n} chaîne(s)" for a, n in sorted(chaines.items())]
        reste_francais = {n for n in table.values() if identifiants.est_francais(n, identifiants.lexique())}
        erreurs += [f"{module} : `{n}` reste français" for n in sorted(reste_francais)]
    if ecrire and not erreurs:
        for f, texte in ecritures.items():
            f.write_text(texte, encoding="utf-8")
        reference = identifiants.lire_reference()
        for module, table in table_par_module.items():
            reference[module] = {n for n in reference.get(module, set()) if n not in table}
        identifiants.ecrire_reference({m: n for m, n in reference.items() if n})
    return rapport, erreurs


def exposes(module: str, noms: set[str]) -> set[str]:
    """Noms français qui sortent du module : défs et classes de premier niveau, méthodes, attributs de `self`."""
    arbre = ast.parse((RACINE / "src" / "goldenbrain" / module).read_text("utf-8"))
    sortie = {n.name for n in ast.walk(arbre) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    sortie |= {n.attr for n in ast.walk(arbre) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)}
    sortie |= {t.id for n in arbre.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    return sortie & noms


def usages_externes(module: str, noms: set[str]) -> int:
    """Emplois de ces noms hors du module, par import nommé ou accès qualifié (ce que le renommeur réécrit)."""
    dotted = "goldenbrain." + module.removesuffix(".py").replace("/", ".")
    table = {n: n for n in noms}
    return sum(len(hors_module(f, dotted, table)) for f in autres_fichiers(module)
               if Path(module).stem in f.read_text("utf-8"))


def feuilles(n: int) -> list[tuple[int, int, str]]:
    """Les `n` plus gros modules sans route dont aucun nom français exposé n'est repris ailleurs :
    (identifiants français, noms exposés, module). Le renommage y reste dans un seul fichier."""
    sortie = []
    for module, noms in identifiants.releve().items():
        texte = (RACINE / "src" / "goldenbrain" / module).read_text("utf-8")
        if re.search(r"APIRouter|@router\.|@app\.|\.add_api_route", texte) or Path(module).name == "__init__.py":
            continue
        visibles = exposes(module, noms)
        if usages_externes(module, visibles) == 0:
            sortie.append((len(noms), len(visibles), module))
    return sorted(sortie, reverse=True)[:n]


def main(argv: list[str]) -> int:
    commande, args = (argv[0] if argv else "aide"), argv[1:]
    if commande == "feuilles":
        for nombre, visibles, module in feuilles(int(args[0]) if args else 10):
            print(f"{nombre:4d} ids  {visibles:3d} exposés  {module}")
        return 0
    if commande == "proposer":
        lex = identifiants.lexique()
        reference = identifiants.lire_reference()
        for module in args:
            for nom in sorted(reference.get(module, set())):
                print(f"{module} | {nom} | {traduire(nom, lex)}")
        return 0
    if commande in {"plan", "appliquer"}:
        table = lire_table(Path(args[0]))
        rapport, erreurs = traiter(table, ecrire=commande == "appliquer")
        print("\n".join(rapport))
        for e in erreurs:
            print(f"ERREUR : {e}")
        return 1 if erreurs else 0
    print("usage : renommeur.py feuilles [n] | proposer <module>… | plan <table> | appliquer <table>")
    return 2


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main(sys.argv[1:]))
