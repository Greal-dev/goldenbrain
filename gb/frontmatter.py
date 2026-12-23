"""Frontmatter et registre : lecture, et écriture chirurgicale.

Une écriture ne touche que la ligne de la clé visée (ou ajoute une ligne) ;
le reste du fichier est rendu à l'octet près.
"""
from __future__ import annotations

import re
from datetime import datetime

_CLE = re.compile(r"^([^\s:#\-][^:]*?):(?:\s+(.*)|\s*)$")
_SPECIAUX = set(":#*[]{},&!|>'\"%@`")
LONGUEUR_REGISTRE = 200


def decouper(texte: str) -> tuple[list[str] | None, str]:
    """Rend (lignes du frontmatter sans les délimiteurs, corps). None si absent."""
    if not texte.startswith("---"):
        return None, texte
    lignes = texte.split("\n")
    if lignes[0].rstrip("\r") != "---":
        return None, texte
    for i in range(1, len(lignes)):
        if lignes[i].rstrip("\r") in ("---", "..."):
            return lignes[1:i], "\n".join(lignes[i + 1:])
    return None, texte


def _valeur(brut: str):
    v = brut.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
        return v[1:-1]
    if v.startswith("[") and v.endswith("]"):
        return [x.strip().strip("\"'") for x in v[1:-1].split(",") if x.strip()]
    if " #" in v:
        v = v.split(" #", 1)[0].rstrip()
    return v


def lire(texte: str) -> dict:
    """Frontmatter en dictionnaire (chaînes et listes de chaînes)."""
    fm, _ = decouper(texte)
    donnees: dict = {}
    if fm is None:
        return donnees
    cle = None
    for ligne in fm:
        ligne = ligne.rstrip("\r")
        m = _CLE.match(ligne)
        if m and not ligne[0].isspace():
            cle = m.group(1).strip()
            donnees[cle] = _valeur(m.group(2) or "")
        elif cle and ligne.strip().startswith("- "):
            if not isinstance(donnees[cle], list):
                donnees[cle] = []
            donnees[cle].append(ligne.strip()[2:].strip().strip("\"'"))
    return donnees


def _formater(valeur) -> str:
    if isinstance(valeur, (list, tuple)):
        return "[" + ", ".join(str(x) for x in valeur) + "]"
    v = str(valeur).replace("\n", " ").strip()
    if v == "":
        return ""
    if v[0] in _SPECIAUX or v[0] in "-?" or ": " in v or " #" in v or v != v.strip() \
            or any(c in v for c in "*[]{}"):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return v


def definir(texte: str, cle: str, valeur) -> str:
    """Pose `cle: valeur` dans le frontmatter. valeur None : retire la clé."""
    if not re.fullmatch(r"[\w\-]+", cle):
        raise ValueError(f"clé invalide : {cle}")
    fin = "\r\n" if "\r\n" in texte[:2000] else "\n"
    fm, corps = decouper(texte)
    nouvelle = None if valeur is None else (f"{cle}: {_formater(valeur)}".rstrip())
    if fm is None:
        if nouvelle is None:
            return texte
        return f"---{fin}{nouvelle}{fin}---{fin}{texte}"
    debut = fin_bloc = None
    for i, ligne in enumerate(fm):
        m = _CLE.match(ligne.rstrip("\r"))
        if m and not ligne[0].isspace() and m.group(1).strip() == cle:
            debut = i
            fin_bloc = i + 1
            while fin_bloc < len(fm) and fm[fin_bloc][:1].isspace() and fm[fin_bloc].strip():
                fin_bloc += 1
            break
    cr = "\r" if fin == "\r\n" else ""
    if debut is None:
        if nouvelle is None:
            return texte
        fm = fm + [nouvelle + cr]
    elif nouvelle is None:
        fm = fm[:debut] + fm[fin_bloc:]
    else:
        fm = fm[:debut] + [nouvelle + cr] + fm[fin_bloc:]
    return "\n".join(["---" + cr] + fm + ["---" + cr]) + "\n" + corps


def titre(texte: str, defaut: str = "") -> str:
    fm, corps = decouper(texte)
    for ligne in corps.split("\n", 60)[:60]:
        if ligne.startswith("# "):
            return ligne[2:].strip()
    d = lire(texte) if fm is not None else {}
    return str(d.get("titre") or d.get("title") or defaut)


# --- Registre -------------------------------------------------------------

def _bornes_section(lignes: list[str], nom: str) -> tuple[int, int] | None:
    """Indices [début, fin) de la section `## nom` (titre inclus)."""
    cible = nom.strip().lower()
    for i, ligne in enumerate(lignes):
        if ligne.startswith("## ") and ligne[3:].strip().lower() == cible:
            j = i + 1
            while j < len(lignes) and not re.match(r"^#{1,2} ", lignes[j]):
                j += 1
            return i, j
    return None


def lire_registre(texte: str, section: str = "Registre") -> list[dict]:
    _, corps = decouper(texte)
    lignes = corps.split("\n")
    b = _bornes_section(lignes, section)
    if not b:
        return []
    entrees = []
    for ligne in lignes[b[0] + 1:b[1]]:
        ligne = ligne.strip()
        if not ligne.startswith("- "):
            continue
        parts = [p.strip() for p in ligne[2:].split(" · ", 2)]
        if len(parts) == 3:
            entrees.append({"date": parts[0], "auteur": parts[1], "texte": parts[2]})
        else:
            entrees.append({"date": "", "auteur": "", "texte": ligne[2:]})
    return entrees


def ligne_registre(texte_action: str, auteur: str, quand: datetime | None = None) -> str:
    t = " ".join(str(texte_action).split())
    if not t:
        raise ValueError("ligne de registre vide")
    if len(t) > LONGUEUR_REGISTRE:
        t = t[:LONGUEUR_REGISTRE - 1].rstrip() + "…"
    a = " ".join(str(auteur or "?").split()).replace("·", "-")[:40]
    quand = quand or datetime.now()
    return f"- {quand:%Y-%m-%d %H:%M} · {a} · {t}"


def ajouter_registre(texte: str, texte_action: str, auteur: str, section: str = "Registre",
                     quand: datetime | None = None) -> str:
    """Ajoute une ligne en fin de registre. Les lignes existantes ne bougent pas."""
    ligne = ligne_registre(texte_action, auteur, quand)
    fm, corps = decouper(texte)
    entete = texte[:len(texte) - len(corps)]
    lignes = corps.split("\n")
    b = _bornes_section(lignes, section)
    if not b:
        base = corps.rstrip("\n")
        return entete + (base + "\n\n" if base else "") + f"## {section}\n\n{ligne}\n"
    dernier = b[1]
    while dernier > b[0] + 1 and not lignes[dernier - 1].strip():
        dernier -= 1
    lignes[dernier:dernier] = ([""] if dernier == b[0] + 1 else []) + [ligne]
    if b[1] >= len(corps.split("\n")) and lignes[-1] != "":
        lignes.append("")
    return entete + "\n".join(lignes)


def separer_registre(corps: str, section: str = "Registre") -> tuple[str, str]:
    """Rend (brief sans le registre, bloc du registre titre inclus)."""
    lignes = corps.split("\n")
    b = _bornes_section(lignes, section)
    if not b:
        return corps, ""
    brief = lignes[:b[0]] + lignes[b[1]:]
    return "\n".join(brief).rstrip("\n") + "\n", "\n".join(lignes[b[0]:b[1]]).rstrip("\n") + "\n"


def remplacer_brief(texte: str, brief: str, section: str = "Registre") -> str:
    """Remplace le corps hors registre ; frontmatter et registre sont conservés."""
    fm, corps = decouper(texte)
    entete = texte[:len(texte) - len(corps)]
    _, registre = separer_registre(corps, section)
    nouveau = brief.strip("\n") + "\n"
    if entete and not nouveau.startswith("\n"):
        nouveau = "\n" + nouveau
    return entete + nouveau + ("\n" + registre if registre else "")
