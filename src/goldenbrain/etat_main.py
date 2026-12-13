"""Lecture « à qui est la main » : quatre états, calculés par-dessus les statuts du vault.

Rôle : dire, pour une tâche, qui doit agir — `ia` (un agent travaille), `file` (elle attend son tour, avec le
motif et la reprise), `humain` (une action est nécessaire, en une phrase et avec le geste pour la faire) ou
`termine`. Une lecture seule : les statuts du vault (a-faire, en-cours, retour, bloque, fait…) restent la donnée
de fond, rien n'est migré ni écrit. Sert la pastille de l'en-tête, l'arbre, les listes, les trois compteurs
« À moi » (à valider, questions, à faire par vous) et le rapport de reprise de l'existant.
Frontières : lecture du moteur et du vault ; ne lance aucun tour et n'écrit rien (le renvoi à l'IA est
`attente_muette`) ; la conversation d'un conteneur (INV-PILOTAGE-1) n'a pas de lecture (None).
Invariants portés : INV-MAIN-1 (quatre états et pas un de plus, motif et geste dits), INV-MAIN-4 (« À moi » =
les tâches en `humain` hors « à confier », en trois catégories), INV-MAIN-6 (une tâche permanente ou un groupe
sans travail propre est « terminé pour l'instant », jamais une alerte ; un groupe dit ses enfants), INV-MAIN-7
(l'exécutant humain d'une tâche : « à faire par vous », « Confier à l'IA » jamais suggéré), INV-WORKFLOW-3 (« En
attente de validation par … » : attente nommée ; plafond de refus : à regarder), INV-MAIN-8 (unité détachée qui réveillera la tâche par `orch dire` :
attente nommée, en file).
"""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from . import attendu, attente_detachee, decisions, depot, echecs, langues, liens, reseau, temps, workflow
from .vault import Tache

ETATS = ("ia", "file", "humain", "termine")
FERMEES = ("cloture", "abandonne")
SANS_FIN = ("permanente", "recurrente", "routine")  # INV-EXEC-7 : une tâche qui ne se termine jamais n'attend personne
LIBRES = ("a-faire", "en-cours", "confier-agent")  # statuts où l'absence de travail propre n'est pas une demande
CATEGORIES = {"valider": "valider", "repondre": "question", "lever": "question", "confier": "confier"}  # le reste : « à faire »
DEMARCHES = ("avocat", "banque", "bancaire", "notaire", "huissier", "appeler", "telephoner", "rendez vous", "rdv", "signer",
             "signature", "recontacter")  # une démarche que l'IA ne fait pas à la place de l'utilisateur (INV-MAIN-7)


class Contexte:
    """Données du poste lues une fois pour toute une série de tâches (arbre, compteur, rapport)."""

    def __init__(self, moteur):
        self.m = moteur
        self.taches = moteur.vault.index()[0]
        self.enfants: dict[str, list[str]] = defaultdict(list)
        for k, t in self.taches.items():
            if p := t.parent_brut:
                self.enfants[p].append(k)
        routines = getattr(moteur, "routines", None)
        self.routines = routines._routines() if routines else {}
        self._etat: dict[str, str] = {}
        self._lu: dict[str, dict | None] = {}
        self._syn: dict[str, dict] = {}
        # Une tâche que d'autres alimentent (l'intégration) ne se termine jamais : INV-LIEN-2.
        self.alimentees = {c for t in self.taches.values() for c in liens.ids(t.fm, "alimente")}

    def etat(self, ident: str) -> str:
        if ident not in self._etat:
            self._etat[ident] = self.m.etat_de(ident)
        return self._etat[ident]

    def sans_fin(self, t: Tache) -> bool:
        return str(t.fm.get("nature") or "") in SANS_FIN or t.id in self.alimentees

    def synthese(self, m, ident: str) -> dict:
        """Ce que ses descendants attendent : `humain` (à vous, hors « à confier ») et `ia` (à l'IA : travaille, file, à confier)."""
        if ident in self._syn:
            return self._syn[ident]
        n = self._syn[ident] = {"humain": 0, "ia": 0}  # posé d'abord : un cycle de parenté ne boucle pas
        for k in self.enfants.get(ident, ()):
            e = lire(m, self.taches[k], self)
            if not e:
                continue
            if e["motif"] == "groupe":
                for c, v in self.synthese(m, k).items():
                    n[c] += v
            elif e["cle"] == "humain" and e["categorie"] != "confier":
                n["humain"] += 1
            elif e["cle"] in ("ia", "file") or e["categorie"] == "confier":
                n["ia"] += 1
        return n

    def travaille_sous(self, ident: str) -> list[str]:
        """Sous-tâches dont un agent travaille ou dont le tour attend : l'agent de la mère les attend."""
        return [k for k in self.enfants.get(ident, ()) if self.etat(k) in ("en_cours", "en_file")]


def _etat(cle: str, motif: str, phrase: str, geste: str = "", reprise: str = "", muette: bool = False) -> dict:
    return {"cle": cle, "motif": motif, "phrase": " ".join(phrase.split()), "geste": geste,
            "reprise": reprise, "muette": muette, "categorie": "", "libelle": "", "suggere": True, "depuis": ""}


def _norme(texte: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFD", texte.casefold()).encode("ascii", "ignore").decode()).strip()


def a_faire_par_vous(t: Tache) -> bool:
    """INV-MAIN-7 : l'exécutant est l'utilisateur — posé (`executant: humain`), ou une démarche (avocat, banque,
    appel, rendez-vous, signature) jamais lancée, sauf `executant: ia`. `decideur` ne dit rien ici : il porte presque
    toutes les tâches, y compris celles que l'IA fait seule."""
    qui = str(t.fm.get("executant") or "").strip().lower()
    if qui:
        return qui == "humain"
    return t.statut == "a-faire" and not t.fm.get("session") and any(f" {m}" in _norme(t.titre) for m in DEMARCHES)


def _premiere_phrase(texte, n: int = 220) -> str:
    texte = " ".join(str(texte or "").split())
    return texte if len(texte) <= n else texte[:n - 1].rstrip() + "…"


def livraison_a_integrer(m, ctx: Contexte, t: Tache) -> bool:
    """Livrée sur une branche et reliée (`alimente`) à la tâche d'intégration de son projet : elle appartient
    à cette tâche, pas à l'humain (INV-INTEG-2). Un lien seulement proposé ne compte pas."""
    if not t.fiche.get("resultat") and not t.fiche.get("fait"):
        return False
    cible = depot.integration(m.vault, t.id)
    return bool(cible and cible in ctx.taches and cible != t.id and cible in liens.ids(t.fm, "alimente")
                and m.vault.ouverte(ctx.taches[cible]))


def en_attente_legitime(m, ctx: Contexte, t: Tache) -> dict | None:
    """Une tâche `en-cours` sans agent qui attend pourtant quelque chose de nommé : sous-tâche, prérequis,
    réveil, routine, report, unité détachée (INV-MAIN-8). None si rien n'explique l'attente (= attente muette)."""
    if (att := m.attente_prerequis(t.id)):
        return _etat("file", "dependance", langues.t("serveur.main.file_dependance", titres=", ".join(p["titre"] for p in att)))
    if (w := workflow.de(m)) and (par := w.attente_controle(t.id)):  # INV-WORKFLOW-3 : attente nommée
        return _etat("file", "dependance", langues.t("serveur.main.file_controle", titres=", ".join(par)))
    if (dem := m.task_requests.expected_from(t.id)):  # INV-DEMANDE-3 : une demande ouverte est une attente nommée
        return _etat("file", "dependance", langues.t("serveur.demandes.file", vers=", ".join(dem)))
    if (actives := ctx.travaille_sous(t.id)):
        return _etat("file", "dependance", langues.t("serveur.main.file_enfants", titres=", ".join(ctx.taches[k].titre for k in actives[:3])))
    if pause := m.pause_de(t.id):
        return _etat("file", "quota", pause, reprise=pause)
    if t.id in ctx.routines:
        p = m.routines.public(t.id, ctx.routines[t.id])
        return _etat("file", "horaire", langues.t("serveur.main.file_routine", quand=(p.get("prochaine") or "—").replace("T", " ")),
                     reprise=p.get("prochaine") or "")
    if temps.reportee(t):
        return _etat("file", "horaire", langues.t("serveur.main.file_report", date=str(t.fm.get("reporte_jusqu_au") or "")),
                     reprise=str(t.fm.get("reporte_jusqu_au") or ""))
    if (nom := attente_detachee.reconnue(t.fiche)):  # INV-MAIN-8 : unité détachée qui réveillera la tâche par `orch dire`
        return _etat("file", "detachee", langues.t("serveur.main.file_detachee", attente=_premiere_phrase(nom, 160)))
    return None


def _question(m, t: Tache, profond: bool) -> str:
    q, _ = decisions.question_de(t)
    if not q and profond:
        q = decisions._depuis_journaux(m, t.id)
    return q


def _en_file(m, t: Tache) -> dict:
    ident = t.id
    if att := m.attente_prerequis(ident):
        return _etat("file", "dependance", langues.t("serveur.main.file_dependance", titres=", ".join(p["titre"] for p in att)))
    if poste := m.attente_poste(ident):
        return _etat("file", "poste", langues.t("serveur.main.file_poste", titre=poste["titre"]))
    vigie = getattr(m, "vigie", None)  # branchée par creer_app ; absente d'un moteur nu
    raison, c = (vigie.raison_attente(ident) if vigie else "") or "", m._sem
    quota = echecs.est_quota(str(t.fm.get("echec_tour") or ""))
    motif = ("quota" if quota else "memoire" if c.regule() and (c.pauses or c.depasse(c.mesure))
             else "simultanes" if c.pris >= c.limite() else "file")
    return _etat("file", motif, langues.t("serveur.main.file_motif", raison=raison or langues.t("serveur.vigie.demarrage_imminent")),
                 reprise=raison if quota else "")


def lire(m, t: Tache, ctx: Contexte | None = None, profond: bool = False) -> dict | None:
    """L'état de la main d'une tâche (voir le module) ; None hors périmètre. Un état complété : catégorie « À moi »,
    libellé propre, ancienneté, geste suggéré ou non."""
    if t.pilotage:
        return None
    ctx = ctx or Contexte(m)
    if not profond and t.id in ctx._lu:
        return ctx._lu[t.id]
    e = _lire(m, t, ctx, profond)
    if e and e["cle"] == "humain":
        e["categorie"] = CATEGORIES.get(e["motif"], "faire")
        e["depuis"] = str(t.fm.get("updated") or t.fm.get("created") or "")
        if e["motif"] == "moi":
            e.update(suggere=False, libelle=langues.t("serveur.main.libelle_moi"))
        elif e["categorie"] == "confier":
            e["libelle"] = langues.t("serveur.main.libelle_confier")
    if not profond:
        ctx._lu[t.id] = e
    return e


def vue(m, t: Tache) -> dict:
    """Champs `main` et `attendu` du détail d'une tâche : la boîte de décision dérive de la même lecture (INV-ATTENDU-1)."""
    e = lire(m, t, profond=True)
    return {"main": e, "attendu": attendu.de(t, e)}


def _veille(motif: str, phrase: str, libelle: str = "") -> dict:
    e = _etat("termine", motif, phrase)
    e["libelle"] = libelle or langues.t("serveur.main.libelle_veille")
    return e


def _groupe(m, ctx: Contexte, t: Tache) -> dict:
    n = ctx.synthese(m, t.id)
    morceaux = [langues.t(c, n=n[k]) for k, c in (("humain", "serveur.main.groupe_vous"), ("ia", "serveur.main.groupe_ia")) if n[k]]
    if not morceaux:
        return _veille("veille", langues.t("serveur.main.veille"))
    texte = ", ".join(morceaux)
    return _veille("groupe", texte, texte)


def _lire(m, t: Tache, ctx: Contexte, profond: bool) -> dict | None:
    v, s = m.vault, t.statut
    if s in FERMEES:
        return _etat("termine", "clos", langues.t("serveur.main.termine"))
    if s == "fait":
        if v.a_valider(t):
            return _etat("humain", "valider", langues.t("serveur.main.valider", resultat=_premiere_phrase(t.fiche.get("resultat"), 160) or langues.t("detail.non_indique")), "valider")
        return _etat("termine", "fait", langues.t("serveur.main.termine"))
    if not v.ouverte(t):
        return None  # statut inconnu : ni ouvert ni fermé, aucune lecture inventée (INV-STATUT-1)
    etat = ctx.etat(t.id)
    if etat == "en_cours" or (etat == "inactif" and m.occupation(t.id)):
        tour = m.tours.get(t.id)
        return _etat("ia", "travaille", langues.t("serveur.main.ia", depuis=(getattr(tour, "depuis", "") or "")[11:16] or "—"))
    if etat == "en_file":
        return _en_file(m, t)
    if etat == "inactif" and (rang := m.poste.rang(t.id)):  # son agent attend le poste dans la file (INV-POSTE-1)
        return _etat("file", "poste", langues.t("serveur.main.file_poste_rang", rang=rang))
    if etat == "en_pause":
        return _etat("file", "quota", m.pause_de(t.id) or langues.t("detail.pause_quota"), reprise=m.pause_de(t.id) or "")
    if etat == reseau.ETAT:
        return _etat("file", "reseau", langues.t("serveur.main.file_reseau"))
    if s == "pause":  # INV-STATUT-1 : mise de côté voulue, ni travail ni demande ; on la reprend d'un geste
        return _etat("file", "pause", langues.t("serveur.main.file_pause"))
    if s in ("en-cours", "bloque") and (f := getattr(getattr(m, "vigie", None), "figees", None)) and f.abandonnee(t):
        return _etat("humain", "abandon", langues.t("serveur.main.reprise_abandonnee"), "renvoyer", muette=True)  # INV-REPRISE-3
    if etat == "interrompu":
        if m.reprise_auto.attendue(t.id):
            return _etat("file", "reprise", langues.t("serveur.main.file_reprise"))
        return _etat("humain", "interrompu", langues.t("serveur.main.interrompu"), "renvoyer")
    if temps.reportee(t) or t.id in ctx.routines:
        return en_attente_legitime(m, ctx, t)
    if s in LIBRES and ctx.sans_fin(t):  # INV-MAIN-6 : permanente sans rien à faire = terminé pour l'instant
        return _veille("veille", langues.t("serveur.main.veille"))
    if s in LIBRES and ctx.enfants.get(t.id):  # INV-MAIN-6 : un groupe dit l'état de ses enfants
        return _groupe(m, ctx, t)
    if a_faire_par_vous(t):  # INV-MAIN-7
        return _etat("humain", "moi", langues.t("serveur.main.moi"), "confier")
    lance = bool(t.fm.get("session"))
    geste = "renvoyer" if lance else "confier"
    epuise = m.attente_muette.epuise(t.id)
    if s == m.vault.retour:
        if livraison_a_integrer(m, ctx, t):
            return _etat("ia", "integration", langues.t("serveur.main.integration"))
        if (w := workflow.de(m)) and (n := w.a_regarder(t.id)):  # INV-WORKFLOW-3 : plafond de refus atteint
            return _etat("humain", "controle", langues.t("serveur.main.controle_plafond", n=n), "renvoyer")
        cons = getattr(m, "consultation", None)
        if cons and (qui := cons.in_progress(t.id)):  # INV-CONSULT-1 : l'utilisateur n'est pas dérangé pendant la consultation
            return _etat("file", "consultation", langues.t("serveur.main.file_consultation", qui=qui))
        q = _question(m, t, profond)
        if q and cons:
            q = cons.eclaircir(t.id, q)  # INV-CONSULT-3 : ce que le parent a déjà éclairci
        if q and not epuise:
            return _etat("humain", "repondre", q, "repondre")
        if epuise:
            return _etat("humain", "epuise", langues.t("serveur.main.epuise"), "renvoyer", muette=True)
        return _etat("humain", "muette", langues.t("serveur.main.muette_retour"), "renvoyer", muette=True)
    if s == "bloque":
        if att := m.attente_prerequis(t.id):
            return _etat("file", "dependance", langues.t("serveur.main.file_dependance", titres=", ".join(p["titre"] for p in att)))
        attend = str(t.fm.get("waiting-for") or t.fm.get("waiting_for") or "").strip()
        if attend:
            return _etat("humain", "lever", langues.t("serveur.main.bloque_attend", attend=_premiere_phrase(attend, 160)), "lever")
        if echec := str(t.fm.get("echec_tour") or ""):
            return _etat("humain", "echec", langues.t("serveur.main.bloque_echec", echec=_premiere_phrase(echec, 160)), "renvoyer", muette=True)
        return _etat("humain", "lever", langues.t("serveur.main.bloque"), "lever")
    if s == "en-cours":
        if (att := en_attente_legitime(m, ctx, t)):
            return att
        if epuise:
            return _etat("humain", "epuise", langues.t("serveur.main.epuise"), "renvoyer", muette=True)
        return _etat("humain", "muette", langues.t("serveur.main.muette_en_cours"), "renvoyer", muette=True)
    # a-faire, confier-agent : la main n'est à personne tant que la tâche n'est pas confiée
    phrase = langues.t("serveur.main.a_confier" if not lance else "serveur.main.a_renvoyer")
    return _etat("humain", "confier", phrase, geste, muette=s == "confier-agent")


def toutes(m, profond: bool = False) -> dict[str, dict]:
    """Lecture de toutes les tâches ouvertes (ou à valider), hors décision reportée pour le compteur."""
    ctx = Contexte(m)
    sortie = {}
    for k, t in ctx.taches.items():
        if t.statut in ("fait", *FERMEES) and not m.vault.a_valider(t):
            continue
        if (e := lire(m, t, ctx, profond)):
            sortie[k] = e
    return sortie


def humain_par_id(m) -> dict[str, dict]:
    """Tâches de « À moi » (INV-MAIN-4) : en action humaine, hors « à confier » (elles se filtrent, elles ne comptent pas) ;
    une décision reportée n'y est pas (INV-DECISIONS-3)."""
    ctx = Contexte(m)
    return {k: e for k, t in ctx.taches.items() if not temps.reportee(t)
            and (e := lire(m, t, ctx)) and e["cle"] == "humain" and e["categorie"] != "confier"}


def par_categorie(m) -> dict[str, list[dict]]:
    """« À moi » en trois listes, la plus ancienne d'abord : à valider, questions, à faire par vous (INV-MAIN-4)."""
    sortie: dict[str, list[dict]] = {"valider": [], "question": [], "faire": []}
    taches = m.vault.index()[0]
    for k, e in humain_par_id(m).items():
        t = taches[k]
        ligne = {"id": k, "titre": t.titre, "statut": t.statut, "phrase": e["phrase"], "geste": e["geste"], "suggere": e["suggere"],
                 "depuis": e["depuis"], "resultat": _premiere_phrase(t.fiche.get("resultat"), 400),
                 "essai": _premiere_phrase(t.fiche.get("essai"), 300)}
        sortie[e["categorie"]].append(ligne)
    for liste in sortie.values():
        liste.sort(key=lambda x: (x["depuis"] or "9999", x["titre"]))
    return sortie


def compteurs(m) -> dict[str, int]:
    """Les trois compteurs de la barre haute et leur somme `a_moi` (INV-MAIN-4)."""
    n = {c: len(l) for c, l in par_categorie(m).items()}
    return {"moi_valider": n["valider"], "moi_questions": n["question"], "moi_faire": n["faire"], "a_moi": sum(n.values())}


def annoter(m, noeuds: list[dict], taches: dict | None = None) -> None:
    """Pose `main` sur chaque nœud tâche de l'arbre (INV-MAIN-1)."""
    ctx = Contexte(m)
    pile = list(noeuds)
    while pile:
        n = pile.pop()
        pile.extend(n.get("enfants") or [])
        if n.get("type") == "tache" and (t := ctx.taches.get(n["id"])):
            n["main"] = lire(m, t, ctx)
