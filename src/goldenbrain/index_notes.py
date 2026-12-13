"""Index des notes en mémoire (lot 6) : recherche plein texte, résolution, liens entrants.

Rôle : savoir quels fichiers existent (pour résoudre les liens), retrouver une note par mots,
lister ses liens entrants. Distinct de `Vault.index` (tâches), qu'il n'alourdit pas.
Frontières : lecture seule ; appelé hors de la boucle d'événements (`asyncio.to_thread`) ;
n'écrit rien ; ne relit que les fichiers dont (mtime_ns, taille) a changé.
Invariants portés : INV-NOTE-1 (aucun lien symbolique ni jonction suivi au balayage ; dossiers
exclus ignorés), INV-NOTE-4 (mentions non liées), INV-GRAPHE-1 (`generation` avance à chaque
changement de l'index : le graphe en cache se périme).
"""

from __future__ import annotations

import os
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import fiches
from .notes import cibles, cle_nom, exclu, iso, liens_bruts, meta_rapide, nom_de, resoudre

INDEXED_SIZE = 2_000_000  # au-delà, seul le début d'une note est indexé (mémoire bornée)
COMBINANTS = re.compile("[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]")
TERMS = re.compile(r'"([^"]+)"|(\S+)')
# Tags du frontmatter, lus sur le texte normalisé (minuscules, sans accents) : liste en ligne ou bloc.
TAGS = re.compile(r"^tags:[ \t]*(?:\[([^\]\n]*)\]|\n((?:[ \t]*- [^\n]*\n)+))", re.M)
MENTION_MIN = 4  # un titre plus court (« IA », « Note ») se trouverait partout


def normaliser(text: str) -> str:
    """Sans casse ni accents ; garde les sauts de ligne (numéros de ligne des extraits)."""
    return COMBINANTS.sub("", unicodedata.normalize("NFKD", text.casefold()))


def _tags(text: str) -> tuple[str, ...]:
    head = text.removeprefix(fiches.BOM)
    fin = head.find("\n---", 3) if head.startswith("---") else -1
    if fin < 0 or not (m := TAGS.search(head, 0, fin + 1)):
        return ()
    if m.group(1) is not None:
        brut = m.group(1).split(",")
    else:
        brut = [x.strip().removeprefix("-") for x in m.group(2).splitlines()]
    return tuple(t for x in brut if (t := x.strip().strip("\"'#")))


@dataclass(slots=True)
class Entry:
    key: tuple[int, int]          # (mtime_ns, taille)
    title: str
    type: str
    header: str                   # titre et nom normalisés
    text: str                    # contenu normalisé
    liens: tuple[str, ...]        # cibles des liens sortants


class IndexNotes:
    def __init__(self, root: Path, motifs: list[str], ttl_s: float = 5):
        self.root = Path(root).resolve()
        self.motifs = list(motifs)
        self.ttl_s = ttl_s
        self.notes: dict[str, Entry] = {}
        self.others: dict[str, int] = {}            # fichiers non-md : chemin -> taille
        self.paths: dict[str, str] = {}           # minuscules -> chemin (notes et fichiers)
        self.by_name: dict[str, set[str]] = {}      # cle_nom -> chemins
        self.cited: dict[str, set[str]] = {}        # cle_nom d'une cible -> notes qui la citent
        self.relus = 0                              # notes relues depuis le disque (mesure)
        self.generation = 0                         # INV-GRAPHE-1 : avance à chaque changement
        self.swept_at: float | None = None
        # Ordre de prise : `_balayage` puis `_verrou`. Le balayage disque se fait hors de
        # `_verrou` : un listage n'attend jamais un rafraîchissement, seulement la construction.
        self._lock = threading.RLock()
        self._sweep_lock = threading.Lock()
        self._en_fond = False

    # --- tenue de l'index -------------------------------------------------------------------
    def _stale(self) -> bool:
        return self.swept_at is None or time.monotonic() - self.swept_at >= self.ttl_s

    def expire(self) -> None:
        """Après un déplacement de dossiers : le prochain accès rebalaye (incrémental)."""
        self.swept_at = None

    def ensure(self) -> None:
        """Balayage incrémental si l'index n'existe pas ou date de plus de `ttl_s`."""
        if self._stale():
            self.refresh(if_stale=True)

    def start(self) -> None:
        """Construction initiale en fond, dès le démarrage du serveur."""
        self._en_fond = True
        threading.Thread(target=self._fond, daemon=True, name="index-notes").start()

    def ensure_without_waiting(self) -> None:
        """N'attend que la construction initiale ; un index périmé se rafraîchit en fond."""
        if self.swept_at is None:
            self.refresh(if_stale=True)
        elif self._stale() and not self._en_fond:
            self._en_fond = True
            threading.Thread(target=self._fond, daemon=True, name="index-notes").start()

    def _fond(self) -> None:
        try:
            self.refresh(if_stale=True)
        finally:
            self._en_fond = False

    def refresh(self, if_stale: bool = False) -> None:
        with self._sweep_lock:
            if if_stale and not self._stale():
                return  # un autre fil vient de le faire pendant l'attente
            notes, others = self._sweep()
            with self._lock:
                for rel in [r for r in self.notes if r not in notes]:
                    self._remove(rel)
                for rel in [r for r in self.others if r not in others]:
                    self._remove_file(rel)
                for rel, size in others.items():
                    if rel not in self.others:
                        self._register(rel)
                    self.others[rel] = size
                changes = [r for r, key in notes.items()
                           if (e := self.notes.get(r)) is None or e.key != key]
            # Lectures en parallèle : l'antivirus inspecte chaque ouverture (≈ 7 ms à froid).
            with ThreadPoolExecutor(16) as pool:
                for rel, read in zip(changes, pool.map(self._charger, changes)):
                    with self._lock:
                        self._index_note(rel, read)
            self.swept_at = time.monotonic()

    def maj(self, rel: str) -> None:
        """Après une écriture de GoldenBrain : l'index suit tout de suite, sans balayage."""
        if self.swept_at is None:
            self.refresh(if_stale=True)
            return
        read = self._charger(rel) if (self.root / rel).is_file() else None
        with self._lock:
            if read is not None or rel in self.notes:
                self._index_note(rel, read)

    def _sweep(self) -> tuple[dict[str, tuple[int, int]], dict[str, int]]:
        notes, others = {}, {}
        pile = [(self.root, "")]
        while pile:
            dossier, prefix = pile.pop()
            try:
                entries = list(os.scandir(dossier))
            except OSError:
                continue
            for e in entries:
                rel = prefix + e.name
                # INV-NOTE-1 : jamais de lien symbolique ni de jonction suivi, ni de dossier exclu.
                if e.is_symlink() or e.is_junction() or exclu(rel, self.motifs):
                    continue
                if e.is_dir():
                    pile.append((Path(e.path), rel + "/"))
                elif e.is_file():
                    st = e.stat()
                    if e.name.lower().endswith(".md"):
                        notes[rel] = (st.st_mtime_ns, st.st_size)
                    else:
                        others[rel] = st.st_size
        return notes, others

    def _register(self, rel: str) -> None:
        self.paths[rel.lower()] = rel
        self.by_name.setdefault(cle_nom(rel), set()).add(rel)

    def _remove_file(self, rel: str) -> None:
        self.others.pop(rel, None)
        self.paths.pop(rel.lower(), None)
        self.by_name.get(cle_nom(rel), set()).discard(rel)

    def _remove(self, rel: str) -> None:
        self.generation += 1
        e = self.notes.pop(rel, None)
        self.paths.pop(rel.lower(), None)
        self.by_name.get(cle_nom(rel), set()).discard(rel)
        for target in e.liens if e else ():
            self.cited.get(cle_nom(target), set()).discard(rel)

    def _charger(self, rel: str) -> tuple[os.stat_result, str] | None:
        p = self.root / rel
        try:
            return p.stat(), fiches.lire(p)[:INDEXED_SIZE]
        except OSError:
            return None

    def _index_note(self, rel: str, read: tuple[os.stat_result, str] | None) -> None:
        if read is None:
            self._remove(rel)
            return
        st, text = read
        self.relus += 1
        self._remove(rel)
        name = nom_de(rel)
        title, type_ = meta_rapide(text, name)
        liens = tuple(cibles(text))
        self.notes[rel] = Entry((st.st_mtime_ns, st.st_size), title, type_,
                                 normaliser(f"{title}\n{name}"), normaliser(text), liens)
        self._register(rel)
        for target in liens:
            if target:
                self.cited.setdefault(cle_nom(target), set()).add(rel)

    # --- lecture ----------------------------------------------------------------------------
    def resolve(self, target: str, since: str | None) -> str | None:
        with self._lock:
            return resoudre(target, since, self.paths, self.by_name)

    def _resolve_link(self, target: str, since: str) -> str | None:
        return resoudre(target, since, self.paths, self.by_name)

    def _excerpt(self, src: str, rel: str) -> str:
        """Ligne du lien dans la source, relue à la demande (l'index ne garde que les cibles)."""
        try:
            text = fiches.lire(self.root / src)
        except OSError:
            return ""
        return next((x[6] for x in liens_bruts(text) if self._resolve_link(x[2], src) == rel), "")

    def entries(self) -> list[tuple[str, Entry]]:
        """Instantané (chemin, entrée) : le rapprochement des notes se calcule hors du verrou."""
        with self._lock:
            return list(self.notes.items())

    def citing(self, rel: str) -> set[str]:
        """Notes dont un lien porte le nom de `rel` (candidates à un renommage)."""
        with self._lock:
            return set(self.cited.get(cle_nom(rel), ()))

    def ref(self, rel: str) -> dict | None:
        e = self.notes.get(rel)
        if e is None:
            return None
        return {"chemin": rel, "nom": nom_de(rel), "titre": e.title, "type": e.type,
                "maj": iso(e.key[0])}

    def entrants(self, rel: str) -> list[dict]:
        with self._lock:
            sortie = []
            for src in sorted(self.cited.get(cle_nom(rel), ())):
                if src == rel:
                    continue
                e = self.notes[src]
                if any(cle_nom(c) == cle_nom(rel) and self._resolve_link(c, src) == rel for c in e.liens):
                    sortie.append({"chemin": src, "titre": e.title, "extrait": self._excerpt(src, rel)})
            return sortie

    def mentions(self, rel: str, limit: int = 30) -> list[dict]:
        """INV-NOTE-4 : notes qui écrivent le titre de `rel` (mot entier, sans casse ni accents)
        sans le lier ; jamais la note elle-même ni une note qui la lie déjà."""
        with self._lock:
            e = self.notes.get(rel)
            if e is None:
                return []
            terms = {normaliser(e.title).strip()}
            if nom_de(rel) != "contexte":  # « contexte » est le nom de toutes les fiches de projet
                terms.add(normaliser(nom_de(rel)).strip())
            terms = {t for t in terms if len(t) >= MENTION_MIN}
            motifs = [re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)") for t in terms]
            linked = {s for s in self.cited.get(cle_nom(rel), ())
                     if any(self._resolve_link(c, s) == rel for c in self.notes[s].liens)}
            found = []
            for src, s in self.notes.items():
                if src == rel or src in linked or not any(t in s.text for t in terms):
                    continue
                if m := next((m for p in motifs if (m := p.search(s.text))), None):
                    found.append((src, s.title, s.text.count("\n", 0, m.start()) + 1))
        found.sort()
        sortie = []
        for src, title, n in found[:limit]:
            try:  # texte d'origine relu pour l'affichage seulement
                brut = fiches.lire(self.root / src).removeprefix(fiches.BOM).split("\n")
            except OSError:
                continue
            sortie.append({"chemin": src, "titre": title,
                           "extrait": brut[n - 1].strip()[:200] if n <= len(brut) else ""})
        return sortie

    def for_graph(self) -> list[tuple[str, str, str, int, tuple[str, ...], tuple[str, ...]]]:
        """(chemin, titre, type, mtime_ns, tags, cibles de notes résolues) de chaque note."""
        with self._lock:
            sortie = []
            for rel, e in self.notes.items():
                targets = {c for x in e.liens if x and (c := self._resolve_link(x, rel)) and c in self.notes
                           and c != rel}
                sortie.append((rel, e.title, e.type, e.key[0], _tags(e.text), tuple(sorted(targets))))
            return sortie

    def count(self) -> dict[str, int]:
        """Nombre de notes par dossier, récursif (clé "" = tout le vault)."""
        with self._lock:
            counts: dict[str, int] = {}
            for rel in self.notes:
                parts = rel.split("/")[:-1]
                for i in range(len(parts) + 1):
                    k = "/".join(parts[:i])
                    counts[k] = counts.get(k, 0) + 1
            return counts

    def search(self, q: str, limit: int = 30, dossier: str = "") -> list[dict]:
        terms = [normaliser(a or b).strip() for a, b in TERMS.findall(q)]
        terms = [t for t in terms if t]
        if not terms:
            return []
        prefix = dossier + "/" if dossier else ""
        found = []
        with self._lock:
            for rel, e in self.notes.items():
                if not rel.startswith(prefix):
                    continue
                path = normaliser(rel)
                score = 0
                for t in terms:
                    corps = min(e.text.count(t), 5)
                    weight = 10 * (t in e.header) + 3 * (t in path) + corps
                    if not weight:
                        break
                    score += weight
                else:
                    found.append((-score, rel, e))
        found.sort(key=lambda x: (x[0], x[1]))
        return [{"chemin": rel, "titre": e.title, "extraits": self._excerpts(rel, e, terms),
                 "score": -s} for s, rel, e in found[:limit]]

    def _excerpts(self, rel: str, e: Entry, terms: list[str]) -> list[dict]:
        lines: list[int] = []
        for t in terms:
            debut = 0
            while len(lines) < 3 and (i := e.text.find(t, debut)) >= 0:
                n = e.text.count("\n", 0, i) + 1
                if n not in lines:
                    lines.append(n)
                debut = e.text.find("\n", i) + 1 or len(e.text)
        if not lines:
            return []
        try:  # le texte d'origine (accents, casse) est relu pour l'affichage seulement
            brut = fiches.lire(self.root / rel).removeprefix(fiches.BOM).split("\n")
        except OSError:
            return []
        return [{"ligne": n, "texte": brut[n - 1].strip()[:200]}
                for n in sorted(lines) if n <= len(brut)]
