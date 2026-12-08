"""Bases modifiables (étape b) : écrire une cellule ou créer une ligne d'une base.

Rôle : poser UNE propriété dans le frontmatter d'UNE note par édition de sa seule ligne
(`poser`, pur), sous le contrôle de version de l'éditeur de notes (`notes.remplacer`) ; créer
une note neuve dont le frontmatter reprend les colonnes de la vue, vides.
Frontières : ne connaît pas HTTP (route : `api_bases.py`) ; reçoit des chemins déjà contrôlés par
`notes.chemin_sur` ; lit par `fiches`, écrit par `notes.remplacer` / `notes.creer`, jamais autrement.
Invariants portés : INV-BASES-2 (une ligne de frontmatter éditée, le reste à l'octet ; relecture
de contrôle ; refus des fiches de tâche et des valeurs sur plusieurs lignes), INV-VAULT-1 (jamais
de `yaml.dump`), INV-NOTE-2 (409 si la note a changé depuis l'affichage).
"""

from __future__ import annotations

import json
import math
import re

import yaml

from . import bases, fiches, langues, notes
from .vault import Invalide, slugifier

LONGUEUR = 80  # nom de propriété : au-delà, ce n'est plus un en-tête de colonne
ITEM = re.compile(r"[ \t]*- \S[^\r\n]*")


def _refus(cle: str, **k) -> Invalide:
    return Invalide(langues.t(f"serveur.bases.{cle}", **k))


def _lire_yaml(texte: str):
    try:
        return yaml.safe_load(texte)
    except yaml.YAMLError:
        return Ellipsis  # illisible : distinct de toute valeur YAML


def valider_nom(nom: str) -> str:
    """Nom de propriété sûr : une clé YAML nue qui se relit telle quelle (ni saut de ligne, ni `:`
    initial, ni `---`, ni indicateur YAML)."""
    n = (nom or "").strip()
    if (not n or len(n) > LONGUEUR or any(c in n for c in "\r\n\t") or n.startswith((":", "-", "#"))
            or _lire_yaml(f"{n}: x") != {n: "x"}):
        raise _refus("propriete_invalide", nom=nom)
    return n


def _scalaire(v, flux: bool = False, guillemet: str = "") -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            raise _refus("valeur_non_ecrite")
        return str(v)
    if not isinstance(v, str):
        raise _refus("valeur_non_ecrite")
    if guillemet == "'" and "\n" not in v:
        return "'" + v.replace("'", "''") + "'"
    # INV-BASES-2 : nu seulement s'il se relit à l'identique (`2026-01-05` reste une date, `true`
    # ou `[[x]]` saisis en texte sont mis entre guillemets) ; sinon chaîne JSON, du YAML valide.
    essai = f"k: [{v}]" if flux else f"k: {v}"
    if (not guillemet and v == v.strip() and _lire_yaml(essai) is not Ellipsis
            and fiches.frontmatter(f"---\n{essai}\n---\n").get("k") == ([v] if flux else v)):
        return v
    return json.dumps(v, ensure_ascii=False)


def rendre(valeur, guillemet: str = "") -> str:
    """Valeur YAML d'une ligne ; vide → rien (la propriété reste, sans valeur)."""
    if bases.vide(valeur):
        return ""
    if isinstance(valeur, list):
        return "[" + ", ".join(_scalaire(x, flux=True) for x in valeur) + "]"
    return _scalaire(valeur, guillemet=guillemet)


def _commentaire(reste: str) -> tuple[str, str]:
    """(valeur brute, commentaire de fin de ligne ` # …`) : le commentaire est conservé."""
    entier = _lire_yaml(f"k:{reste}")
    for m in re.finditer(r"[ \t]+#", reste):
        if (avant := _lire_yaml(f"k:{reste[:m.start()]}")) is not Ellipsis and avant == entier:
            return reste[:m.start()], reste[m.start():]
    return reste, ""


def _fin(ligne: str) -> str:
    return ligne[len(ligne.rstrip("\r\n")):]


def poser(texte: str, nom: str, valeur) -> str:
    """Texte de la note où seule la propriété `nom` vaut `valeur` (INV-BASES-2, INV-VAULT-1)."""
    tete, ouverture, fermeture, corps = fiches.decouper(texte)
    eol = fiches.fin_de_ligne(texte)
    if tete is None:
        if texte.removeprefix(fiches.BOM).split("\n", 1)[0].rstrip("\r") == "---":
            raise _refus("frontmatter_illisible")  # ouvert, jamais fermé : on ne devine pas
        tete, ouverture, fermeture, corps = [], f"---{eol}", f"---{eol}", texte
        if texte.startswith(fiches.BOM):
            ouverture, corps = fiches.BOM + ouverture, texte[1:]
    lu = _lire_yaml("".join(tete))
    if lu is Ellipsis or not isinstance(lu, (dict, type(None))):
        raise _refus("frontmatter_illisible")
    ancien = fiches.frontmatter(texte)
    if str(ancien.get("type", "")).strip() == "tache":
        raise _refus("tache")
    lignes = list(tete)
    motif = re.compile(rf"({re.escape(nom)}[ \t]*:)(.*)$")
    trouves = [i for i, l in enumerate(lignes) if motif.match(l.rstrip("\r\n"))]
    if len(trouves) > 1:
        raise _refus("doublon", nom=nom)
    if not trouves:
        lignes.append(f"{nom}:{' ' + r if (r := rendre(valeur)) else ''}{eol}")
    else:
        i = trouves[0]
        j = i + 1
        while j < len(lignes) and ((lignes[j][:1] in (" ", "\t") and lignes[j].strip())
                                   or lignes[j].startswith("- ") or lignes[j].rstrip("\r\n") == "-"):
            j += 1
        suite = lignes[i + 1:j]
        bloc = bool(suite) and all(ITEM.fullmatch(l.rstrip("\r\n")) for l in suite) and isinstance(
            ancien.get(nom), list) and not any(isinstance(x, (dict, list)) for x in ancien[nom])
        cle, reste = motif.match(lignes[i].rstrip("\r\n")).groups()
        brut, comm = _commentaire(reste)
        if (suite and not bloc) or isinstance(ancien.get(nom), dict) or brut.strip()[:1] in ("|", ">"):
            raise _refus("multiligne", nom=nom)  # bloc ou valeur structurée : se modifie dans la note
        fin = _fin(lignes[i]) or eol
        espace = (brut[:len(brut) - len(brut.lstrip())] or " ") if brut.strip() else " "
        if bloc and isinstance(valeur, list) and valeur:
            prefixe = re.match(r"[ \t]*- ", suite[0]).group(0)
            nouvelles = [f"{cle}{comm}{fin}"] + [f"{prefixe}{_scalaire(x)}{_fin(suite[0]) or eol}"
                                                 for x in valeur]
        else:
            guillemet = brut.strip()[:1] if brut.strip()[:1] in ("'", '"') else ""
            r = rendre(valeur, guillemet)
            nouvelles = [f"{cle}{espace + r if r else ''}{comm}{fin}"]
        lignes[i:j] = nouvelles
    nouveau = ouverture + "".join(lignes) + fermeture + corps
    # INV-BASES-2 : relecture de contrôle — seule `nom` a changé, et vaut ce qui a été saisi.
    attendu = {**ancien, nom: None if bases.vide(valeur) else valeur}
    if _lire_yaml("".join(fiches.decouper(nouveau)[0] or [])) is Ellipsis or fiches.frontmatter(nouveau) != attendu:
        raise _refus("ecriture_incertaine", nom=nom)
    return nouveau


def _valeur_admise(valeur) -> None:
    if isinstance(valeur, list):
        if not all(isinstance(x, (str, int, float)) and not bases.vide(x) for x in valeur):
            raise _refus("valeur_non_ecrite")
    elif valeur is not None and not isinstance(valeur, (str, int, float, bool)):
        raise _refus("valeur_non_ecrite")
    if isinstance(valeur, str) and ("\n" in valeur or "\r" in valeur):
        raise _refus("valeur_non_ecrite")


def ecrire_cellule(index, vault, rel: str, p, nom: str, valeur, mtime_ns: str) -> dict:
    """Ligne relue après écriture ; `notes.ConflitNote` (409) si la note a changé depuis `mtime_ns`."""
    nom = valider_nom(nom)
    _valeur_admise(valeur)
    cible = vault.racine / rel
    if any(t.chemin == cible for t in vault.index()[0].values()):
        raise _refus("tache")  # frontmatter de tâche : géré par le moteur, se modifie depuis la fiche
    n = notes.remplacer(index, vault, rel, p, mtime_ns, lambda texte: poser(texte, nom, valeur))
    return bases.ligne(n["chemin"], n["frontmatter"], n["mtime_ns"])


def creer_ligne(index, vault, rel: str, d, nom: str, proprietes: list[str]) -> dict:
    """Note neuve `<nom en kebab-case>.md` dont le frontmatter porte les colonnes de la vue, vides."""
    if rel.rsplit("/", 1)[-1] == "taches":
        raise _refus("tache")  # une note posée là deviendrait une fiche de tâche
    if slugifier(f"x {nom or ''}") == "x":  # ni lettre ni chiffre : `slugifier` rendrait « tache »
        raise _refus("nom_ligne_invalide", nom=nom)
    slug = slugifier(nom)
    cles = list(dict.fromkeys(valider_nom(x) for x in proprietes))[:200]
    contenu = "---\n" + "".join(f"{c}:\n" for c in cles) + "---\n" if cles else ""
    n = notes.creer(index, vault, rel, d, slug, contenu, False)
    return bases.ligne(n["chemin"], n["frontmatter"], n["mtime_ns"])
