"""Profil de travail observé : un fichier Markdown du vault, des chiffres recalculés par le code (sans LLM).

Rôle : à chaque rapport d'avancement, recalculer trois sections chiffrées — « Rythme » (clôtures par période de sept
jours et par nature), « Ce qui traîne » (tâches ouvertes par ancienneté, dormantes, les plus anciennes), « Évolution »
(photos quotidiennes comparées sur quatre semaines) — et les écrire dans `<vault>/_meta/goldenbrain/profil-travail.md`.
Le profil se consulte, se corrige et s'efface (gestes humains, `api_supervision`). Ni graphique, ni score.
Frontières : lecture du vault ; écritures : le fichier du profil (bloc géré seul) et `<donnees>/etat/profil-travail.json`
(photos quotidiennes) ; aucune fiche touchée, aucun statut changé, aucun tour lancé, rien dans le dépôt (INV-PUB-1).
Invariants portés : INV-PROFIL-1 (calcul déterministe, pause, incognito), INV-PROFIL-2 (consultable, éditable, effaçable ;
texte hors du bloc géré conservé ; les préférences approuvées vivent dans leur propre bloc, voir `preferences`), INV-VAULT-1 (frontmatter jamais reformaté : seule la ligne `updated:` est recalée).
"""

from __future__ import annotations

import datetime as dt
import json
import re

from . import etat_main, fiches, langues, rangement, statuts, supervision
from .vault import Invalide

CHEMIN = "_meta/goldenbrain/profil-travail.md"  # dans le vault de l'utilisateur, jamais dans le dépôt
DEBUT = "<!-- goldenbrain:profil:debut -->"
FIN = "<!-- goldenbrain:profil:fin -->"
PERIODES = 4  # quatre périodes de sept jours, la plus récente d'abord
PLUS_ANCIENNES = 5
GARDE_J = 120  # photos conservées : de quoi comparer sur quatre semaines, sans gonfler `etat/`
TAILLE_MAX = 200_000
AGES = ((2, "a"), (7, "b"), (14, "c"), (30, "d"))  # bornes hautes des tranches 0-2, 3-7, 8-14, 15-30 ; au-delà : « e »
NON = {"non", "no", "false", "0", "off"}


def incognito(t) -> bool:
    """INV-PROFIL-1 : une tâche `observer: non` n'entre dans aucun chiffre du profil."""
    v = t.fm.get("observer")
    return v is False or str(v).strip().lower() in NON


def chemin(moteur):
    return moteur.vault.racine / CHEMIN


def _etat(moteur):
    return moteur.config.donnees / "etat" / "profil-travail.json"


def _photos(moteur) -> dict[str, dict]:
    try:
        brut = json.loads(_etat(moteur).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    photos = brut.get("jours") if isinstance(brut, dict) else None
    return {k: v for k, v in photos.items() if isinstance(v, dict)} if isinstance(photos, dict) else {}


def calculer(moteur, jour: dt.date, exclure: tuple[str, ...] = ()) -> dict:
    """INV-PROFIL-1 : `{rythme, traine, photo, incognito}` ; code pur (horloge en argument), rien n'est écrit."""
    vault = moteur.vault
    taches, conteneurs = vault.index()
    ctx, dormance = etat_main.Contexte(moteur), moteur.config.supervision.finir_j
    clotures = [{"clotures": 0, "abandons": 0, "natures": {}} for _ in range(PERIODES)]
    ages = dict.fromkeys("abcde", 0)
    ouvertes = attendent = tiers = dormantes = masquees = 0
    anciennes = []
    for k, t in taches.items():
        if k in exclure or t.pilotage or ctx.sans_fin(t):
            continue
        if incognito(t):
            masquees += 1
            continue
        age = supervision._age(t)
        jours = (jour - age).days if age else -1
        if t.statut in supervision.FERMEES and not vault.a_valider(t):
            if 0 <= jours < 7 * PERIODES:
                p = clotures[jours // 7]
                if t.statut == "abandonne":
                    p["abandons"] += 1
                else:
                    p["clotures"] += 1
                    nature = rangement.nature_de(t)
                    p["natures"][nature] = p["natures"].get(nature, 0) + 1
            continue
        if not vault.ouverte(t):
            continue
        ouvertes += 1
        statut = statuts.affiche(t.statut, t.fm, vault.retour)
        attendent += t.statut == vault.retour or vault.a_valider(t)
        tiers += statut == "en-attente"
        if jours < 0:
            continue
        dormantes += jours >= dormance
        ages[next((c for borne, c in AGES if jours <= borne), "e")] += 1
        c = conteneurs.get(t.conteneur)
        anciennes.append({"tache": k, "projet": c.titre if c and c.titre else t.conteneur, "jours": jours, "statut": statut})
    anciennes.sort(key=lambda x: (-x["jours"], x["tache"]))
    return {"rythme": clotures, "traine": {"ouvertes": ouvertes, "attendent": attendent, "tiers": tiers, "dormantes": dormantes,
                                          "ages": ages, "anciennes": anciennes[:PLUS_ANCIENNES], "dormance": dormance},
            "photo": {"ouvertes": ouvertes, "attendent": attendent, "dormantes": dormantes}, "incognito": masquees}


def _signe(n: int) -> str:
    return f"{n:+d}" if n else "0"


def rendre(donnees: dict, photos: dict[str, dict], jour: dt.date) -> str:
    """Le bloc géré, du premier au dernier repère : même entrée, mêmes octets (INV-PROFIL-1)."""
    t = langues.t
    sortie = [DEBUT, t("serveur.profil.calcule", jour=jour.isoformat()), "", f"## {t('serveur.profil.rythme')}", ""]
    total = 0
    for i, p in enumerate(donnees["rythme"]):
        total += p["clotures"]
        natures = ", ".join(f"{rangement.libelle(n) or n} {c}" for n, c in sorted(p["natures"].items()))
        sortie.append(t("serveur.profil.rythme_ligne", debut=(jour - dt.timedelta(days=7 * i + 6)).isoformat(),
                        fin=(jour - dt.timedelta(days=7 * i)).isoformat(), n=p["clotures"], a=p["abandons"],
                        natures=f" ({natures})" if natures else ""))
    sortie += [t("serveur.profil.rythme_moyenne", n=f"{total / PERIODES:.1f}", s=PERIODES), "", f"## {t('serveur.profil.traine')}", ""]
    d, a = donnees["traine"], donnees["traine"]["ages"]
    sortie += [t("serveur.profil.traine_ouvertes", n=d["ouvertes"], v=d["attendent"], a=d["tiers"]),
               t("serveur.profil.traine_ages", **a),
               t("serveur.profil.traine_dormantes", n=d["dormance"], k=d["dormantes"])]
    if d["anciennes"]:
        sortie += ["", t("serveur.profil.traine_anciennes")]
        sortie += [t("serveur.profil.traine_ligne", id=x["tache"], projet=x["projet"], jours=x["jours"], statut=x["statut"])
                   for x in d["anciennes"]]
    sortie += ["", f"## {t('serveur.profil.evolution')}", ""]
    points = []
    for n in (28, 21, 14, 7):  # la photo la plus proche, d'au plus trois jours trop ancienne
        cible = jour - dt.timedelta(days=n)
        prises = [j for j in photos if (cible - dt.timedelta(days=3)).isoformat() <= j <= cible.isoformat()]
        if prises:
            points.append((n, photos[max(prises)]))
    ligne = lambda libelle, p: t("serveur.profil.evolution_ligne", quand=libelle, ouvertes=p.get("ouvertes", 0),  # noqa: E731
                                 attendent=p.get("attendent", 0), dormantes=p.get("dormantes", 0))
    if points:
        sortie += [ligne(t("serveur.profil.evolution_avant", n=n), p) for n, p in points]
        sortie.append(ligne(t("serveur.profil.evolution_aujourdhui"), donnees["photo"]))
        n0, p0 = points[0]
        sortie += ["", t("serveur.profil.evolution_variation", n=n0, o=_signe(donnees["photo"]["ouvertes"] - p0.get("ouvertes", 0)),
                         a=_signe(donnees["photo"]["attendent"] - p0.get("attendent", 0)),
                         d=_signe(donnees["photo"]["dormantes"] - p0.get("dormantes", 0)))]
    else:
        sortie += [ligne(t("serveur.profil.evolution_aujourdhui"), donnees["photo"]), t("serveur.profil.evolution_vide")]
    if donnees["incognito"]:
        sortie += ["", t("serveur.profil.incognito", n=donnees["incognito"])]
    return "\n".join([*sortie, FIN])


def _gabarit(jour: dt.date) -> str:
    return (f"---\ntype: profil\ncreated: {jour.isoformat()}\nupdated: {jour.isoformat()}\ntags: [goldenbrain, profil]\n---\n\n"
            f"# {langues.t('serveur.profil.titre')}\n\n{langues.t('serveur.profil.intro')}\n\n")


def _borne(lignes: list[str], debut: str = DEBUT, fin_: str = FIN) -> tuple[int, int] | None:
    """Le dernier repère de début seul sur sa ligne et le repère de fin qui le suit : un repère cité en prose n'est pas une borne."""
    for i in range(len(lignes) - 1, -1, -1):
        if lignes[i].strip() == debut:
            fin = next((j for j in range(i + 1, len(lignes)) if lignes[j].strip() == fin_), None)
            return (i, fin) if fin is not None else None
    return None


def extraire(texte: str, debut: str, fin: str) -> list[str]:
    """Les lignes entre deux repères (le bloc des préférences, INV-PREFERENCES-1), « [] » si le bloc manque."""
    lignes = texte.split("\n")
    return lignes[b[0] + 1:b[1]] if (b := _borne(lignes, debut, fin)) else []


def integrer(texte: str, bloc: str, jour: dt.date, debut: str = DEBUT, fin: str = FIN) -> str:
    """INV-PROFIL-2 : remplace le bloc géré (profil ou préférences, selon les repères), l'ajoute en fin de fichier s'il manque ;
    le reste est conservé tel quel."""
    if not texte.strip():
        texte = _gabarit(jour)
    lignes = texte.split("\n")
    if (b := _borne(lignes, debut, fin)):
        lignes[b[0]:b[1] + 1] = bloc.split("\n")
        texte = "\n".join(lignes)
    else:
        texte = texte.rstrip("\n") + "\n\n" + bloc + "\n"
    if texte.startswith("---\n") and (fin := texte.find("\n---", 4)) > 0:  # INV-VAULT-1 : la seule ligne `updated:` est recalée
        entete = re.sub(r"(?m)^updated:[ \t]*\S*[ \t]*$", f"updated: {jour.isoformat()}", texte[:fin], count=1)
        texte = entete + texte[fin:]
    return texte if texte.endswith("\n") else texte + "\n"


def actualiser(moteur, jour: dt.date, exclure: tuple[str, ...] = ()) -> bool:
    """INV-PROFIL-1 : recalcule et écrit le profil ; en pause (`[supervision] observer = false`) ne fait rien du tout.
    Rend vrai si le fichier a changé. Appelé à chaque rapport, jamais dans le tour d'un agent."""
    if not moteur.config.supervision.observer:
        return False
    donnees, photos = calculer(moteur, jour, exclure), _photos(moteur)
    photos[jour.isoformat()] = donnees["photo"]
    limite = (jour - dt.timedelta(days=GARDE_J)).isoformat()
    _etat(moteur).parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(_etat(moteur), json.dumps({"jours": {k: v for k, v in sorted(photos.items()) if k >= limite}}, ensure_ascii=False))
    cible = chemin(moteur)
    avant = fiches.lire(cible) if cible.is_file() else ""
    apres = integrer(avant, rendre(donnees, photos, jour), jour)
    if apres == avant:
        return False
    cible.parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(cible, apres)
    return True


def lire(moteur) -> dict:
    cible = chemin(moteur)
    cfg = moteur.config.supervision
    return {"existe": cible.is_file(), "contenu": fiches.lire(cible) if cible.is_file() else "", "chemin": CHEMIN,
            "observer": cfg.observer, "dormance_j": cfg.finir_j}


def ecrire(moteur, contenu: str) -> None:
    """INV-PROFIL-2 : le texte de l'utilisateur, tel quel (le bloc géré sera recalculé au prochain rapport)."""
    if len(contenu) > TAILLE_MAX:
        raise Invalide(langues.t("serveur.profil.trop_long", n=TAILLE_MAX))
    chemin(moteur).parent.mkdir(parents=True, exist_ok=True)
    fiches.ecrire_atomique(chemin(moteur), contenu)


def effacer(moteur) -> bool:
    """INV-PROFIL-2 : supprime le fichier ET les photos dont il est dérivé. L'observation reprend au prochain rapport,
    sauf si elle est en pause. Rend vrai si quelque chose existait."""
    from . import preferences  # tard : `preferences` importe ce module (INV-PREFERENCES-1 : leur état part avec le profil)
    existait = chemin(moteur).is_file() or _etat(moteur).is_file()
    chemin(moteur).unlink(missing_ok=True)
    _etat(moteur).unlink(missing_ok=True)
    preferences.effacer(moteur)
    return existait
