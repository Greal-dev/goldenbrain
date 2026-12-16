"""Co-édition en direct d'un `.md` ou `.txt` ouvert dans le lecteur (tranche 3 de l'explorateur).

Rôle : donner l'empreinte disque d'un fichier (`mtime_ns`, taille) pour que l'interface voie un changement venu d'ailleurs
(agent, barre IA, Obsidian) ; fusionner à trois voies, passage par passage, une modification locale et une modification
« distante » (disque, ou proposition de l'IA) issues d'une même base (la dernière version lue).
Frontières : lecture seule du disque ; aucune écriture (l'enregistrement reste `lecteur_ecriture.write`, avec son contrôle de
version) ; chemins jugés par `lecteur_ecriture._target` (donc `lecteur.resoudre`) ; la fusion ne voit que les textes qu'on
lui donne, elle ne touche à rien.
Invariants portés : INV-COEDIT-1 (empreinte et fusion sans écriture ; seul un recouvrement est un conflit, tranché passage
par passage, jamais de choix silencieux), INV-LECTEUR-1 (chemin sous racine, extensions texte seulement), INV-NOTE-2 (la
fusion n'écrit rien).
"""

from __future__ import annotations

import difflib

from . import lecteur_ecriture


def version_of(engine, path: str, remote: bool = False) -> dict:
    """Empreinte du fichier sur le disque : `mtime_ns` (chaîne, précision nanoseconde) et taille."""
    st = lecteur_ecriture._target(engine, path, remote).stat()  # même garde qu'à l'écriture
    return {"mtime_ns": str(st.st_mtime_ns), "taille": st.st_size}


def _lines(text: str) -> list[str]:
    """Lignes gardant leur fin de ligne : ''.join(_lines(t)) == t, sans découper sur les autres caractères de fin."""
    pieces = text.split("\n")
    lines = [m + "\n" for m in pieces[:-1]]
    if pieces[-1]:
        lines.append(pieces[-1])
    return lines


def _hops(base: list[str], other: list[str]) -> set[tuple[int, int, tuple[str, ...]]]:
    """Modifications de `base` vers `other` : (début, fin, lignes de remplacement), numéros de la base."""
    matcher = difflib.SequenceMatcher(None, base, other, autojunk=False)
    return {(i1, i2, tuple(other[j1:j2])) for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag != "equal"}


def _touche(x: tuple, y: tuple) -> bool:
    """Deux modifications se recouvrent ou se touchent (règle de Git) : ambiguës, donc conflit."""
    return x[0] <= y[1] and y[0] <= x[1]


def _rebatir(base: list[str], start: int, end: int, hops) -> str:
    """Texte de `base[start:end]` avec les seules modifications `hops` appliquées (elles ne se recouvrent pas)."""
    out, pos = [], start
    for i1, i2, new_lines in sorted(hops, key=lambda s: (s[0], s[1])):
        out.extend(base[pos:i1])
        out.extend(new_lines)
        pos = i2
    out.extend(base[pos:end])
    return "".join(out)


def fusion_segments(base: str, local: str, remote: str) -> list:
    """Découpe la fusion en segments : `str` (texte sans conflit) ou `{"local": …, "distant": …}` (passage en conflit).

    Des modifications de chaque côté qui se recouvrent ou se touchent, et qui diffèrent, forment un passage en conflit.
    Une modification identique des deux côtés compte une fois. Les autres modifications s'appliquent sans demander.
    """
    b, local_lines, remote_lines = _lines(base), _lines(local), _lines(remote)
    mine, disk = _hops(b, local_lines), _hops(b, remote_lines)
    groups: list[list[tuple]] = []  # groupes de modifications qui se touchent, dans l'ordre de la base
    for h in sorted(mine | disk, key=lambda s: (s[0], s[1])):
        if groups and h[0] <= max(x[1] for x in groups[-1]):
            groups[-1].append(h)
        else:
            groups.append([h])
    segments: list = []
    plain, pos = [], 0
    for group in groups:
        start, end = min(x[0] for x in group), max(x[1] for x in group)
        ms = [x for x in group if x in mine]
        ds = [x for x in group if x in disk]
        if any(x != y and _touche(x, y) for x in ms for y in ds):
            plain.append("".join(b[pos:start]))
            segments.append("".join(plain))
            plain = []
            segments.append({"local": _rebatir(b, start, end, ms), "distant": _rebatir(b, start, end, ds)})
            pos = end
        else:
            plain.append("".join(b[pos:start]))
            plain.append(_rebatir(b, start, end, group))
            pos = end
    plain.append("".join(b[pos:]))
    segments.append("".join(plain))
    return [s for s in segments if s != ""]


def assembler(segments: list, choice: list[str] | None = None) -> str:
    """Texte fusionné. `choice` donne, passage par passage, « local » ou « distant » ; par défaut, la version locale."""
    out, k = [], 0
    for s in segments:
        if isinstance(s, str):
            out.append(s)
            continue
        out.append(s["distant"] if choice is not None and choice[k] == "distant" else s["local"])
        k += 1
    return "".join(out)


def fusion(base: str, local: str, remote: str) -> dict:
    """`{"statut": "fusion"|"conflit", "texte": …, "segments": …}` ; rien n'est écrit.

    `texte` garde la version locale des passages en conflit ; l'interface laisse ensuite trancher chaque passage. Sans
    conflit, c'est le texte fusionné complet. Sans modification locale, le texte du disque ; sans modification du disque,
    le texte local.
    """
    segments = fusion_segments(base, local, remote)
    conflict = any(isinstance(s, dict) for s in segments)
    return {"statut": "conflit" if conflict else "fusion", "texte": assembler(segments), "segments": segments}
