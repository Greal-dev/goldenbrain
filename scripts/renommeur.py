"""Renommeur d'identifiants Python par table FR→EN (palier 4b, lot 0) : plan à blanc, application, relevé.

Rôle : renommer des identifiants d'un module de `src/goldenbrain` selon une table `module | ancien | nouveau`
(`scripts/renommages/lotN.txt`, une ligne relue par un humain). Le remplacement porte sur les seuls jetons
NOM de `tokenize` : une chaîne n'est jamais modifiée (clés du frontmatter, statuts, marqueurs, clés TOML et
des dictionnaires : classe C du plan 4b) ; elle est seulement signalée pour relecture. Les expressions des
f-strings sont des jetons NOM (Python 3.12) et se renomment.
Portée : dans le module, tout jeton ; un attribut (`x.nom`) seulement si le module le déclare (méthode,
champ de classe ou `self.nom = …`) ; un mot-clé d'appel (`f(nom=1)`) seulement si la fonction
appelée est du module et porte ce paramètre ; un nom importé d'ailleurs est laissé. Hors du module (autres fichiers de `src/`, `tests/`,
`scripts/`) : les noms importés de ce module (`from goldenbrain.m import nom`), les accès `m.nom` et les
mots-clés de leurs appels. Un accès par instance (`index.nom`) ne se devine pas : la table déclare le
récepteur par une directive `module | @src/goldenbrain/x.py | index, self.index` ; la commande
`recepteurs <table>` liste les accès de même nom qui n'ont pas de directive.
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
            if ancien.startswith("@"):  # directive de récepteurs : lue par `read_receivers`
                continue
            if not nouveau.isidentifier():
                raise SystemExit(f"{chemin.name} : `{nouveau}` n'est pas un identifiant Python")
            table.setdefault(module, {})[ancien] = nouveau
    return table


def read_receivers(table_path: Path) -> dict[str, dict[str, set[str]]]:
    """`module | @fichier | a, self.b` → {module: {fichier: {expressions qui portent une instance du module}}}."""
    receivers: dict[str, dict[str, set[str]]] = {}
    for line in table_path.read_text("utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            module, target, names = (c.strip() for c in line.split("|"))
            if target.startswith("@"):
                receivers.setdefault(module, {}).setdefault(target[1:], set()).update(
                    n.strip() for n in names.split(",") if n.strip())
    return receivers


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


def class_fields(node: ast.ClassDef) -> tuple[set[str], set[str]]:
    """Noms posés dans le corps d'une classe : (champs annotés, simples affectations)."""
    fields = {s.target.id for s in node.body if isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)}
    constants = {t.id for s in node.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}
    return fields, constants


def imported_names(tree: ast.AST) -> set[str]:
    """Noms liés par un import : ils appartiennent à un autre module, même s'ils figurent dans la table."""
    return {(a.asname or a.name).split(".")[0] for n in ast.walk(tree)
            if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}


def declare(arbre: ast.AST) -> tuple[set[str], set[str]]:
    """(attributs déclarés par le module, paramètres déclarés par le module)."""
    attributs, parametres = set(), set()
    for n in ast.walk(arbre):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            attributs.add(n.name)
            if isinstance(n, ast.ClassDef):  # champs du corps de classe : attributs et, en dataclass, paramètres
                fields, constants = class_fields(n)
                attributs |= fields | constants
                parametres |= fields
        elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) \
                and isinstance(n.value, ast.Name) and n.value.id in {"self", "cls"}:
            attributs.add(n.attr)
        elif isinstance(n, ast.arg):
            parametres.add(n.arg)
    return attributs, parametres


def signatures(tree: ast.AST) -> dict[str, set[str]]:
    """{fonction ou classe du module: ses paramètres} ; `cls` : ceux de toutes les classes du module."""
    found: dict[str, set[str]] = {"cls": set()}
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.setdefault(n.name, set()).update(a.arg for a in ast.walk(n.args) if isinstance(a, ast.arg))
        elif isinstance(n, ast.ClassDef):
            own = class_fields(n)[0] | {a.arg for f in n.body if isinstance(f, ast.FunctionDef) and f.name == "__init__"
                                        for a in ast.walk(f.args) if isinstance(a, ast.arg)}
            found.setdefault(n.name, set()).update(own)
            found["cls"] |= own
    return found


def foreign_keywords(tree: ast.AST, lines: list[str], foreign: set[str]) -> set[tuple[int, int]]:
    """Places des mots-clés passés à une fonction d'ailleurs : `self.soumettre(x, sauts=sauts)` garde l'étiquette
    que porte la signature appelée, même si le module a un paramètre du même nom."""
    known, places = signatures(tree), set()
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        if isinstance(call.func, ast.Attribute):
            owner = ast.unparse(call.func.value)
            name = "" if owner in foreign or owner == "super()" else call.func.attr
        else:
            name = call.func.id if isinstance(call.func, ast.Name) and call.func.id not in foreign else ""
        places |= {(k.lineno, char_column(lines, k.lineno, k.col_offset)) for k in call.keywords
                   if k.arg and k.arg not in known.get(name, set())}
    return places


def dans_module(source: str, table: dict[str, str]) -> tuple[list[tuple[int, int, str, str]], Counter]:
    """Remplacements (ligne, colonne, ancien, nouveau) dans le module lui-même + jetons laissés."""
    liste = jetons(source)
    sig = significatifs(liste)
    arbre = ast.parse(source)
    attributs, parametres = declare(arbre)
    foreign = imported_names(arbre)
    labels = foreign_keywords(arbre, source.splitlines(), foreign)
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
            owner = liste[sig[rang - 2]].string if rang > 1 else ""
            chained = rang > 2 and liste[sig[rang - 3]].string == "."
            conserve = t.string not in attributs or (owner in foreign and not chained)  # `notes.nom` : d'ailleurs
        elif profondeur and apres is not None and apres.string == "=" and avant is not None \
                and avant.string in {"(", ","}:
            conserve = t.string not in parametres or t.start in labels  # mot-clé d'une fonction d'ailleurs
        elif t.string in foreign:  # homonyme importé : seule une définition (méthode de même nom) est au module
            conserve = avant is None or avant.string not in {"def", "class"}
        else:
            conserve = False
        if conserve:
            laisses[t.string] += 1
        else:
            remplacements.append((t.start[0], t.start[1], t.string, table[t.string]))
    return remplacements, laisses


def import_base(fichier: Path, node: ast.ImportFrom) -> str:
    """Module visé par un `from … import`, import relatif résolu : `from ..m` → `goldenbrain.m`."""
    base = node.module or ""
    if not node.level:
        return base
    paquet = fichier.relative_to(RACINE).with_suffix("").parts[1:-1]  # src/goldenbrain/x/y.py → (goldenbrain, x)
    return ".".join([*paquet[: len(paquet) - node.level + 1], *([base] if base else [])])


def liens_vers(fichier: Path, dotted: str, ancien: set[str]) -> tuple[set[str], set[str], set[str]]:
    """Dans un autre fichier : (noms importés tels quels du module, alias liés au module, chemins `a.b.m`)."""
    importes, alias, chemins = set(), set(), set()
    for n in ast.walk(ast.parse(fichier.read_text("utf-8"))):
        if isinstance(n, ast.ImportFrom):
            base = import_base(fichier, n)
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


def char_column(lines: list[str], line: int, offset: int) -> int:
    """`ast` compte en octets UTF-8, `tokenize` et les chaînes en caractères."""
    return len(lines[line - 1].encode("utf-8")[:offset].decode("utf-8"))


def renamed_keywords(calls: list[ast.Call], lines: list[str], table: dict[str, str],
                     params: set[str]) -> set[tuple[int, int, str, str]]:
    return {(k.lineno, char_column(lines, k.lineno, k.col_offset), k.arg, table[k.arg])
            for c in calls for k in c.keywords if k.arg in table and k.arg in params}


def module_calls(tree: ast.AST, fichier: Path, dotted: str) -> list[ast.Call]:
    """Appels, dans un autre fichier, d'une fonction ou d'une classe de ce module (renommée ou non)."""
    every = {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    direct, alias, paths = liens_vers(fichier, dotted, every)
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and (
        (isinstance(n.func, ast.Name) and n.func.id in direct)
        or (isinstance(n.func, ast.Attribute) and ast.unparse(n.func.value) in alias | paths))]


def through_receivers(source: str, names: set[str], table: dict[str, str], members: set[str],
                      params: set[str]) -> set[tuple[int, int, str, str]]:
    """Accès aux membres du module par une instance dont la table déclare le nom (`index.nom`, `self.index.nom`)."""
    tree, lines = ast.parse(source), source.splitlines()
    held = [n for n in ast.walk(tree) if isinstance(n, ast.Attribute) and ast.unparse(n.value) in names]
    found = {(n.end_lineno, char_column(lines, n.end_lineno, n.end_col_offset) - len(n.attr), n.attr, table[n.attr])
             for n in held if n.attr in table and n.attr in members}
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and n.func in held]
    return found | renamed_keywords(calls, lines, table, params)


def renamed_aliases(tree: ast.AST, fichier: Path, dotted: str, table: dict[str, str],
                    lines: list[str]) -> set[tuple[int, int, str, str]]:
    """`from m import ancien as x` : seul le nom importé change, l'alias reste."""
    found = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and import_base(fichier, n) == dotted:
            found |= {(a.lineno, char_column(lines, a.lineno, a.col_offset), a.name, table[a.name])
                      for a in n.names if a.asname and a.name in table}
    return found


def hors_module(fichier: Path, dotted: str, table: dict[str, str],
                params: set[str] = frozenset()) -> list[tuple[int, int, str, str]]:
    """Renommages dans un autre fichier ; `params` : paramètres déclarés par le module (mots-clés des appels)."""
    source = fichier.read_text("utf-8")
    if dotted.split(".")[-1] not in source:
        return []
    tree, lines = ast.parse(source), source.splitlines()
    externals = renamed_keywords(module_calls(tree, fichier, dotted), lines, table, params) \
        | renamed_aliases(tree, fichier, dotted, table, lines)
    importes, alias, chemins = liens_vers(fichier, dotted, set(table))
    if not (importes or alias or chemins):
        return sorted(externals)
    liste = jetons(source)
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
    return sorted(externals | set(sortie))


def undeclared_receivers(module: str, table: dict[str, str], declared: dict[str, set[str]]) -> Counter:
    """(fichier, récepteur, membre) : accès au nom d'une méthode renommée, sans directive. Homonymes compris :
    la liste se relit, elle ne s'applique pas."""
    tree = ast.parse((RACINE / "src" / "goldenbrain" / module).read_text("utf-8"))
    methods = {f.name for c in ast.walk(tree) if isinstance(c, ast.ClassDef) for f in c.body
               if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))} & set(table)
    found = Counter()
    for f in autres_fichiers(module) if methods else []:
        relative = f.relative_to(RACINE).as_posix()
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Attribute) and n.attr in methods:
                owner = ast.unparse(n.value)
                if owner not in declared.get(relative, set()):
                    found[(relative, owner, n.attr)] += 1
    return found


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


def external_replacements(module: str, source: str, table: dict[str, str],
                          receivers: dict[str, set[str]]) -> tuple[dict[Path, set], list[str]]:
    """Renommages dus à ce module dans les autres fichiers, et directives de récepteurs sans effet."""
    members, params = declare(ast.parse(source))
    dotted = "goldenbrain." + module.removesuffix(".py").replace("/", ".")
    found = {f: set(r) for f in autres_fichiers(module) if (r := hors_module(f, dotted, table, params))}
    useless = []
    for relative, names in sorted(receivers.items()):
        f = RACINE / relative
        held = through_receivers(f.read_text("utf-8"), names, table, members, params) if f.is_file() else set()
        if not held:
            useless.append(f"{module} : directive `@{relative}` sans effet")
        found.setdefault(f, set()).update(held)
    return {f: r for f, r in found.items() if r}, useless


def traiter(table_par_module: dict[str, dict[str, str]], ecrire: bool,
            receivers: dict[str, dict[str, set[str]]] | None = None) -> tuple[list[str], list[str]]:
    """Plan ou application : (rapport, erreurs). `ecrire` : écrit les fichiers et resserre la dette."""
    rapport, erreurs = [], []
    # Par fichier, positions lues sur le disque, appliquées une seule fois : deux modules d'un lot peuvent
    # toucher le même fichier, et un module du lot être aussi l'importeur d'un autre.
    pending: dict[Path, set[tuple[int, int, str, str]]] = {}
    lex = identifiants.lexique()
    for module, table in sorted(table_par_module.items()):
        chemin = RACINE / "src" / "goldenbrain" / module
        source = chemin.read_text("utf-8")
        inconnus = [a for a in table if a not in identifiants.declarations(ast.parse(source))]
        erreurs += [f"{module} : `{a}` n'est pas déclaré dans ce module" for a in inconnus]
        erreurs += [f"{module} : {c}" for c in collisions(source, table)]
        remplacements, laisses = dans_module(source, table)
        pending.setdefault(chemin, set()).update(remplacements)
        others, useless = external_replacements(module, source, table, (receivers or {}).get(module, {}))
        erreurs += useless
        for f, r in others.items():
            pending.setdefault(f, set()).update(r)
        rapport.append(f"{module} : {len(table)} nom(s), {len(remplacements)} jeton(s) renommé(s) dans le module, "
                       f"{sum(map(len, others.values()))} hors module")
        rapport += [f"  à relire : `{a}` laissé {n} fois (attribut, mot-clé ou import d'ailleurs)"
                    for a, n in sorted(laisses.items())]
        rapport += [f"  chaîne à relire : `{a}` dans {n} chaîne(s)"
                    for a, n in sorted(chaines_a_relire(source, table).items())]
        erreurs += [f"{module} : `{n}` reste français" for n in sorted(set(table.values()))
                    if identifiants.est_francais(n, lex)]
    for f, r in pending.items():
        places = Counter((line, column) for line, column, _, _ in r)
        erreurs += [f"{f.name}:{line} : deux renommages au même endroit" for (line, _), n in places.items() if n > 1]
    if ecrire and not erreurs:
        for f, r in pending.items():
            f.write_text(appliquer_a(f.read_text("utf-8"), sorted(r)), encoding="utf-8")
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
        rapport, erreurs = traiter(table, commande == "appliquer", read_receivers(Path(args[0])))
        print("\n".join(rapport))
        for e in erreurs:
            print(f"ERREUR : {e}")
        return 1 if erreurs else 0
    if commande == "recepteurs":
        declared = read_receivers(Path(args[0]))
        for module, table in lire_table(Path(args[0])).items():
            for (relative, owner, member), n in sorted(undeclared_receivers(module, table, declared.get(module, {})).items()):
                print(f"{module} | @{relative} | {owner}   # .{member} x{n}")
        return 0
    print("usage : renommeur.py feuilles [n] | proposer <module>… | recepteurs|plan|appliquer <table>")
    return 2


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main(sys.argv[1:]))
