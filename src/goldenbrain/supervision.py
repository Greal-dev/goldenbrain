"""Relevé de supervision : constats chiffrés et sourcés sur l'avancement des tâches et des projets.

Rôle : à partir du vault et de l'état du moteur, dire où ça bloque et depuis quand, ce qui attend l'utilisateur,
ce qui est commencé sans être fini, où la structure devient trop lourde, et ce qui a avancé sur la période ;
comparer avec le relevé précédent (ce qui a bougé). Matière du rapport que rédige le manager.
Frontières : code pur, déterministe, horloge passée en argument ; aucun LLM, aucune écriture, aucun tour lancé ;
les décisions viennent de la page Décisions (`decisions.lignes`), le plafond par parent de `rangement.excedents`,
la livraison à intégrer de `etat_main.livraison_a_integrer`.
Invariants portés : INV-SUPERVISION-1 (constat `{genre, projet, taches, depuis, chiffres, preuve}`, faits seuls,
période calme = aucun constat), INV-SUPERVISION-4 (comparaison au relevé précédent), INV-BUT-1, INV-BUT-3 (`buts` : par tâche
active, son but et s'il est atteint).
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict

from . import buts, decisions, etat_main, fiches, liens, rangement
from .vault import Tache

FERMEES = ("fait", "cloture", "abandonne")
PAR_TACHE = ("bloque", "en_cours_sans_tour", "lignes_anciennes")  # un constat par tâche ; les autres, par projet


def _jour(v) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _age(t: Tache) -> dt.date | None:
    """Dernière activité connue : `updated` (posé à chaque écriture de la fiche, donc à chaque tour), sinon
    `created`. Sans date, aucune preuve : la tâche ne fait pas de constat d'ancienneté."""
    return _jour(t.fm.get("updated")) or _jour(t.fm.get("created"))


def _constat(genre: str, projet: str, taches: list[str], depuis, preuve: str, **chiffres) -> dict:
    return {"genre": genre, "projet": projet, "taches": taches,
            "depuis": depuis.isoformat() if isinstance(depuis, dt.date) else str(depuis or ""),
            "chiffres": chiffres, "preuve": preuve}


def periode_j(frequence: str) -> int:
    return 7 if frequence == "hebdo" else 1


def relever(moteur, maintenant: dt.datetime, cfg, exclure: tuple[str, ...] = ()) -> dict:
    """INV-SUPERVISION-1 : relevé complet, trié par genre puis projet."""
    vault = moteur.vault
    taches, conteneurs = vault.index()
    parents = vault._parents(taches)
    jour = maintenant.date()
    p = periode_j(cfg.frequence)
    debut, avant = jour - dt.timedelta(days=p), jour - dt.timedelta(days=2 * p)
    ctx = etat_main.Contexte(moteur)
    ouverts = vault.cfg.statuts_ouverts

    def projet(t: Tache) -> str:
        c = conteneurs.get(t.conteneur)
        return c.titre if c and c.titre else t.conteneur

    def suivie(k: str, t: Tache) -> bool:
        # Ni la conversation d'un projet, ni une tâche sans fin (permanente, routine, intégration), ni le manager.
        return k not in exclure and not t.pilotage and not ctx.sans_fin(t)

    def jours(d: dt.date | None) -> int:
        return (jour - d).days if d else 0

    constats: list[dict] = []
    activite: dict[str, dt.date] = {}  # dernière activité par projet
    inactives: dict[str, list] = defaultdict(list)
    anciennes: dict[str, list] = defaultdict(list)
    integrer: dict[str, list] = defaultdict(list)
    closes: dict[str, list] = defaultdict(list)
    livrees: dict[str, list] = defaultdict(list)
    closes_avant = 0
    suivis: list[dict] = []
    for k, t in taches.items():
        if not suivie(k, t):
            continue
        pr, age = projet(t), _age(t)
        if (b := buts.lire(t.fm)) and t.statut not in ("cloture", "abandonne"):  # INV-BUT-1/3 : atteint = terminé et validé
            verif = buts.a_verifier(vault, t)  # INV-BUT-3 : terminée par l'agent, but non confirmé = pas encore atteint
            suivis.append({"tache": k, "projet": pr, "but": b, "atteint": t.statut == "fait" and not verif, "a_verifier": verif})
        if age and age > activite.get(pr, dt.date.min):
            activite[pr] = age
        if t.statut in FERMEES and not vault.a_valider(t):
            if age and age > debut:
                closes[pr].append(k)
            elif age and age > avant:
                closes_avant += 1
            continue
        if vault.a_valider(t):
            if age and age > debut:
                livrees[pr].append(k)
            continue
        if not vault.ouverte(t):
            continue
        attend = liens.attente_de(taches, k, ouverts)
        nomme = str(t.fm.get("waiting-for") or t.fm.get("waiting_for") or "").strip()
        if t.statut == "bloque" or attend or nomme:
            motif = (f"attend : {', '.join(a['titre'] for a in attend['attend'])}" if attend and attend["attend"]
                     else f"attente nommée : {nomme}" if nomme else f"statut {t.statut}")
            constats.append(_constat("bloque", pr, [k], age, f"{t.titre} — {motif}", jours=jours(age)))
        elif t.statut == "en-cours" and age and jours(age) >= cfg.sans_tour_j \
                and moteur.etat_de(k) not in ("en_cours", "en_file"):
            constats.append(_constat("en_cours_sans_tour", pr, [k], age,
                                     f"{t.titre} — en cours, aucun tour depuis le {age.isoformat()}", jours=jours(age)))
        elif t.statut != vault.retour and age and jours(age) >= cfg.inactif_j:
            inactives[pr].append((k, age))
        if _jour(t.fm.get("created")) and jours(_jour(t.fm.get("created"))) >= cfg.ancienne_j:
            anciennes[pr].append(k)
        if etat_main.livraison_a_integrer(moteur, ctx, t):
            integrer[pr].append(k)
        ouvertes = [x for x in fiches.lire_lignes(fiches.lire(t.chemin)) if not x["fait"]]
        vieilles = [x for x in ouvertes if _jour(x["date"]) and jours(_jour(x["date"])) >= cfg.ligne_j]
        if vieilles:
            plus = min(_jour(x["date"]) for x in vieilles)
            constats.append(_constat("lignes_anciennes", pr, [k], plus,
                                     f"{t.titre} — {len(vieilles)} ligne(s) ouverte(s) depuis le {plus.isoformat()}",
                                     lignes=len(vieilles), jours=jours(plus)))
    # Décisions en attente de l'humain, par projet (source unique : la page Décisions, INV-DECISIONS-1).
    par_projet: dict[str, list] = defaultdict(list)
    for lg in decisions.lignes(moteur):
        if lg.get("tache") in taches and lg["tache"] not in exclure:
            par_projet[projet(taches[lg["tache"]])].append(lg)
    for pr, lgs in par_projet.items():
        plus = min((d for lg in lgs if (d := _jour(lg.get("_age")))), default=None)
        derniere = activite.get(pr)
        constats.append(_constat("decisions", pr, sorted({lg["tache"] for lg in lgs}), plus,
                                 "; ".join(f"{lg['libelle']} : {lg['titre']}" for lg in lgs[:5]),
                                 decisions=len(lgs), jours=jours(plus),
                                 sans_activite_j=jours(derniere) if derniere else 0))
    for pr, liste in inactives.items():
        plus = min(a for _, a in liste)
        constats.append(_constat("inactif", pr, [k for k, _ in liste], plus,
                                 f"{len(liste)} tâche(s) ouverte(s) sans activité depuis {cfg.inactif_j} jours ou plus",
                                 nombre=len(liste), jours=jours(plus)))
    for pr, ks in integrer.items():
        constats.append(_constat("a_integrer", pr, ks, "", f"{len(ks)} livraison(s) attendent leur intégration",
                                 livraisons=len(ks)))
    constats += _complexite(vault, taches, parents, projet, cfg, moteur.config.rangement, anciennes, suivie)
    n_closes = sum(len(v) for v in closes.values())
    if closes_avant >= 2 and n_closes * 2 <= closes_avant:
        constats.append(_constat("cloture_en_baisse", "", [], debut,
                                 f"{n_closes} clôture(s) sur la période contre {closes_avant} la période précédente",
                                 periode=n_closes, precedente=closes_avant))
    for pr in sorted(set(closes) | set(livrees)):
        constats.append(_constat("avancee", pr, closes.get(pr, []) + livrees.get(pr, []), debut,
                                 f"{len(closes.get(pr, []))} clôture(s), {len(livrees.get(pr, []))} livraison(s) à valider",
                                 closes=len(closes.get(pr, [])), livrees=len(livrees.get(pr, []))))
    constats.sort(key=lambda c: (c["genre"], c["projet"], c["taches"]))
    # INV-MANAGER-3 : le manager cite chaque tâche par `[titre](#t=<id>)` ; titre et id viennent d'ici, jamais de sa mémoire.
    titres = {k: taches[k].titre for k in [k for c in constats for k in c["taches"]] + [x["tache"] for x in suivis] if k in taches}
    return {"date": maintenant.isoformat(timespec="seconds"), "periode_j": p, "titres": titres, "constats": constats,
            "buts": sorted(suivis, key=lambda x: (x["atteint"], x["projet"], x["tache"]))}


def _complexite(vault, taches, parents, projet, cfg, cfg_rangement, anciennes, suivie) -> list[dict]:
    """Signaux de complexité : parent au-delà du plafond (INV-PLAFOND-1), arbre trop profond, tâches anciennes."""
    sortie, plafond = [], cfg_rangement.plafond
    for e in rangement.excedents(vault, cfg_rangement):
        pr = projet(taches[e["id"]]) if e["id"] in taches else e["titre"]
        sortie.append(_constat("complexite", pr, [e["id"]] if e["id"] in taches else [], "",
                               f"{e['titre']} : {e['ouvertes']} tâches ouvertes sous un même parent (plafond {plafond})",
                               signal="plafond", ouvertes=e["ouvertes"], plafond=plafond))
    profondeurs: dict[str, tuple[int, str]] = {}
    for k, t in taches.items():
        if not suivie(k, t) or not vault.ouverte(t):
            continue
        n, x, vus = 0, k, {k}
        while (x := parents.get(x)) and x not in vus:  # un cycle de parenté ne boucle pas
            vus.add(x)
            n += 1
        pr = projet(t)
        if n > profondeurs.get(pr, (0, ""))[0]:
            profondeurs[pr] = (n, k)
    for pr, (n, k) in profondeurs.items():
        if n > cfg.profondeur_max:
            sortie.append(_constat("complexite", pr, [k], "", f"{n} niveaux de sous-tâches (au-delà de {cfg.profondeur_max})",
                                   signal="profondeur", niveaux=n))
    for pr, ks in anciennes.items():
        if len(ks) >= cfg.anciennes_min:
            sortie.append(_constat("complexite", pr, ks, "", f"{len(ks)} tâches ouvertes depuis plus de {cfg.ancienne_j} jours",
                                   signal="anciennes", nombre=len(ks)))
    return sortie


def cle(c: dict) -> str:
    """Identité d'un constat d'un relevé à l'autre : par tâche pour les genres `PAR_TACHE`, sinon par projet."""
    signal = c["chiffres"].get("signal", "")
    return "|".join([c["genre"], signal, c["projet"], c["taches"][0] if c["genre"] in PAR_TACHE and c["taches"] else ""])


def comparer(precedent: dict | None, actuel: dict) -> dict:
    """INV-SUPERVISION-4 : annote chaque constat (`evolution` : nouveau | toujours) et rend les constats levés
    depuis le relevé précédent. Les avancées ne se comparent pas : elles sont propres à leur période."""
    if not precedent:
        for c in actuel["constats"]:
            c["evolution"] = "nouveau"
        return {**actuel, "precedent": "", "leves": []}
    avant = {cle(c): c for c in precedent.get("constats", []) if c.get("genre") != "avancee"}
    for c in actuel["constats"]:
        c["evolution"] = "toujours" if cle(c) in avant else "nouveau"
    presents = {cle(c) for c in actuel["constats"]}
    leves = [{k: c[k] for k in ("genre", "projet", "taches", "depuis", "preuve")}
             for k2, c in avant.items() if k2 not in presents]
    titres = {**(precedent.get("titres") or {}), **actuel.get("titres", {})}  # les tâches levées restent citables
    return {**actuel, "titres": titres, "precedent": str(precedent.get("date") or ""), "leves": leves}
