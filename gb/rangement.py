"""Rangement : créer un projet, déplacer une note ou un document, faire suivre les liens.

Un déplacement n'écrase jamais un fichier et ne réécrit que les liens `[[chemin]]` vers ce qui a bougé.
"""
from __future__ import annotations

import os
import re
import shutil
import unicodedata
from datetime import date
from pathlib import Path

from . import frontmatter as fmr
from . import plateforme
from .cerveau import Conflit, Confirmation, Erreur, Introuvable, sans_ligature


def nom_de_dossier(nom: str) -> str:
    """« Été à Nantes » → « Ete-a-Nantes » : sans accent ni espace, casse conservée, admis par tout système."""
    t = unicodedata.normalize("NFKD", sans_ligature(nom or "")).encode("ascii", "ignore").decode()
    return plateforme.nom_admis(re.sub(r"-{2,}", "-", re.sub(r"[^A-Za-z0-9._]+", "-", t)).strip("-._")[:80].rstrip("-._"))


def _niveau(cer, rel: str) -> str:
    """Niveau du cerveau, ou dossier en ligne qui le deviendra ; un dossier ignoré ou caché n'en est pas un."""
    rel = cer.rel(cer.resoudre(rel))
    cer.invalider()
    if rel not in cer.scanner()["niveaux"] and not cer.dossier_en_ligne(rel):
        raise Introuvable(f"niveau introuvable : {rel}")
    return rel


def creer_projet(cer, niveau: str, nom: str, objectif: str = "") -> dict:
    """Crée un dossier et sa fiche : sans fichier, un dossier ne serait ni synchronisé ni sauvegardé."""
    nom = " ".join((nom or "").split())
    dossier = nom_de_dossier(nom)
    if not dossier:
        raise Erreur("nom requis")
    with cer.verrou:
        niveau = _niveau(cer, niveau)
        rel = f"{niveau}/{dossier}".lstrip("/")
        if dossier.lower() in cer._noms_taches or cer._ignore(dossier, rel):
            raise Erreur(f"nom réservé : {dossier}")
        base = cer.resoudre(niveau)
        cer.adopter(niveau)
        if any(e.name.lower() == dossier.lower() for e in os.scandir(base)):     # Windows ignore la casse
            raise Conflit(f"ce nom est déjà pris : {rel}")
        gabarit = {k: str(v).replace("{date}", f"{date.today():%Y-%m-%d}").replace("{nom}", nom)
                   for k, v in cer.cfg["cerveau"].get("gabarit_projet", {}).items()}
        entete = "---\n" + "".join(f"{k}: {fmr._formater(v)}\n" for k, v in gabarit.items()) + "---\n\n" if gabarit else ""
        (base / dossier).mkdir()
        cer._ecrire(base / dossier / (cer._fiches or ["AGENTS.md"])[0],
                    f"{entete}# {nom}\n\n## Objectif\n\n{objectif.strip()}".rstrip() + "\n")
    return {"chemin": rel, "nom": dossier}


def suivre_liens(cer, deplaces: dict[str, str]) -> int:
    """Réécrit les liens `[[ancien chemin]]` du cerveau ; rend leur nombre. L'historique ne se modifie pas."""
    def nu(x):
        return x.removesuffix(".md")
    vers = {nu(a): nu(b) for a, b in deplaces.items()}
    if not vers:
        return 0
    motif = re.compile(r"\[\[(" + "|".join(re.escape(a) for a in sorted(vers, key=len, reverse=True))
                       + r")(?=(?:\.md)?[\]|#\\])")
    marques = [("[[" + a).encode() for a in vers]
    n = 0
    for d, sous, fichiers in os.walk(cer.racine):
        rel = cer.rel(Path(d))
        sous[:] = [s for s in sous if not cer._ignore(s, f"{rel}/{s}".lstrip("/"))]
        for f in fichiers:
            if not f.endswith(".md") or f == cer.cfg["taches"]["historique"]:
                continue
            p = Path(d) / f
            with cer.verrou:
                try:
                    brut = p.read_bytes()
                    if not any(m in brut for m in marques):
                        continue
                    neuf, k = motif.subn(lambda m: "[[" + vers[m.group(1)], brut.decode("utf-8", "surrogateescape"))
                    if not k:
                        continue
                    st, sortie = p.stat(), neuf.encode("utf-8", "surrogateescape")
                    p.write_bytes(sortie)
                    if len(sortie) != len(brut):    # date gardée : suivre un lien n'est pas une activité
                        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
                    n += k
                except OSError:
                    continue
    cer.invalider()
    return n


def _confirmer(cer, rel: str, confirmer: bool):
    if cer.classe(rel)["protege"] and not confirmer:
        raise Confirmation("fichier de données protégé : le déplacer peut casser ce qui le cite")


def deplacer_note(cer, chemin: str, niveau: str, confirmer: bool = False) -> dict:
    p = cer.resoudre(cer._note(chemin))
    rel = cer.rel(p)
    if not p.is_file():
        raise Introuvable(f"note introuvable : {rel}")
    if cer.dans_dossier_de_taches(rel):
        raise Erreur("une tâche se déplace par son identifiant")
    if p.name in cer._fiches or p.name == cer.cfg["taches"]["historique"]:
        raise Erreur(f"{p.name} appartient à son dossier : il ne se déplace pas")
    _confirmer(cer, rel, confirmer)
    with cer.verrou:
        origine, niveau = _niveau(cer, os.path.dirname(rel)), _niveau(cer, niveau)
        if origine == niveau:
            raise Erreur("la note est déjà rangée là")
        cible = cer.resoudre(niveau) / p.name
        if cible.exists():
            raise Conflit(f"une note du même nom y existe déjà : {p.name}")
        cer.adopter(niveau)
        plateforme.renommer(p, cible)
        cer.invalider()
        nouveau = cer.rel(cible)
    return {"chemin": nouveau, "source": "cerveau", "dossier": niveau, "origine": origine,
            "liens": suivre_liens(cer, {rel: nouveau})}


def deplacer_document(cer, chemin: str, source: str, niveau: str | None, dossier: str | None, vers: str | None,
                      confirmer: bool, jeter) -> dict:
    """Range un document dans un niveau, ou dans un dossier précis.

    Un document en ligne reste en ligne : déposé sur un niveau, il va dans son dossier de documents.
    Un fichier du cerveau déposé dans un dossier en ligne y est copié, comparé, puis retiré d'ici.
    """
    if source == "poste":
        raise Erreur("un fichier cité du poste ne se déplace pas")
    p, racine = cer.fichier(chemin, source), cer._racine_de(source)
    rel = plateforme.relatif(p, racine)
    if (racine / chemin.lstrip("/")).is_symlink() or p.suffix == ".md" and source == "cerveau":
        raise Erreur("ce fichier ne se déplace pas comme un document")
    _confirmer(cer, rel, confirmer)
    if source == "cerveau":
        _niveau(cer, os.path.dirname(rel))
    if dossier is None:
        dossier, vers = _niveau(cer, niveau or ""), source
        if source != "cerveau":
            dossier = f"{dossier}/{cer.cfg['cerveau']['dossier_documents']}".strip("/")
    else:
        dossier = cer.rel(cer.resoudre(dossier))
        est_niveau = dossier in cer.scanner()["niveaux"]
        if vers is None:
            vers = source if est_niveau or source != "cerveau" else next(
                (f"miroir:{i}" for i in range(len(cer.miroirs)) if cer.index.connu(i, dossier)), "cerveau")
        if vers == "cerveau" and not est_niveau:
            raise Introuvable(f"niveau introuvable : {dossier}")
    parties = [x for x in dossier.split("/") if x]
    if any(x.lower() in cer._noms_taches or cer._ignore(x, "/".join(parties[:i + 1])) for i, x in enumerate(parties)):
        raise Erreur("ce dossier ne reçoit pas de document")
    origine = os.path.dirname(rel)
    if (vers, dossier) == (source, origine):
        raise Erreur("le document est déjà rangé là")
    d = cer.resoudre(dossier, cer._racine_de(vers))
    cible = d / p.name
    if cible.exists():
        raise Conflit(f"un document du même nom y existe déjà : {p.name}")
    d.mkdir(parents=True, exist_ok=True)
    if vers == source:
        plateforme.renommer(p, cible)
    else:
        shutil.copyfile(p, cible)
        if p.read_bytes() != cible.read_bytes():
            raise Erreur("copie infidèle : l'original n'a pas bougé")
        jeter(p)
    nouveau = f"{dossier}/{p.name}".lstrip("/")
    cer.index.deplacer(source, rel, vers, nouveau)
    cer.invalider()
    return {"chemin": nouveau, "source": vers, "dossier": dossier, "origine": origine,
            "liens": suivre_liens(cer, {rel: nouveau})}
