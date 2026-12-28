"""Fichiers favoris : une liste tenue hors du cerveau, car un document ne porte pas de propriété.

Elle ne contient que des emplacements ; le fichier marqué n'est jamais modifié.
"""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path

from . import plateforme
from .cerveau import Erreur, Introuvable, adresse_du_lien


class Favoris:
    def __init__(self, dossier: Path, cerveau):
        self.fichier, self.cerveau = dossier / "favoris.json", cerveau
        self._verrou = threading.Lock()

    def _lire(self) -> list[dict]:
        try:
            return json.loads(plateforme.lire(self.fichier))
        except FileNotFoundError:
            return []

    def _ecrire(self, liste: list[dict]):
        tmp = self.fichier.with_suffix(".tmp")
        tmp.write_text(json.dumps(liste, ensure_ascii=False, indent=1), "utf-8")
        plateforme.remplacer(tmp, self.fichier)

    def _present(self, chemin: str, source: str) -> bool:
        """Un miroir répond par son index : l'interroger sur place coûterait une seconde par fichier."""
        if source.startswith("miroir:"):
            i = self.cerveau.miroirs.index(self.cerveau._racine_de(source))
            if self.cerveau.index.pret(i):
                d, _, nom = chemin.rpartition("/")
                return any(x[0] == nom for x in self.cerveau.index.fichiers(i, d))
        try:
            return self.cerveau.fichier(chemin, source).is_file()
        except Erreur:
            return False

    def liste(self) -> dict:
        """Le dernier marqué d'abord ; un fichier disparu reste listé, signalé, pour pouvoir être retiré."""
        sortie = []
        for f in reversed(self._lire()):
            note = f["source"] == "cerveau" and f["chemin"].endswith(".md")
            nom = os.path.basename(f["chemin"])
            site = f["source"] == "cerveau" and nom.lower().endswith(".url")
            try:
                absent = not self._present(f["chemin"], f["source"])
            except Erreur:          # racine en ligne retirée de la configuration
                absent = True
            sortie.append({**f, "nom": nom.removesuffix(".md") if note else nom[:-4] if site else nom, "note": note,
                           "absent": absent, "dossier": os.path.dirname(f["chemin"]),
                           "lien": adresse_du_lien(self.cerveau.racine / f["chemin"]) if site and not absent else ""})
        return {"fichiers": sortie}

    def marquer(self, chemin: str, source: str = "cerveau", oui: bool = True) -> dict:
        c = self.cerveau
        chemin = chemin.strip("/")
        if source == "cerveau":
            chemin = c.rel(c.resoudre(chemin))
        if oui:
            if source == "cerveau" and chemin.endswith(".md") and c.dans_dossier_de_taches(chemin):
                raise Erreur("une tâche se marque importante, pas favorite")
            if any(p.startswith(".") for p in chemin.split("/")) or not self._present(chemin, source):
                raise Introuvable(f"fichier introuvable : {chemin}")
        with self._verrou:
            liste = self._lire()
            deja = any((f["chemin"], f["source"]) == (chemin, source) for f in liste)
            if oui and not deja:
                self._ecrire(liste + [{"chemin": chemin, "source": source,
                                       "quand": datetime.now().isoformat(timespec="seconds")}])
            elif deja and not oui:
                self._ecrire([f for f in liste if (f["chemin"], f["source"]) != (chemin, source)])
        return {"chemin": chemin, "source": source, "favori": oui}

    def oublier(self, chemin: str):
        """Le fichier a été supprimé, avec sa copie en ligne : son favori part avec lui."""
        with self._verrou:
            liste = self._lire()
            reste = [f for f in liste if f["chemin"] != chemin or f["source"] == "poste"]
            if len(reste) < len(liste):
                self._ecrire(reste)

    def suivre(self, chemin: str, source: str, vers: str, nouveau: str):
        """Le fichier a été rangé ailleurs : son favori le suit."""
        with self._verrou:
            liste = self._lire()
            touches = [f for f in liste if (f["chemin"], f["source"]) == (chemin, source)]
            if touches:
                touches[0].update(chemin=nouveau, source=vers)
                self._ecrire(liste)
