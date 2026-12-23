"""Structure d'une tâche : Fini quand (Definition of Done), Déroulé, État, Notes.

Chaque zone est une section de niveau 2 du fichier. Les retouches sont chirurgicales : cocher une
case ne change qu'un caractère, réécrire une zone ne touche que ses lignes.
"""
from __future__ import annotations

import re
import unicodedata

ZONES = {
    "fini": ("Fini quand", ["fini quand", "definition of done", "dod", "definition de fini", "criteres de fin"]),
    "deroule": ("Déroulé", ["deroule", "etapes", "plan"]),
    "etat": ("État", ["etat"]),
    "notes": ("Notes", ["notes"]),
}
_CASE = re.compile(r"^(\s*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\]\s*)(.*)$")


def _norme(texte: str) -> str:
    t = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def bornes(lignes: list[str], zone: str) -> tuple[int, int] | None:
    """Indices [titre, fin) de la section de la zone, hors blocs de code."""
    alias = ZONES[zone][1]
    dans_code, debut = False, None
    for i, ligne in enumerate(lignes):
        if ligne.lstrip().startswith("```"):
            dans_code = not dans_code
        if dans_code:
            continue
        if debut is None:
            if ligne.startswith("## ") and _norme(ligne[3:]) in alias:
                debut = i
        elif re.match(r"^#{1,2} ", ligne):
            return debut, i
    return (debut, len(lignes)) if debut is not None else None


def cases(texte: str, zone: str) -> list[dict]:
    lignes = texte.split("\n")
    b = bornes(lignes, zone)
    sortie = []
    for ligne in (lignes[b[0] + 1:b[1]] if b else []):
        m = _CASE.match(ligne)
        if m and m.group(4).strip():
            sortie.append({"i": len(sortie), "fait": m.group(2) != " ", "texte": m.group(4).strip()})
    return sortie


def contenu(texte: str, zone: str) -> str:
    lignes = texte.split("\n")
    b = bornes(lignes, zone)
    return "\n".join(lignes[b[0] + 1:b[1]]).strip("\n") if b else ""


def lire(texte: str) -> dict:
    """Vue structurée : cases de la Definition of Done et du déroulé, texte de l'état et des notes."""
    lignes = texte.split("\n")
    fini, deroule = cases(texte, "fini"), cases(texte, "deroule")
    return {"fini": fini, "deroule": deroule, "etat": contenu(texte, "etat"), "notes": contenu(texte, "notes"),
            "zones": [z for z in ZONES if bornes(lignes, z)],
            # la Definition of Done peut être un texte sans case : elle existe dès que la zone n'est pas vide
            "fini_definie": bool(contenu(texte, "fini").strip())}


def cocher(texte: str, zone: str, i: int, fait: bool) -> str:
    """Coche ou décoche la i-ème case de la zone. Un seul caractère du fichier change."""
    lignes = texte.split("\n")
    b = bornes(lignes, zone)
    rang = -1
    for n in range(b[0] + 1, b[1]) if b else []:
        m = _CASE.match(lignes[n])
        if m and m.group(4).strip():
            rang += 1
            if rang == i:
                lignes[n] = f"{m.group(1)}{'x' if fait else ' '}{m.group(3)}{m.group(4)}"
                return "\n".join(lignes)
    raise ValueError("case introuvable")


def ecrire(texte: str, zone: str, nouveau: str) -> str:
    """Remplace le contenu d'une zone ; la crée en fin de tâche (avant le registre) si elle manque."""
    lignes = texte.split("\n")
    corps = [l for l in nouveau.strip("\n").split("\n")] if nouveau.strip() else []
    b = bornes(lignes, zone)
    if b:
        lignes[b[0] + 1:b[1]] = [""] + corps + [""] if corps else [""]
        return "\n".join(lignes)
    bloc = [f"## {ZONES[zone][0]}", ""] + corps + [""]
    avant = next((i for i, l in enumerate(lignes) if l.startswith("## ") and _norme(l[3:]) == "registre"), None)
    if avant is None:
        base = "\n".join(lignes).rstrip("\n")
        return base + "\n\n" + "\n".join(bloc)
    lignes[avant:avant] = bloc
    return "\n".join(lignes)


def squelette(titre: str, corps: str = "", fini: list[str] | None = None, etapes: list[str] | None = None) -> str:
    """Corps d'une tâche neuve : titre, Definition of Done, déroulé, état, notes."""
    parties = [f"# {titre}", ""]
    if corps.strip():
        parties += [corps.strip(), ""]
    parties += ["## Fini quand", ""] + [f"- [ ] {' '.join(x.split())}" for x in (fini or []) if x.strip()] + [""]
    parties += ["## Déroulé", ""] + [f"{n}. [ ] {' '.join(x.split())}" for n, x in
                                      enumerate([e for e in (etapes or []) if e.strip()], 1)] + [""]
    parties += ["## État", "", "## Notes", ""]
    texte = "\n".join(parties)
    return re.sub(r"\n{3,}", "\n\n", texte).rstrip("\n") + "\n"
