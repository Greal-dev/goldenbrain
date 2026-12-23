"""Édition du texte des documents Word et PowerPoint, paragraphe par paragraphe.

Le XML est retouché sur place, sans être réécrit par un analyseur : seul le texte des
paragraphes modifiés change, tout le reste du fichier est conservé à l'octet près
(styles, images, espaces de noms). Dans un paragraphe modifié, le nouveau texte prend la
mise en forme de son premier segment.
"""
from __future__ import annotations

import hashlib
import io
import re
import zipfile
from html import escape, unescape
from pathlib import Path

from .cerveau import Conflit, Erreur

FORMATS = {".docx": ("w", [r"word/document\.xml"]), ".pptx": ("a", [r"ppt/slides/slide(\d+)\.xml"])}


def jeton(donnees: bytes) -> str:
    return hashlib.sha1(donnees).hexdigest()[:16]


def _paragraphes(xml: str, p: str) -> list[tuple[int, int]]:
    """Bornes [début, fin) de chaque paragraphe <p:p>, imbriqués compris, dans l'ordre d'ouverture."""
    bornes, pile = [], []
    for m in re.finditer(rf"<{p}:p(?=[\s>/])[^>]*?(/?)>|</{p}:p>", xml):
        if m.group(0).startswith("</"):
            if pile:
                i = pile.pop()
                bornes[i] = (bornes[i][0], m.end())
        elif m.group(1) != "/":
            pile.append(len(bornes))
            bornes.append((m.start(), -1))
    return [b for b in bornes if b[1] > 0]


def _segments(xml: str, p: str, debut: int, fin: int, internes: list[tuple[int, int]]) -> list[re.Match]:
    """Segments de texte <p:t> appartenant en propre au paragraphe (hors paragraphes imbriqués)."""
    return [m for m in re.finditer(rf"<{p}:t(?=[\s>])([^>]*)>(.*?)</{p}:t>", xml[debut:fin], flags=re.S)
            if not any(a <= debut + m.start() < b for a, b in internes)]


def _parties(archive: zipfile.ZipFile, suffixe: str) -> list[tuple[str, str]]:
    prefixe, motifs = FORMATS[suffixe]
    noms = []
    for nom in archive.namelist():
        for motif in motifs:
            m = re.fullmatch(motif, nom)
            if m:
                noms.append((int(m.group(1)) if m.groups() else 0, nom))
    return [(nom, "Document" if suffixe == ".docx" else f"Diapositive {n}") for n, nom in sorted(noms)]


def _lire_partie(xml: str, p: str) -> list[dict]:
    bornes = _paragraphes(xml, p)
    sortie = []
    for i, (debut, fin) in enumerate(bornes):
        internes = [b for b in bornes if debut < b[0] and b[1] <= fin]
        segments = _segments(xml, p, debut, fin, internes)
        texte = "".join(unescape(m.group(2)) for m in segments)
        if segments and texte.strip():
            sortie.append({"i": i, "texte": texte})
    return sortie


def lire(chemin: Path) -> dict:
    suffixe = chemin.suffix.lower()
    if suffixe not in FORMATS:
        raise Erreur("édition du texte disponible pour .docx et .pptx seulement")
    donnees = chemin.read_bytes()
    try:
        with zipfile.ZipFile(io.BytesIO(donnees)) as z:
            parties = []
            for nom, libelle in _parties(z, suffixe):
                paragraphes = _lire_partie(z.read(nom).decode("utf-8"), FORMATS[suffixe][0])
                parties.append({"nom": libelle, "paragraphes": [{"id": f"{nom}#{p['i']}", "texte": p["texte"]}
                                                                for p in paragraphes]})
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        raise Erreur("document illisible (fichier abîmé ou protégé)")
    return {"genre": suffixe[1:], "parties": parties, "mtime": jeton(donnees)}


def _ecrire_partie(xml: str, p: str, modifications: dict[int, str]) -> str:
    bornes = _paragraphes(xml, p)
    # du dernier au premier : les positions en amont restent valables
    for i in sorted(modifications, reverse=True):
        if not 0 <= i < len(bornes):
            raise Erreur("paragraphe inconnu : rechargez le document")
        debut, fin = bornes[i]
        internes = [b for b in bornes if debut < b[0] and b[1] <= fin]
        segments = _segments(xml, p, debut, fin, internes)
        if not segments:
            raise Erreur("paragraphe sans texte : rechargez le document")
        nouveau = " ".join(str(modifications[i]).splitlines())
        for rang, m in reversed(list(enumerate(segments))):
            if rang == 0:
                attributs = m.group(1)
                if p == "w" and "xml:space" not in attributs:
                    attributs += ' xml:space="preserve"'
                remplacement = f"<{p}:t{attributs}>{escape(nouveau, quote=False)}</{p}:t>"
            else:
                remplacement = f"<{p}:t{m.group(1)}></{p}:t>"
            xml = xml[:debut + m.start()] + remplacement + xml[debut + m.end():]
    return xml


def ecrire(chemin: Path, modifications: dict[str, str], mtime: str, sauvegarde: Path | None = None) -> dict:
    """Applique {"<partie>#<i>": texte}. Refuse si le fichier a changé depuis sa lecture."""
    suffixe = chemin.suffix.lower()
    if suffixe not in FORMATS:
        raise Erreur("édition du texte disponible pour .docx et .pptx seulement")
    donnees = chemin.read_bytes()
    if jeton(donnees) != str(mtime):
        raise Conflit("le document a été modifié entre-temps ; rechargez avant d'enregistrer")
    par_partie: dict[str, dict[int, str]] = {}
    for ident, texte in (modifications or {}).items():
        nom, _, i = str(ident).rpartition("#")
        if not i.isdigit():
            raise Erreur("identifiant de paragraphe invalide")
        par_partie.setdefault(nom, {})[int(i)] = texte
    if not par_partie:
        return {"mtime": mtime, "modifies": 0}
    sortie = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(donnees)) as source, zipfile.ZipFile(sortie, "w") as cible:
        connues = {nom for nom, _ in _parties(source, suffixe)}
        if not set(par_partie) <= connues:
            raise Erreur("partie inconnue : rechargez le document")
        for info in source.infolist():
            contenu = source.read(info.filename)
            if info.filename in par_partie:
                contenu = _ecrire_partie(contenu.decode("utf-8"), FORMATS[suffixe][0],
                                         par_partie[info.filename]).encode("utf-8")
            cible.writestr(info, contenu, compress_type=info.compress_type)
    nouvelles = sortie.getvalue()
    with zipfile.ZipFile(io.BytesIO(nouvelles)) as controle:      # jamais d'archive abîmée sur le disque
        if controle.testzip() is not None:
            raise Erreur("écriture annulée : archive produite invalide")
    if sauvegarde is not None:
        sauvegarde.parent.mkdir(parents=True, exist_ok=True)
        sauvegarde.write_bytes(donnees)
    with open(chemin, "wb") as f:
        f.write(nouvelles)
    return {"mtime": jeton(nouvelles), "modifies": sum(len(v) for v in par_partie.values())}
