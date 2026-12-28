"""Le second cerveau : confinement, balayage, tâches, notes, documents."""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from . import frontmatter as fmr
from . import plateforme, structure


class Erreur(Exception):
    code = 400


class Interdit(Erreur):
    code = 403


class Introuvable(Erreur):
    code = 404


class Conflit(Erreur):
    code = 409


class Confirmation(Erreur):
    """Le geste touche une donnée protégée : il doit être confirmé explicitement."""
    code = 428


def sans_ligature(texte: str) -> str:
    for a, b in (("œ", "oe"), ("Œ", "Oe"), ("æ", "ae"), ("Æ", "Ae"), ("’", "'")):    # la décomposition Unicode les perdrait
        texte = texte.replace(a, b)
    return texte


def slug(texte: str, longueur: int = 60) -> str:
    t = unicodedata.normalize("NFKD", sans_ligature(texte)).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return plateforme.nom_admis(t[:longueur].strip("-") or "sans-titre")


def adresse_web(texte) -> str:
    """L'adresse d'un site, ou rien : seuls http et https s'ouvrent, jamais une commande ni un fichier."""
    t = str(texte or "").strip()
    try:
        u = urlsplit(t)
        valable = u.scheme.lower() in ("http", "https") and bool(u.hostname)
    except ValueError:
        return ""
    return t if valable and len(t) <= 2000 and not re.search(r"[\s\x00-\x1f\x7f<>\"\\]", t) else ""


def adresse_du_lien(p: Path) -> str:
    """Adresse d'un fichier lien (`.url`, le raccourci Internet que Windows et macOS ouvrent aussi)."""
    try:
        with open(p, "rb") as f:
            texte = f.read(8000).decode("utf-8-sig", "replace")
    except OSError:
        return ""
    m = re.search(r"^\[InternetShortcut\][^\[]*?^URL=(.*)$", texte, re.M | re.I)
    return adresse_web(m[1]) if m else ""


def _cle(texte: str) -> str:
    """Forme comparable d'un nom : sans accents, sans casse, mots séparés par une espace."""
    t = unicodedata.normalize("NFKD", str(texte)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def deductible(cle: str, valeur, segments: list[str], dossiers_taches: list[str]) -> bool:
    """Vrai si la propriété ne fait que redire l'emplacement de la tâche."""
    if isinstance(valeur, list):
        return bool(valeur) and all(deductible(cle, v, segments, dossiers_taches) for v in valeur)
    v = _cle(valeur)
    if not v:
        return False
    if cle == "type" and v in {_cle(d).rstrip("s") for d in dossiers_taches} | {"tache", "task"}:
        return True     # être rangée dans un dossier de tâches le dit déjà
    for s in segments:
        mots = s.split()
        # nom du dossier, ou son préfixe de code (« c5 » pour « c5 personnel »), ou le nom sans ce préfixe
        if v == s or (len(mots) > 1 and (v == mots[0] or v == " ".join(mots[1:]))):
            return True
    return False


_RECURRENCE = re.compile(r"\s*[(\[]\s*(mensuel(le)?|hebdo(madaire)?|quotidien(ne)?|annuel(le)?|journali[eè]re?)\s*[)\]]",
                         re.I)


def _plat(texte: str) -> str:
    """Texte sans accents, caractère pour caractère (la longueur est conservée)."""
    return "".join(unicodedata.normalize("NFKD", c)[0] for c in texte)


def titre_court(titre: str, niveau: str, routine: bool) -> str:
    """Titre sans ce que l'emplacement dit déjà : nom du niveau en tête ou en fin, rappel de récurrence.

    Le nom du niveau n'est retiré qu'en début ou en fin de titre, jamais au milieu d'une phrase.
    """
    court = _RECURRENCE.sub("", titre) if routine else titre
    for segment in reversed([s for s in niveau.split("/") if s]):
        mots = [m for m in re.split(r"[-_ ]+", segment) if m]
        variantes = [mots]
        if len(mots) > 1 and re.fullmatch(r"[A-Z]{1,5}\d*", mots[0]):     # préfixe de code : « C5 », « META »
            variantes.append(mots[1:])
        for variante in variantes:
            motif = r"[\s\-_]+".join(re.escape(_plat(m)) for m in variante)
            plat = _plat(court)      # même longueur que le titre : les positions se correspondent
            m = re.search(rf"(?i)^{motif}\b[\s—–:\-,]*", plat) \
                or re.search(rf"(?i)[\s—–:\-,]*\b{motif}(?=[\s)\]».]*$)", plat)
            if m:
                court = court[:m.start()] + court[m.end():]
                break
    court = re.sub(r"\s{2,}", " ", court).strip(" —–:-,")
    court = re.sub(r"\s+(de|du|des|pour|sur|à|au|aux)$", "", court, flags=re.I).strip()
    return court[:1].upper() + court[1:] if len(court) >= 8 else titre


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds")


class Cerveau:
    DUREE_CACHE = 2.0

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.racine = Path(cfg["cerveau"]["racine"]).resolve()
        if not self.racine.is_dir():
            raise SystemExit(f"Cerveau introuvable : {self.racine}")
        self.miroirs = [Path(p).resolve() for p in cfg["cerveau"]["documents"]]
        from . import config as _config, documents as _documents
        self.index = _documents.Index(cfg["cerveau"].get("miroirs") or [{"racine": str(p)} for p in self.miroirs],
                                      _config.dossier_etat(), cfg["cerveau"].get("index_minutes", 30) * 60)
        self._repartition: tuple | None = None
        t = cfg["taches"]
        self._noms_taches = {n.lower() for n in t["dossiers"]}
        self._transverses = {x.strip("/") for x in t["transverses"]}
        self._ignorer = set(cfg["cerveau"]["ignorer"])
        self._fiches = list(cfg["cerveau"]["fiche"])
        self._cache_taches: dict[str, tuple] = {}
        # retouches de masse (allègement) : leurs dates de fichier ne comptent pas comme une activité
        self._fichier_retouches = _config.dossier_etat() / "retouches.json"
        try:
            self._retouches = json.loads(self._fichier_retouches.read_text("utf-8"))
        except (OSError, ValueError):
            self._retouches = []
        self._scan = None
        self._scan_t = 0.0
        self.verrou = threading.RLock()
        from . import poste as _poste
        self.poste = _poste.Poste(self)

    # --- Confinement ---------------------------------------------------

    def resoudre(self, rel: str, racine: Path | None = None) -> Path:
        """Chemin absolu de `rel`, garanti à l'intérieur de la racine."""
        racine = racine or self.racine
        if not isinstance(rel, str) or "\x00" in rel:
            raise Interdit("chemin invalide")
        propre = plateforme.recu(rel)
        if propre is None:
            raise Interdit("chemin invalide")
        p = (racine / propre.lstrip("/")).resolve()
        if p != racine and racine not in p.parents:
            raise Interdit(f"chemin hors du cerveau : {rel}")
        return p

    def rel(self, p: Path) -> str:
        r = plateforme.relatif(p, self.racine)
        return "" if r == "." else r

    def _ignore(self, nom: str, rel: str) -> bool:
        return nom.startswith(".") or nom in self._ignorer or rel in self._ignorer

    # --- Balayage ------------------------------------------------------

    def invalider(self):
        self._scan_t = 0.0

    def scanner(self) -> dict:
        with self.verrou:
            if self._scan and time.monotonic() - self._scan_t < self.DUREE_CACHE:
                return self._scan
            niveaux: dict[str, dict] = {}
            taches: dict[str, dict] = {}
            vus: set[str] = set()

            def lire_taches(dossier: str, niveau: str):
                try:
                    entrees = list(os.scandir(dossier))
                except OSError:
                    return
                for e in entrees:
                    if not e.name.endswith(".md") or e.name.startswith(".") or not e.is_file():
                        continue
                    ident = plateforme.relatif(e.path, self.racine)
                    st = e.stat()
                    cle = (st.st_mtime_ns, st.st_size)
                    cache = self._cache_taches.get(ident)
                    if not cache or cache[0] != cle:
                        try:
                            with open(e.path, encoding="utf-8", errors="replace") as f:
                                texte = f.read()
                        except OSError:
                            continue
                        analyse = self._analyser(ident, texte, st.st_mtime)
                        # calculé une fois par version du fichier, pas à chaque balayage
                        analyse["titre_court"] = titre_court(analyse["titre"], niveau, bool(analyse["routine"]))
                        cache = (cle, analyse, self.poste.cites(texte), structure.lire(texte)["etat"])
                        self._cache_taches[ident] = cache
                    info = dict(cache[1])
                    info["niveau"] = niveau
                    taches[ident] = info
                    niveaux[niveau]["taches"].append(ident)
                    vus.add(ident)

            def marcher(dossier: str, rel: str):
                n = {"nom": os.path.basename(dossier) if rel else self.cfg["cerveau"]["nom"],
                     "enfants": [], "fiche": None, "notes": [], "taches": [], "documents": 0}
                niveaux[rel] = n
                try:
                    entrees = sorted(os.scandir(dossier), key=lambda e: e.name.lower())
                except OSError:
                    return
                dossiers_taches = []
                for e in entrees:
                    r = f"{rel}/{e.name}" if rel else e.name
                    if self._ignore(e.name, r):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if r in self._transverses:
                            continue  # rattaché à la racine, traité à part
                        if e.name.lower() in self._noms_taches:
                            dossiers_taches.append(e.path)
                        else:
                            n["enfants"].append(r)
                    elif e.name.endswith(".md") and e.is_file(follow_symlinks=False):
                        if e.name in self._fiches:
                            if n["fiche"] is None or self._fiches.index(e.name) < self._fiches.index(
                                    os.path.basename(n["fiche"])):
                                n["fiche"] = r
                        else:
                            n["notes"].append((r, e.stat().st_mtime))
                    elif e.is_file(follow_symlinks=False):
                        n["documents"] += 1
                for d in dossiers_taches:
                    lire_taches(d, rel)
                for r in n["enfants"]:
                    marcher(os.path.join(self.racine, r), r)

            marcher(str(self.racine), "")
            for t in self._transverses:
                d = self.racine / t
                if d.is_dir():
                    lire_taches(str(d), "")
            # tâche mère : résolue par nom de fichier, d'abord dans le même niveau
            par_nom: dict[str, list[str]] = {}
            for ident in taches:
                par_nom.setdefault(os.path.basename(ident).removesuffix(".md"), []).append(ident)
            for ident, info in taches.items():
                brut = info.pop("parent_brut", "")
                if not brut:
                    continue
                nom = os.path.basename(brut.strip().strip("[]").split("|")[0]).removesuffix(".md")
                candidats = [c for c in par_nom.get(nom, []) if c != ident]
                proches = [c for c in candidats if taches[c]["niveau"] == info["niveau"]]
                if len(proches or candidats) == 1:
                    info["parent"] = (proches or candidats)[0]
            for ident in list(self._cache_taches):
                if ident not in vus:
                    del self._cache_taches[ident]
            # compteurs de tâches ouvertes, cumulés vers la racine
            for rel, n in niveaux.items():
                n["ouvertes"] = sum(1 for i in n["taches"] if taches[i]["groupe"] != "clos")
                n["ouvertes_total"] = n["ouvertes"]
                n["notes_total"] = len(n["notes"])
                n["documents"] += self._documents_miroir(niveaux).get(rel, 0)
                n["documents_total"] = n["documents"]
            for rel in sorted(niveaux, key=lambda r: r.count("/"), reverse=True):
                if rel:
                    parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
                    niveaux[parent]["ouvertes_total"] += niveaux[rel]["ouvertes_total"]
                    niveaux[parent]["notes_total"] += niveaux[rel]["notes_total"]
                    niveaux[parent]["documents_total"] += niveaux[rel]["documents_total"]
            self._scan = {"niveaux": niveaux, "taches": taches}
            self._scan_t = time.monotonic()
            return self._scan

    def _documents_miroir(self, niveaux: dict) -> dict[str, int]:
        """Nombre de documents des miroirs par niveau (rattachés au niveau le plus profond qui les contient)."""
        cle = (self.index.version, len(niveaux))
        if self._repartition and self._repartition[0] == cle:
            return self._repartition[1]
        comptes: dict[str, int] = {}
        for i in range(len(self.miroirs)):
            for dossier, fichiers in self.index.dossiers(i).items():
                niveau = dossier
                while niveau and niveau not in niveaux:
                    niveau = niveau.rpartition("/")[0]
                n = len(fichiers)
                if dossier in niveaux:      # présent des deux côtés : ne pas compter deux fois
                    try:
                        locaux = set(os.listdir(self.racine / dossier))
                        n = sum(1 for nom, _ in fichiers if nom not in locaux)
                    except OSError:
                        pass
                comptes[niveau] = comptes.get(niveau, 0) + n
        self._repartition = (cle, comptes)
        return comptes

    def _activite(self, ident: str, fm: dict, registre: list[dict], mtime: float) -> str:
        """Dernière activité connue d'une tâche : registre, champ `updated`, date du fichier, date de création.

        La date du fichier est ignorée quand elle tombe dans une retouche de masse.
        """
        dates = []
        if not any(a <= mtime <= b for a, b in self._retouches):
            dates.append(_iso(mtime))
        if registre and re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", registre[-1]["date"]):
            dates.append(registre[-1]["date"][:16].replace(" ", "T") + ":00")
        for brut in (fm.get("updated"), fm.get("created"), os.path.basename(ident)):
            m = re.match(r"\d{4}-\d{2}-\d{2}", str(brut or ""))
            if m:
                dates.append(m.group(0) + "T00:00:00")
        return max(dates) if dates else "1970-01-01T00:00:00"     # aucune activité connue : en fin de liste

    def noter_retouche(self, debut: float, fin: float):
        self._retouches = (self._retouches + [[debut, fin]])[-50:]
        self._fichier_retouches.write_text(json.dumps(self._retouches), "utf-8")

    @staticmethod
    def _avancement(texte: str) -> dict:
        s = structure.lire(texte)
        return {"fini_total": len(s["fini"]), "fini_faits": sum(c["fait"] for c in s["fini"]),
                "etapes_total": len(s["deroule"]), "etapes_faites": sum(c["fait"] for c in s["deroule"]),
                "fini_definie": s["fini_definie"]}

    def statut_canonique(self, valeur: str) -> str:
        """Un statut de même libellé et de même groupe qu'un statut porteur de rôle en est un synonyme.

        « terminee » à côté de « fait » : le même « Terminé », donc les mêmes gardes et le même bouton « Valider ».
        """
        statuts, roles = self.cfg["taches"]["statuts"], self.cfg["taches"]["roles"].values()
        if valeur in statuts and valeur not in roles:
            for role in roles:
                if role in statuts and self._statut(role) == self._statut(valeur):
                    return role
        return valeur

    def statuts(self) -> list[dict]:
        """Statuts proposés, sans synonyme, dans l'ordre de la vie d'une tâche : ouvert, en attente, clos."""
        roles = self.cfg["taches"]["roles"]
        rang = {roles.get(r): i for i, r in enumerate(("defaut", "lancement", "attente_utilisateur", "termine", "valide"))}
        liste = [{"valeur": k, "libelle": self._statut(k)[0], "groupe": self._statut(k)[1]}
                 for k in self.cfg["taches"]["statuts"] if self.statut_canonique(k) == k]
        groupes = ("ouvert", "attente", "clos")
        return sorted(liste, key=lambda s: (groupes.index(s["groupe"]) if s["groupe"] in groupes else 0,
                                            rang.get(s["valeur"], len(rang))))

    def _statut(self, valeur: str) -> tuple[str, str]:
        s = self.cfg["taches"]["statuts"].get(valeur)
        if s:
            return s.get("libelle", valeur), s.get("groupe", "ouvert")
        return (valeur or "Sans statut"), "ouvert"

    def _finie(self, statut: str) -> bool:
        """Validée ou annulée. « Terminé » ne l'est pas encore tant qu'une validation est attendue."""
        roles = self.cfg["taches"]["roles"]
        return self._statut(statut)[1] == "clos" and not (statut == roles["termine"] and roles.get("valide"))

    def _analyser(self, ident: str, texte: str, mtime: float) -> dict:
        t = self.cfg["taches"]
        fm = fmr.lire(texte)

        def champ(nom):
            v = fm.get(t[nom], "")
            return v if isinstance(v, str) else ""
        statut = self.statut_canonique(champ("champ_statut"))
        libelle, groupe = self._statut(statut)
        registre = fmr.lire_registre(texte, t["section_registre"])
        return {"id": ident,
                "titre": fmr.titre(texte, Path(ident).stem.replace("-", " ")),
                "statut": statut, "libelle": libelle, "groupe": groupe,
                "echeance": champ("champ_echeance")[:10],
                "reporte": champ("champ_report")[:10],
                "routine": champ("champ_routine"),
                "automatisation": champ("champ_automatisation"),
                "modifie": _iso(mtime),
                "activite": self._activite(ident, fm, registre, mtime),
                "parent_brut": champ("champ_parent"), "parent": "",
                "priorite": champ("champ_priorite").lower(),
                "importante": champ("champ_importante").strip().lower() in ("oui", "true") and not self._finie(statut),
                "occurrence": str(fm.get("occurrence", "")).strip().lower(),
                **self._avancement(texte),
                "pilote_force": str(fm.get("pilote", "")).strip().lower(),
                "dernier_registre": registre[-1]["texte"] if registre else None}

    # --- Lecture -------------------------------------------------------

    def dans_dossier_de_taches(self, rel: str) -> bool:
        """Le fichier `rel` est, ou deviendrait, une tâche."""
        dossier = os.path.dirname(rel)
        return dossier in self._transverses or os.path.basename(dossier).lower() in self._noms_taches

    def chemins_cites(self) -> set[str]:
        """Chemins du dossier personnel que citent les tâches."""
        taches = self.scanner()["taches"]
        with self.verrou:
            return {c for i in taches for c in (self._cache_taches.get(i) or ((), {}, (), ""))[2]}

    def etat_de(self, ident: str) -> str:
        """Zone « État » d'une tâche, telle qu'au dernier balayage."""
        return (self._cache_taches.get(ident) or ((), {}, (), ""))[3]

    def arbre(self) -> dict:
        niveaux = self.scanner()["niveaux"]

        def noeud(rel):
            n = niveaux[rel]
            return {"chemin": rel, "nom": n["nom"], "fiche": bool(n["fiche"]),
                    "ouvertes": n["ouvertes"], "ouvertes_total": n["ouvertes_total"],
                    "notes": len(n["notes"]), "notes_total": n["notes_total"],
                    "documents": n["documents"], "documents_total": n["documents_total"],
                    "enfants": [noeud(e) for e in n["enfants"] if e in niveaux]}
        return noeud("")

    def _niveau(self, rel: str) -> dict:
        rel = self.rel(self.resoudre(rel))
        n = self.scanner()["niveaux"].get(rel)
        if n is None:
            if not self.dossier_en_ligne(rel):
                raise Introuvable(f"niveau introuvable : {rel or '(racine)'}")
            comptes = [len(fichiers) for i in range(len(self.miroirs)) for d, fichiers in self.index.dossiers(i).items()
                       if d == rel or d.startswith(rel + "/")]
            return {"nom": os.path.basename(rel), "enfants": [], "fiche": None, "notes": [], "taches": [],
                    "documents": sum(len(self.index.fichiers(i, rel)) for i in range(len(self.miroirs))),
                    "documents_total": sum(comptes), "en_ligne": True}
        return n

    def dossier_en_ligne(self, rel: str) -> bool:
        """Dossier qui n'existe que dans une racine miroir : un niveau en puissance, que `adopter` crée ici."""
        parties = rel.split("/")
        return (bool(rel) and not (self.racine / rel).exists()
                and not any(p.lower() in self._noms_taches or self._ignore(p, "/".join(parties[:i + 1]))
                            or "/".join(parties[:i + 1]) in self._transverses for i, p in enumerate(parties))
                and any(self.index.connu(i, rel) if self.index.pret(i) else (m / rel).is_dir()
                        for i, m in enumerate(self.miroirs)))

    def adopter(self, rel: str):
        """Crée dans le cerveau le dossier d'un niveau en ligne, au premier geste qui y écrit. Lire n'y suffit pas."""
        p = self.resoudre(rel)
        if p.is_dir():
            return
        if not self.dossier_en_ligne(self.rel(p)):
            raise Introuvable(f"niveau introuvable : {rel}")
        p.mkdir(parents=True, exist_ok=True)
        self.invalider()

    def sous_taches(self, rel: str) -> list[dict]:
        """Tâches des niveaux strictement inférieurs."""
        prefixe = rel + "/" if rel else ""
        return [t for t in self.scanner()["taches"].values()
                if t["niveau"] != rel and t["niveau"].startswith(prefixe)]

    def role(self, rel: str) -> str:
        if rel == "":
            return "management"
        return "direction" if self.sous_taches(rel) else "opérationnel"

    def niveau(self, rel: str) -> dict:
        n = self._niveau(rel)
        rel = self.rel(self.resoudre(rel))
        scan = self.scanner()
        fil, cumul = [{"chemin": "", "nom": scan["niveaux"][""]["nom"]}], ""
        for part in [p for p in rel.split("/") if p]:
            cumul = f"{cumul}/{part}" if cumul else part
            fil.append({"chemin": cumul, "nom": part})
        tri = lambda t: (t["groupe"] == "clos", t["echeance"] or "9999", t["modifie"])
        return {"chemin": rel, "nom": n["nom"], "role": self.role(rel), "fil": fil,
                "fiche": {"chemin": n["fiche"]} if n["fiche"] else None,
                "taches": sorted((scan["taches"][i] for i in n["taches"]), key=tri),
                "sous_taches": sorted(self.sous_taches(rel), key=lambda t: (t["niveau"],) + tri(t)),
                "notes": [{"chemin": c, "titre": Path(c).stem, "modifie": _iso(m)}
                          for c, m in sorted(n["notes"], key=lambda x: -x[1])],
                "organigramme": self.organigramme(rel) if rel in scan["niveaux"] else [],
                "en_ligne": bool(n.get("en_ligne")), "documents": n["documents"], "documents_total": n["documents_total"],
                "sous_dossiers": [{"chemin": e, "nom": scan["niveaux"][e]["nom"],
                                   "ouvertes_total": scan["niveaux"][e]["ouvertes_total"]}
                                  for e in n["enfants"] if e in scan["niveaux"]]}

    def organigramme(self, rel: str) -> list[dict]:
        """Niveaux inférieurs qui portent des tâches ouvertes, imbriqués, chacun avec ses tâches ouvertes."""
        scan = self.scanner()

        def noeud(r):
            n = scan["niveaux"][r]
            return {"chemin": r, "nom": n["nom"], "ouvertes_total": n["ouvertes_total"],
                    "taches": [scan["taches"][i] for i in n["taches"] if scan["taches"][i]["groupe"] != "clos"],
                    "enfants": enfants(r)}

        def enfants(r):
            return [noeud(e) for e in scan["niveaux"][r]["enfants"]
                    if e in scan["niveaux"] and scan["niveaux"][e]["ouvertes_total"]]
        return enfants(rel)

    def superieures(self, niveau: str) -> list[dict]:
        """Tâches ouvertes des niveaux supérieurs, du plus proche à la racine."""
        scan, sortie = self.scanner(), []
        while niveau:
            niveau = niveau.rsplit("/", 1)[0] if "/" in niveau else ""
            n = scan["niveaux"].get(niveau)
            if n:
                ouvertes = [scan["taches"][i] for i in n["taches"] if scan["taches"][i]["groupe"] != "clos"]
                sortie.append({"chemin": niveau, "nom": n["nom"], "taches": ouvertes})
        return sortie

    def meres_ouvertes(self) -> set[str]:
        """Tâches qui ont au moins une sous-tâche ouverte (calculé une fois par balayage)."""
        scan = self.scanner()
        if "meres" not in scan:
            scan["meres"] = {t["parent"] for t in scan["taches"].values() if t["parent"] and t["groupe"] != "clos"}
        return scan["meres"]

    def proprietes(self, meta: dict, niveau: str) -> tuple[list[dict], list[str]]:
        """Sépare les propriétés utiles à afficher de celles qui redisent l'emplacement ou sont vides.

        Rend (utiles, redondantes). Les champs que l'application présente elle-même (statut,
        échéance, routine, automatisation, tâche mère, rôle) ne figurent dans aucune des deux listes.
        """
        t = self.cfg["taches"]
        geres = {t["champ_statut"], t["champ_echeance"], t["champ_routine"], t["champ_automatisation"],
                 t["champ_report"], t["champ_parent"], t["champ_priorite"], t["champ_importante"], "pilote", "occurrence"}
        masquees = set(t.get("proprietes_masquees", []))
        segments = [_cle(s) for s in niveau.split("/") if s]
        utiles, redondantes = [], []
        for cle, valeur in meta.items():
            if cle in geres:
                continue
            texte = ", ".join(valeur) if isinstance(valeur, list) else str(valeur)
            if cle in masquees:
                continue
            if not texte.strip() or deductible(cle, valeur, segments, t["dossiers"]):
                redondantes.append(cle)
            else:
                utiles.append({"cle": cle, "valeur": texte})
        return utiles, redondantes

    def alleger(self, niveau: str = "", appliquer: bool = False) -> list[dict]:
        """Propriétés redondantes ou vides des tâches d'un niveau et de ses niveaux inférieurs.

        Sans `appliquer`, ne fait que les relever. Avec, retire ces lignes du frontmatter, une à une.
        """
        prefixe = niveau + "/" if niveau else ""
        bilan = []
        debut = time.time()
        if appliquer:       # déclarée avant d'écrire : les fichiers retouchés sont relus pendant l'opération
            self.noter_retouche(debut - 1, debut + 3600)
        for ident, info in sorted(self.scanner()["taches"].items()):
            if info["niveau"] != niveau and not info["niveau"].startswith(prefixe):
                continue
            with self.verrou:
                p, texte, _ = self._lire(ident)
                _, redondantes = self.proprietes(fmr.lire(texte), info["niveau"])
                if not redondantes:
                    continue
                if appliquer:
                    for cle in redondantes:
                        texte = fmr.definir(texte, cle, None)
                    self._ecrire(p, texte)
            bilan.append({"id": ident, "retirees": redondantes})
        if appliquer:
            self._retouches[-1] = [debut - 1, time.time() + 1]
            self.noter_retouche(*self._retouches.pop())
            self._cache_taches.clear()
            self.invalider()
        return bilan

    def fiches_heritees(self, niveau: str) -> list[str]:
        """Fiches de contexte des niveaux supérieurs, du plus proche à la racine."""
        scan, sortie = self.scanner(), []
        while niveau:
            niveau = niveau.rsplit("/", 1)[0] if "/" in niveau else ""
            fiche = scan["niveaux"].get(niveau, {}).get("fiche")
            if fiche:
                sortie.append(fiche)
        return sortie

    def id_tache(self, ident: str) -> str:
        """Accepte un chemin relatif (avec ou sans .md) ou un nom de fichier unique."""
        taches = self.scanner()["taches"]
        ident = plateforme.barres((ident or "").strip()).lstrip("/")
        for c in (ident, ident + ".md"):
            if c in taches:
                return c
        nom = os.path.basename(ident).removesuffix(".md")
        trouves = [i for i in taches if os.path.basename(i).removesuffix(".md") == nom]
        if len(trouves) == 1:
            return trouves[0]
        if len(trouves) > 1:
            raise Erreur(f"identifiant ambigu ({len(trouves)} tâches) : {ident}")
        raise Introuvable(f"tâche introuvable : {ident}")

    def _lire(self, rel: str) -> tuple[Path, str, str]:
        p = self.resoudre(rel)
        if not p.is_file():
            raise Introuvable(f"fichier introuvable : {rel}")
        texte = p.read_text("utf-8", errors="replace")
        return p, texte, self._jeton(texte)

    @staticmethod
    def _jeton(texte: str) -> str:
        """Empreinte du contenu : le témoin de version rendu sous le nom `mtime`."""
        return hashlib.sha1(texte.encode("utf-8", "replace")).hexdigest()[:16]

    def tache(self, ident: str) -> dict:
        ident = self.id_tache(ident)
        info = dict(self.scanner()["taches"][ident])
        _, texte, mtime = self._lire(ident)
        _, corps = fmr.decouper(texte)
        section = self.cfg["taches"]["section_registre"]
        brief, _ = fmr.separer_registre(corps, section)
        info.update(corps=brief.strip("\n") + "\n", registre=fmr.lire_registre(texte, section),
                    meta=fmr.lire(texte), mtime=mtime,
                    supervisees=sum(1 for t in self.sous_taches(info["niveau"])
                                    if t["groupe"] != "clos"),
                    mere=self.scanner()["taches"].get(info["parent"]),
                    filles=[t for t in self.scanner()["taches"].values() if t["parent"] == ident],
                    superieures=self.superieures(info["niveau"]),
                    subordonnees=self.organigramme(info["niveau"]))
        info["proprietes"], info["redondantes"] = self.proprietes(info["meta"], info["niveau"])
        info.update(structure.lire(texte))
        return info

    # --- Écriture ------------------------------------------------------

    def _ecrire(self, p: Path, texte: str) -> str:
        """Rend le texte écrit : un fichier tout en CRLF le reste, quoi que la lecture en ait fait."""
        try:
            avant = p.read_bytes()
        except OSError:
            avant = b""
        if b"\r\n" in avant and avant.count(b"\n") == avant.count(b"\r\n"):
            texte = texte.replace("\r\n", "\n").replace("\n", "\r\n")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(texte)
        self._cache_taches.pop(self.rel(p), None)
        self.invalider()
        return texte

    def _valider_champs(self, champs: dict) -> dict:
        from . import routines
        t = self.cfg["taches"]
        sortie = {}
        for nom, valeur in champs.items():
            if valeur is None:
                continue
            valeur = str(valeur).strip()
            if any(x in valeur for x in "\n\r") or len(valeur) > 500:
                raise Erreur(f"valeur invalide pour {nom}")
            if nom == "statut":
                if valeur not in t["statuts"]:
                    raise Erreur(f"statut inconnu : {valeur} (connus : "
                                 f"{', '.join(s['valeur'] for s in self.statuts())})")
                sortie[t["champ_statut"]] = self.statut_canonique(valeur)
            elif nom == "echeance":
                if valeur and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
                    raise Erreur("échéance attendue au format AAAA-MM-JJ")
                sortie[t["champ_echeance"]] = valeur
            elif nom == "reporte":
                if valeur and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valeur):
                    raise Erreur("date de report attendue au format AAAA-MM-JJ")
                sortie[t["champ_report"]] = valeur or None
            elif nom == "routine":
                if valeur:
                    routines.analyser(valeur)
                sortie[t["champ_routine"]] = valeur or None
            elif nom == "automatisation":
                sortie[t["champ_automatisation"]] = valeur or None
            elif nom == "priorite":
                if valeur and valeur not in ("haute", "basse"):
                    raise Erreur("priorité attendue : haute, basse, ou vide")
                sortie[t["champ_priorite"]] = valeur or None
            elif nom == "importante":
                if valeur not in ("oui", ""):
                    raise Erreur("importante attendue : oui, ou vide")
                sortie[t["champ_importante"]] = valeur or None
            elif nom == "occurrence":
                if valeur and valeur != "tache":
                    raise Erreur("occurrence attendue : tache, ou vide")
                sortie["occurrence"] = valeur or None
            elif nom == "parent":
                sortie[t["champ_parent"]] = (os.path.basename(self.id_tache(valeur)).removesuffix(".md")
                                             if valeur else None)
            else:
                raise Erreur(f"champ non modifiable : {nom}")
        return sortie

    def modifier_tache(self, ident: str, champs: dict | None = None, corps: str | None = None,
                       mtime: str | None = None) -> dict:
        ident = self.id_tache(ident)
        poses = self._valider_champs(champs or {})
        with self.verrou:
            p, texte, actuel = self._lire(ident)
            if corps is not None:
                if mtime is None or str(mtime) != actuel:
                    raise Conflit("la tâche a été modifiée entre-temps ; rechargez avant d'enregistrer")
                texte = fmr.remplacer_brief(texte, corps, self.cfg["taches"]["section_registre"])
            roles = self.cfg["taches"]["roles"]
            vise = poses.get(self.cfg["taches"]["champ_statut"])
            if vise is not None and vise in (roles["termine"], roles.get("valide")):
                # « terminé » se mérite : la Definition of Done, si elle a des cases, doit être cochée
                restantes = [c["texte"] for c in structure.cases(texte, "fini") if not c["fait"]]
                if restantes:
                    raise Erreur("Definition of Done non atteinte : " + " ; ".join(restantes[:5]))
            etoile = self.cfg["taches"]["champ_importante"]
            if self._finie(vise if vise is not None else self.scanner()["taches"][ident]["statut"]):
                if poses.get(etoile):
                    raise Erreur("tâche validée ou annulée : elle ne peut pas être marquée importante")
                if etoile in fmr.lire(texte):       # l'étoile s'éteint avec la tâche
                    poses[etoile] = None
                if self.cfg["taches"]["champ_report"] in fmr.lire(texte):       # et le report avec elle
                    poses[self.cfg["taches"]["champ_report"]] = None
            for cle, valeur in poses.items():
                texte = fmr.definir(texte, cle, valeur)
            self._ecrire(p, texte)
            if vise is not None and vise == roles.get("valide"):
                return {"id": ident, "titre": self.scanner()["taches"][ident]["titre"],
                        "archivee": self.cloturer(ident)}
        return self.tache(ident)

    def corriger(self, ident: str, ancien: str, nouveau: str) -> dict:
        """Remplace un passage du texte d'une tâche, présent une seule fois ; ni frontmatter ni registre."""
        with self.verrou:
            t = self.tache(ident)
            n = t["corps"].count(ancien) if ancien.strip() else 0
            if n != 1:
                raise Erreur("passage introuvable dans la tâche : recopiez-le exactement" if not n else
                             f"passage présent {n} fois : citez-en davantage pour qu'il soit unique")
            return self.modifier_tache(t["id"], corps=t["corps"].replace(ancien, nouveau), mtime=t["mtime"])

    def cocher(self, ident: str, zone: str, i: int, fait: bool = True) -> dict:
        """Coche une case de la Definition of Done (`fini`) ou du déroulé (`deroule`)."""
        if zone not in ("fini", "deroule"):
            raise Erreur("zone attendue : fini ou deroule")
        ident = self.id_tache(ident)
        with self.verrou:
            p, texte, _ = self._lire(ident)
            try:
                self._ecrire(p, structure.cocher(texte, zone, int(i), bool(fait)))
            except (ValueError, TypeError):
                raise Erreur("case introuvable : rechargez la tâche")
        return self.tache(ident)

    def ecrire_zone(self, ident: str, zone: str, contenu: str) -> dict:
        """Réécrit l'état ou les notes d'une tâche, sans toucher au reste."""
        if zone not in ("etat", "notes"):
            raise Erreur("zone attendue : etat ou notes")
        if len(contenu) > 20000:
            raise Erreur("contenu trop long pour cette zone")
        ident = self.id_tache(ident)
        with self.verrou:
            p, texte, _ = self._lire(ident)
            self._ecrire(p, structure.ecrire(texte, zone, contenu))
        return self.tache(ident)

    def oublier(self, ident: str):
        """La tâche vient de quitter son dossier : elle sort des listes sans attendre le prochain balayage."""
        self._cache_taches.pop(ident, None)
        self.invalider()

    def cloturer(self, ident: str) -> dict:
        """Tâche validée : son registre rejoint l'historique du niveau, son fichier part aux archives."""
        t = self.cfg["taches"]
        info = self.tache(ident)
        if any(f["groupe"] != "clos" for f in info["filles"]):
            raise Erreur("des sous-tâches sont encore ouvertes : validez-les ou fermez-les d'abord")
        titre = info["titre"].replace(" · ", " - ")
        aujourdhui = f"{date.today():%Y-%m-%d}"
        lignes = [f"- {e['date'][:10] or aujourdhui} · {titre} · {e['texte']}" for e in info["registre"]] \
            or [f"- {aujourdhui} · {titre} · Terminée et validée."]
        historique = self.resoudre(f"{info['niveau']}/{t['historique']}".lstrip("/"))
        with self.verrou:
            ancien = historique.read_text("utf-8") if historique.exists() else \
                "# Historique\n\nLignes faites, datées, jamais effacées ni modifiées.\n\n"
            base = ancien.rstrip("\n")
            saut = "\n" if base.rsplit("\n", 1)[-1].startswith("- ") else "\n\n"     # liste séparée du texte
            self._ecrire(historique, base + saut + "\n".join(lignes) + "\n")
            archive = None
            if t.get("archives"):
                source = self.resoudre(ident)
                dossier = self.resoudre("/".join(x for x in (
                    t["archives"].replace("{annee}", f"{date.today():%Y}"), info["niveau"]) if x))
                dossier.mkdir(parents=True, exist_ok=True)
                cible, n = dossier / source.name, 1
                while cible.exists():
                    n += 1
                    cible = dossier / f"{source.stem}-{n}{source.suffix}"
                shutil.move(str(source), cible)
                archive = self.rel(cible)
                self._cache_taches.pop(ident, None)
                self.invalider()
        return {"historique": self.rel(historique), "lignes": len(lignes), "archive": archive}

    def registre(self, ident: str, texte_action: str, auteur: str = "moi"):
        ident = self.id_tache(ident)
        with self.verrou:
            p, texte, _ = self._lire(ident)
            self._ecrire(p, fmr.ajouter_registre(texte, texte_action, auteur,
                                                 self.cfg["taches"]["section_registre"]))

    def dossier_taches(self, niveau: str) -> Path:
        """Dossier où créer une tâche du niveau (existant de préférence)."""
        base = self.resoudre(niveau)
        self.adopter(niveau)
        if self.rel(base) == "" and self._transverses:
            return self.resoudre(sorted(self._transverses)[0])
        for e in os.scandir(base):
            if e.is_dir() and e.name.lower() in self._noms_taches:
                return Path(e.path)
        return base / self.cfg["taches"]["dossiers"][0]

    def _niveau_de_rangement(self, niveau: str) -> str:
        """Une tâche sans projet attend dans le niveau de capture : la racine n'en porte aucune."""
        capture = self.cfg["taches"].get("capture", "").strip("/")
        if capture and (niveau == capture or self.rel(self.resoudre(niveau)) == ""):
            self.resoudre(capture).mkdir(exist_ok=True)
            return capture
        return niveau

    def deplacer_tache(self, ident: str, niveau: str) -> dict[str, str]:
        """Change une tâche de niveau, avec ses sous-tâches rangées au même endroit : {ancien: nouveau}.

        Seul l'emplacement change ici : l'appelant fait suivre les liens (`rangement.suivre_liens`). Le lien de parenté tient au nom du fichier.
        """
        with self.verrou:
            ident = self.id_tache(ident)
            self.invalider()
            taches = self.scanner()["taches"]
            origine = taches[ident]["niveau"]
            d = self.dossier_taches(self._niveau_de_rangement(niveau))
            lot = [ident]
            for x in lot:
                lot += [i for i, f in taches.items() if f["parent"] == x and f["niveau"] == origine and i not in lot]
            vers = {x: d / os.path.basename(x) for x in lot}
            if d == self.resoudre(ident).parent:
                raise Erreur("la tâche est déjà rangée là")
            pris = [p.name for p in vers.values() if p.exists()]
            if pris:
                raise Conflit(f"une tâche du même nom y existe déjà : {pris[0]}")
            d.mkdir(exist_ok=True)
            for x, p in vers.items():
                plateforme.renommer(self.resoudre(x), p)
                self._cache_taches.pop(x, None)
            self.invalider()
            return {x: self.rel(p) for x, p in vers.items()}

    def creer_tache(self, niveau: str, titre: str, corps: str = "", fini: list[str] | None = None,
                    etapes: list[str] | None = None, **champs) -> dict:
        titre = " ".join((titre or "").split())
        if not titre:
            raise Erreur("titre requis")
        t = self.cfg["taches"]
        champs.setdefault("statut", t["roles"]["defaut"])
        poses = self._valider_champs(champs)
        niveau = self._niveau_de_rangement(niveau)
        with self.verrou:
            d = self.dossier_taches(niveau)
            d.mkdir(exist_ok=True)
            base = f"{date.today():%Y-%m-%d}-{slug(titre)}"
            p, n = d / f"{base}.md", 1
            while p.exists():
                n += 1
                p = d / f"{base}-{n}.md"
            fm = {k: str(v).replace("{date}", f"{date.today():%Y-%m-%d}") for k, v in t["gabarit"].items()}
            cle_statut = t["champ_statut"]       # le statut d'abord : c'est la première chose qu'on lit
            fm.update({k: v for k, v in sorted(poses.items(), key=lambda x: x[0] != cle_statut) if v is not None})
            entete = "---\n" + "".join(f"{k}: {fmr._formater(v)}".rstrip() + "\n"
                                        for k, v in fm.items()) + "---\n"
            self._ecrire(p, entete + "\n" + structure.squelette(titre, corps, fini, etapes))
        return self.tache(self.rel(p))

    # --- Notes ---------------------------------------------------------

    def _note(self, rel: str) -> str:
        if not rel.endswith(".md"):
            raise Erreur("une note est un fichier .md")
        return rel

    def note(self, rel: str) -> dict:
        p, texte, mtime = self._lire(self._note(rel))
        return {"chemin": self.rel(p), "titre": p.stem, "contenu": texte, "mtime": mtime}

    def ecrire_note(self, rel: str, contenu: str, mtime: str) -> dict:
        with self.verrou:
            p, _, actuel = self._lire(self._note(rel))
            if str(mtime) != actuel:
                raise Conflit("la note a été modifiée entre-temps ; rechargez avant d'enregistrer")
            self._ecrire(p, contenu)
            return {"mtime": self._jeton(contenu)}

    def creer_note(self, dossier: str, titre: str, contenu: str = "") -> dict:
        titre = " ".join((titre or "").split())
        if not titre:
            raise Erreur("titre requis")
        d = self.resoudre(dossier)
        self.adopter(dossier)
        p = d / f"{slug(titre)}.md"
        with self.verrou:
            if p.exists():
                raise Conflit(f"une note porte déjà ce nom : {self.rel(p)}")
            self._ecrire(p, f"---\ntype: note\ncreated: {date.today():%Y-%m-%d}\n---\n\n"
                            f"# {titre}\n\n{contenu.strip()}\n".rstrip("\n") + "\n")
        return {"chemin": self.rel(p)}

    def creer_lien(self, dossier: str, titre: str, adresse: str) -> dict:
        """Un site rangé comme un fichier : listé, favori, déplacé, supprimé comme un document."""
        titre = " ".join((titre or "").split())
        if not titre:
            raise Erreur("titre requis")
        adresse = adresse_web(adresse)
        if not adresse:
            raise Erreur("adresse de site attendue, commençant par https:// ou http://")
        d = self.resoudre(dossier)
        self.adopter(dossier)
        p = d / f"{slug(titre)}.url"
        with self.verrou:
            if p.exists():
                raise Conflit(f"un lien porte déjà ce nom : {self.rel(p)}")
            self._ecrire(p, f"[InternetShortcut]\nURL={adresse}\n")
        return {"chemin": self.rel(p), "lien": adresse}

    # --- Documents -----------------------------------------------------

    def documents(self, rel: str, sous: str = "", limite: int = 2000) -> dict:
        """Documents d'un niveau, un dossier à la fois : nom, source, lien d'ouverture.

        Les racines miroir sont servies depuis l'index (instantané) ; un dossier que l'index
        ne connaît pas encore est lu sur place. Un sous-dossier qui est un niveau du cerveau
        n'est pas listé : il a ses propres documents.
        """
        base = self.resoudre(rel)
        rel = self.rel(base)
        sous = (sous or "").strip("/")
        courant = f"{rel}/{sous}".strip("/")
        self.resoudre(courant)
        docs, dossiers, noms, vus = [], [], set(), set()

        def dossier(nom: str, source: str):
            local = self.racine / courant / nom
            niveau = nom.lower() in self._noms_taches or (not sous and local.is_dir())
            if source != "cerveau" and not niveau and not nom.startswith(".") and nom not in vus:
                vus.add(nom)
                dossiers.append({"nom": nom, "sous": f"{sous}/{nom}".strip("/"),
                                 "niveau": self.dossier_en_ligne(f"{courant}/{nom}".strip("/"))})

        def document(nom, source, racine_rel, taille=None, modifie=None, url=None):
            if nom in noms or nom.startswith(".") or nom.endswith(".md") or len(docs) >= limite:
                return
            noms.add(nom)
            docs.append({"nom": nom, "chemin": f"{racine_rel}/{nom}".strip("/"), "source": source,
                         "taille": taille, "modifie": modifie, "url": url})
            if source == "cerveau" and nom.lower().endswith(".url"):    # en ligne, le lire coûterait une seconde
                lien = adresse_du_lien(self.racine / racine_rel / nom)
                docs[-1].update(lien=lien, url=lien or None)

        def lire_sur_place(racine: Path, source: str):
            d = self.resoudre(courant, racine)
            if not d.is_dir():
                return
            try:
                entrees = sorted(os.scandir(d), key=lambda e: e.name.lower())
            except OSError:
                return
            for e in entrees:
                if e.is_dir(follow_symlinks=False):
                    dossier(e.name, source)
                elif e.is_file():
                    document(e.name, source, courant)
        if not sous:
            lire_sur_place(self.racine, "cerveau")
        for i, miroir in enumerate(self.miroirs):
            source = f"miroir:{i}"
            if self.index.connu(i, courant):
                for nom in self.index.sous_dossiers(i, courant):
                    dossier(nom, source)
                for nom, ident in self.index.fichiers(i, courant):
                    document(nom, source, courant, url=self.index.url(i, ident))
            else:
                lire_sur_place(miroir, source)
        dossiers.sort(key=lambda d: d["nom"].lower())
        return {"sous": sous, "dossiers": dossiers, "documents": docs,
                "niveau": courant in self.scanner()["niveaux"] or self.dossier_en_ligne(courant)}

    EXECUTABLES = (".desktop", ".sh", ".bash", ".py", ".pl", ".rb", ".run", ".appimage", ".exe", ".bat",
                   ".cmd", ".jar", ".deb", ".rpm")

    def rel_document(self, rel: str, source: str) -> str:
        """Chemin relatif d'un document, tel que le classement des fichiers l'attend."""
        if source == "poste":
            return rel
        return plateforme.relatif(self.fichier(rel, source), self._racine_de(source))

    def _racine_de(self, source: str) -> Path:
        """Liste fermée : une source inconnue n'est jamais prise pour le cerveau."""
        if source == "cerveau":
            return self.racine
        m = re.fullmatch(r"miroir:(\d{1,3})", source) if isinstance(source, str) else None
        if not m or int(m[1]) >= len(self.miroirs):
            raise Erreur("source inconnue")
        return self.miroirs[int(m[1])]

    def garde_ecriture(self, rel: str, source: str, confirmer: bool):
        """Une donnée protégée ne s'écrit que sur confirmation explicite ; un dossier cité, jamais."""
        if source == "poste":
            raise Interdit("hors du cerveau, un fichier se lit mais ne s'écrit pas")
        if self.classe(self.rel_document(rel, source))["protege"] and not confirmer:
            raise Confirmation("fichier protégé : confirmation requise pour l'enregistrer")

    def ecrire_texte(self, rel: str, source: str, texte: str, mtime: str, confirmer: bool = False) -> dict:
        from . import apercu
        p = self.fichier(rel, source)
        self.garde_ecriture(rel, source, confirmer)
        with self.verrou:
            actuel = apercu.texte(p)
            if actuel["tronque"]:
                raise Erreur("fichier trop volumineux pour être modifié dans l'application")
            if str(mtime) != actuel["mtime"]:
                raise Conflit("le fichier a été modifié entre-temps ; rechargez avant d'enregistrer")
            ecrit = self._ecrire(p, texte)
        return {"mtime": apercu.jeton(ecrit.encode("utf-8"))}

    def ouvrir(self, rel: str, source: str = "cerveau", editeur: bool = False) -> dict:
        """Ouvre un document dans l'application par défaut du poste, ou dans son éditeur. Jamais un exécutable."""
        p = self.fichier(rel, source)
        if self.executable(p, droits=source == "cerveau"):
            raise Interdit("ce type de fichier ne s'ouvre pas depuis l'application")
        self.lancer_ouverture(p, "editer_pdf" if editeur and p.suffix.lower() == ".pdf" else "ouvrir")
        return {"ok": True}

    def executable(self, p: Path, droits: bool = True) -> bool:
        """`droits` : tenir compte du droit d'exécution (un miroir monté peut le donner à tout fichier)."""
        if p.suffix.lower() in self.EXECUTABLES + plateforme.executables():
            return True
        return droits and not plateforme.WINDOWS and os.access(p, os.X_OK)      # Windows le dit de tout fichier

    def lancer_ouverture(self, p: Path, reglage: str = "ouvrir"):
        modele = self.cfg["cerveau"][reglage]
        cible = str(p)
        if p.suffix.lower() == ".url" and p.is_file():
            cible = adresse_du_lien(p)
            if not cible:
                raise Erreur("ce lien ne contient pas d'adresse de site")
        commande = [a.replace("{chemin}", cible) for a in modele]
        try:
            if not commande:
                plateforme.ouvrir_associe(cible)
                return
            plateforme.lancer(commande, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
        except OSError as e:
            raise Erreur(f"ouverture impossible : {e}")

    def fichier(self, rel: str, source: str = "cerveau") -> Path:
        if source == "poste":
            return self.poste.fichier(rel)
        racine = self._racine_de(source)
        p = self.resoudre(rel, racine)
        if not p.is_file():
            raise Introuvable(f"fichier introuvable : {rel}")
        return p

    # --- Recherche -----------------------------------------------------

    def recherche(self, q: str, limite: int = 30) -> dict:
        q = (q or "").strip().lower()
        if len(q) < 2:
            return {"taches": [], "notes": []}
        scan = self.scanner()
        mots = q.split()
        ok = lambda s: all(m in s for m in mots)
        taches = [t for t in scan["taches"].values() if ok((t["titre"] + " " + t["id"]).lower())]
        taches.sort(key=lambda t: (t["groupe"] == "clos", t["modifie"]), reverse=False)
        notes, vus = [], set()
        for n in scan["niveaux"].values():
            for c, _ in n["notes"]:
                if ok(c.lower()):
                    notes.append({"chemin": c, "titre": Path(c).stem})
                    vus.add(c)
        if len(notes) < limite and shutil.which("rg"):
            try:
                r = plateforme.run(["rg", "-l", "-i", "-F", "--max-count", "1", "-g", "*.md", "--", q, "."],
                                   cwd=self.racine, capture_output=True, text=True, timeout=5)
                for c in r.stdout.splitlines():
                    c = plateforme.barres(c).removeprefix("./")
                    if c not in vus and c not in scan["taches"] and not any(
                            self._ignore(part, "") for part in c.split("/")):
                        notes.append({"chemin": c, "titre": Path(c).stem})
            except (OSError, subprocess.TimeoutExpired):
                pass
        return {"taches": taches[:limite], "notes": notes[:limite]}

    # --- Classement des fichiers ---------------------------------------

    def classe(self, rel: str) -> dict:
        nom = os.path.basename(rel).lower()
        h = self.cfg["hygiene"]
        return {"ephemere": any(fnmatch.fnmatch(nom, m.lower()) for m in h["ephemeres"]),
                "protege": any(fnmatch.fnmatch(rel, m) or fnmatch.fnmatch(nom, m.lower())
                               for m in h["proteges"])}
