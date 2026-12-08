"""Alerte de combinaison : contenu venu de l'extérieur, accès libre aux données, moyen d'agir vers l'extérieur.

Rôle : dire, avant qu'on active des connecteurs sur une tâche, si le choix réunit les trois conditions d'une
injection qui exfiltre : une source de contenu qu'un tiers peut écrire (mail, page web, messagerie), un agent qui
lit fichiers et commandes sans confirmation (prudence « libre »), et un outil capable d'écrire ou d'envoyer.
Frontières : une aide à la décision, jamais une garde (la garde est l'accord humain d'INV-CONN-4, par outil) ;
ne lit aucun secret ni aucune description d'outil ; le texte où l'on cherche une source externe (nom, programme,
adresse) sert à la recherche seule et ne sort jamais ; seuls des NOMS de connecteurs sont rendus. Le calcul de ce
que recevrait le tour est à `connecteurs.profils`, la confirmation exigée à `api_connecteurs`.
Invariants portés : INV-CONN-5 (limite : le repérage d'une source externe se fait sur des mots du nom, du programme
ou de l'adresse ; un connecteur d'un nom neutre n'est pas repéré, l'accord par outil reste la protection).
"""

from __future__ import annotations

import re

# Nom, programme ou adresse qui désigne une source de contenu que des tiers peuvent écrire (INV-CONN-5).
EXTERNE = re.compile(
    r"mail|imap|smtp|slack|discord|teams|telegram|whatsapp|signal|sms|messag|chat|web|fetch|brows|navig|"
    r"playwright|puppeteer|chrom|http|rss|news|linkedin|twitter|search|scrap|crawl", re.I)


def evaluer(profils: list[dict], prive: bool) -> dict:
    """Verdict du choix : `profils` vient de `connecteurs.profils`, `prive` vaut vrai si la prudence est « libre ».

    `gardee` : chaque moyen d'agir vers l'extérieur est couvert par la demande d'accord (le texte de l'alerte
    change ; la confirmation reste exigée dans les deux cas).
    """
    externes = [p["nom"] for p in profils if EXTERNE.search(p["texte"])]
    sortants = [p for p in profils if p["ecriture"]]
    return {"alerte": bool(prive and externes and sortants), "prive": prive, "externe": externes,
            "sortant": [p["nom"] for p in sortants], "gardee": all(p["garde"] for p in sortants)}
