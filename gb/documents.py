"""Index des documents des racines miroir (Drive monté, partage réseau…).

Lister un dossier d'une racine miroir peut coûter près d'une seconde. L'index est donc
relevé en une passe, en arrière-plan, puis servi de mémoire : noms, dossiers, identifiants.
Il ne contient que des noms ; aucun contenu n'est lu.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from . import plateforme


class Index:
    def __init__(self, miroirs: list[dict], dossier: Path, age_max_s: int = 1800):
        self.miroirs = miroirs            # [{racine, lister?, url?}]
        self.dossier = dossier
        self.age_max_s = age_max_s
        self.version = 0                  # change à chaque relevé : invalide les décomptes
        self._fichiers: list[dict | None] = [None] * len(miroirs)   # dossier -> [[nom, id]]
        self._sous: list[dict] = [{} for _ in miroirs]              # dossier -> {sous-dossiers}
        self._quand = [0.0] * len(miroirs)
        self._verrou = threading.Lock()
        self._en_cours = False
        for i in range(len(miroirs)):
            try:
                d = json.loads(plateforme.lire(self._chemin(i)))
                self._poser(i, d["dossiers"], d["quand"])
            except (OSError, ValueError, KeyError):
                pass

    def _chemin(self, i: int) -> Path:
        return self.dossier / f"index-documents-{i}.json"

    def _poser(self, i: int, dossiers: dict, quand: float):
        sous: dict[str, set] = {}
        for d in dossiers:
            while d:
                parent, _, nom = d.rpartition("/")
                if nom in sous.setdefault(parent, set()):
                    break
                sous[parent].add(nom)
                d = parent
        with self._verrou:
            self._fichiers[i], self._sous[i], self._quand[i] = dossiers, sous, quand
            self.version += 1

    def pret(self, i: int) -> bool:
        return self._fichiers[i] is not None

    def complet(self) -> bool:
        return all(f is not None for f in self._fichiers)

    def connu(self, i: int, dossier: str) -> bool:
        return self.pret(i) and (dossier == "" or dossier in self._fichiers[i] or dossier in self._sous[i])

    def fichiers(self, i: int, dossier: str) -> list:
        return (self._fichiers[i] or {}).get(dossier, [])

    def sous_dossiers(self, i: int, dossier: str) -> list[str]:
        return sorted(self._sous[i].get(dossier, ()), key=str.lower)

    def dossiers(self, i: int) -> dict:
        return self._fichiers[i] or {}

    def url(self, i: int, ident: str) -> str | None:
        modele = self.miroirs[i].get("url")
        return modele.replace("{id}", ident) if modele and ident else None

    def deplacer(self, source: str, ancien: str, vers: str, nouveau: str):
        """Reporte un déplacement sans attendre le prochain relevé."""
        def numero(s):
            return int(s.partition(":")[2]) if s.startswith("miroir:") else None
        i, j, ident = numero(source), numero(vers), ""
        copies = {k: {d: list(l) for d, l in self._fichiers[k].items()} for k in {i, j} if k is not None and self.pret(k)}
        if i in copies:
            d, _, nom = ancien.rpartition("/")
            ident = next((x[1] for x in copies[i].get(d, []) if x[0] == nom), "")
            copies[i][d] = [x for x in copies[i].get(d, []) if x[0] != nom]
        if j in copies:
            d, _, nom = nouveau.rpartition("/")
            copies[j][d] = sorted(copies[j].get(d, []) + [[nom, ident if i == j else ""]], key=lambda x: x[0].lower())
        for k, dossiers in copies.items():
            self._enregistrer(k, dossiers, self._quand[k])

    def retirer(self, i: int, chemin: str):
        """Oublie un document supprimé sans attendre le prochain relevé."""
        d, _, nom = chemin.rpartition("/")
        if self.pret(i) and any(x[0] == nom for x in self.fichiers(i, d)):
            dossiers = {k: list(l) for k, l in self._fichiers[i].items()}
            dossiers[d] = [x for x in dossiers[d] if x[0] != nom]
            self._enregistrer(i, dossiers, self._quand[i])

    def _enregistrer(self, i: int, dossiers: dict, quand: float):
        tmp = self._chemin(i).with_suffix(".tmp")
        tmp.write_text(json.dumps({"quand": quand, "dossiers": dossiers}, ensure_ascii=False), "utf-8")
        plateforme.remplacer(tmp, self._chemin(i))
        self._poser(i, dossiers, quand)

    # --- Relevé ----------------------------------------------------------

    def relever(self, i: int) -> int:
        """Relève l'index du miroir i (commande `lister` si elle est configurée, sinon parcours)."""
        miroir = self.miroirs[i]
        dossiers: dict[str, list] = {}

        def ajouter(chemin: str, ident: str = ""):
            chemin = plateforme.barres(chemin).strip("/")
            if not chemin or chemin.endswith(".md") or any(p.startswith(".") for p in chemin.split("/")):
                return
            d, _, nom = chemin.rpartition("/")
            dossiers.setdefault(d, []).append([nom, ident])
        if miroir.get("lister"):
            r = plateforme.run(miroir["lister"], capture_output=True, text=True, timeout=900)
            if r.returncode != 0:
                raise OSError(f"relevé du miroir en échec : {r.stderr.strip()[:200]}")
            for ligne in r.stdout.splitlines():
                chemin, _, ident = ligne.partition("\t")
                ajouter(chemin, ident.strip())
        else:
            racine = miroir["racine"]
            for d, sous, fichiers in os.walk(racine):
                sous[:] = [s for s in sous if not s.startswith(".")]
                rel = plateforme.relatif(d, racine)
                for f in fichiers:
                    ajouter(f if rel == "." else f"{rel}/{f}")
        for liste in dossiers.values():
            liste.sort(key=lambda x: x[0].lower())
        self._enregistrer(i, dossiers, time.time())
        return sum(len(v) for v in dossiers.values())

    def rafraichir(self, forcer: bool = False, journal=None, quand_fini=None) -> bool:
        """Relève en arrière-plan les index périmés. Rend vrai si un relevé démarre."""
        perimes = [i for i in range(len(self.miroirs))
                   if forcer or time.time() - self._quand[i] > self.age_max_s]
        with self._verrou:
            if not perimes or self._en_cours:
                return False
            self._en_cours = True

        def travail():
            try:
                for i in perimes:
                    try:
                        self.relever(i)
                    except (OSError, subprocess.SubprocessError) as e:
                        # nouvel essai dans 30 min : un quota dépassé ne se résout pas en insistant
                        self._quand[i] = time.time() - self.age_max_s + 1800
                        if journal:
                            journal(f"index des documents ({self.miroirs[i]['racine']}) : {e}")
            finally:
                self._en_cours = False
                if quand_fini:
                    quand_fini()
        threading.Thread(target=travail, daemon=True, name="index-documents").start()
        return True
