"""Boîte de décision d'une tâche : ce qui est attendu de l'utilisateur, livré à valider ou bloqué — ou rien.

Rôle : traduire la lecture de la main (`etat_main`) et la fiche du dernier tour conclu en UNE boîte, servie dans
`GET /taches/{id}` (champ `attendu`) et affichée sous le fil, au-dessus de la saisie (`web/boite_decision.js`).
Source unique : aucun stockage propre. La question est celle que lit la main (`decisions.question_de`, sinon les
journaux), la livraison vient de la fiche (`resultat`, `essai`) et du bloc des livrables, le blocage de la phrase de
la main. Frontières : lecture seule ; ne lance aucun tour, n'écrit rien.
Invariants portés : INV-ATTENDU-1 (une boîte au plus, trois genres, absente si rien n'est attendu de l'humain),
INV-ATTENDU-2 (péremption : la boîte ne survit jamais à la réponse qu'elle attendait), INV-ATTENDU-3 (choix lus
dans la demande, sans protocole nouveau).
"""

from __future__ import annotations

import re

from . import fiches
from .vault import Tache

# INV-ATTENDU-1 : motifs de la main qui demandent quelque chose à l'humain, par genre de boîte. « interrompu »,
# « moi » et « confier » n'en sont pas : l'utilisateur a lui-même la main, l'agent ne lui demande rien.
GENRES = {"repondre": "attendu", "valider": "livre", "lever": "bloque", "echec": "bloque", "abandon": "bloque",
          "controle": "bloque", "epuise": "bloque", "muette": "bloque"}
# INV-ATTENDU-3 : options notées a) b) c) (ou (a) (b)…) dans la demande, comme la consigne de tour le demande.
_OPTION = re.compile(r"(?:^|\s)\(?([a-f])\)\s+")


def choix(texte: str) -> tuple[str, list[str]]:
    """(question, options) : options a) b)… dans l'ordre, au moins deux ; sinon (texte, [])."""
    marques = list(_OPTION.finditer(texte or ""))
    lettres = [m.group(1) for m in marques]
    if len(marques) < 2 or lettres != list("abcdef"[:len(lettres)]):
        return texte, []
    fins = [m.start() for m in marques[1:]] + [len(texte)]
    options = [texte[m.end():f].strip(" ;,") for m, f in zip(marques, fins)]
    question = texte[:marques[0].start()].strip()
    return question or texte, [o for o in options if o]


def de(t: Tache, main: dict | None) -> dict | None:
    """La boîte de la tâche, ou None. `main` = `etat_main.lire(…, profond=True)` de la même tâche."""
    # INV-ATTENDU-2 : une réponse envoyée met un tour en file ou au travail : la main passe à l'IA (`ia`/`file`)
    # et la boîte tombe aussitôt ; la conclusion de ce tour en pose une nouvelle, ou aucune. Une validation, un
    # refus ou une réouverture changent le statut, donc la main : jamais de boîte périmée.
    genre = GENRES.get((main or {}).get("motif", "")) if (main or {}).get("cle") == "humain" else None
    if not genre:
        return None
    boite = {"genre": genre, "texte": main["phrase"], "choix": [], "essai": "", "livrables": [],
             "echeance": str(t.fm.get("echeance") or ""), "depuis": main.get("depuis") or str(t.fm.get("updated") or "")}
    if genre == "attendu":
        boite["texte"], boite["choix"] = choix(main["phrase"])
    elif genre == "livre":
        f = t.fiche
        boite.update(texte=str(f.get("resultat") or f.get("fait") or ""), essai=str(f.get("essai") or ""),
                     livrables=[{"texte": x["texte"], "lien": x["lien"]}
                                for x in fiches.lire_lignes(fiches.lire(t.chemin), "livrables")])
    return boite
