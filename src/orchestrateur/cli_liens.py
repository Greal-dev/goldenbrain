"""Commande `orch lier`, option `--lier` de `orch creer` et suggestions de liens après une création.

Rôle : relier une tâche à une autre (`orch lier <id> prerequis|alimente|voir-aussi <cible>`) ou à une note
(`voir-aussi "[[Nom]]"`) ; après `orch creer`, poser les `--lier type:cible` demandés puis lister les tâches
ouvertes et les notes proches qui ne lui sont pas reliées.
Frontières : API seule, par les routes du bouton « Lier… » (`POST /api/taches/{id}/liens`, `…/liens/note`) et
`GET /api/rapprochement/taches/{id}/proches` ; les garde-fous (famille débrayée, cycle, lien déjà présent, tâche
tenue par l'humain) sont ceux du serveur, rendus tels quels.
Invariants portés : INV-LIEN-3 (rien n'est lié sans demande explicite : les suggestions s'affichent, ne se posent pas).
"""

from __future__ import annotations

from .cli_erreurs import ErreurCli

COMMANDES = ("lier",)
TYPES = {"prerequis": "prerequis", "alimente": "alimente", "voir-aussi": "voir_aussi", "voir_aussi": "voir_aussi"}
USAGE = "types : prerequis (attend la fin de la cible), alimente (la cible est prévenue), voir-aussi (repère)"


def ajouter(sous) -> None:
    li = sous.add_parser("lier", help="relier une tâche à une autre, ou à une note (voir-aussi \"[[Nom]]\") : "
                                      "citer plutôt que recopier")
    li.add_argument("id")
    li.add_argument("type", help=USAGE)
    li.add_argument("cible", help="identifiant d'une tâche, ou \"[[Nom]]\" d'une note")


def options_creer(cr) -> None:
    cr.add_argument("--lier", action="append", default=[], metavar="TYPE:CIBLE",
                    help="lien à poser après la création (répétable) : prerequis:<id>, alimente:<id>, "
                         "voir-aussi:<id> ou voir-aussi:[[Nom]]")


def _valider(type_: str, cible: str) -> tuple[str, str]:
    if type_ not in TYPES:
        raise ErreurCli(f"type de lien « {type_} » inconnu ; {USAGE}")
    if not (cible := cible.strip()):
        raise ErreurCli("cible attendue : identifiant d'une tâche, ou \"[[Nom]]\" d'une note")
    if cible.startswith("[[") and TYPES[type_] != "voir_aussi":
        raise ErreurCli("une note se lie en voir-aussi ; prerequis et alimente relient deux tâches")
    return type_, cible


def lire_options(valeurs: list[str]) -> list[tuple[str, str]]:
    """`--lier` lus avant la création : une demande mal formée ne laisse pas une tâche à moitié reliée."""
    sortie = []
    for v in valeurs:
        type_, sep, cible = v.partition(":")
        if not sep:
            raise ErreurCli(f"--lier « {v} » : écrire TYPE:CIBLE (voir-aussi:<id>, prerequis:<id>, voir-aussi:[[Nom]])")
        sortie.append(_valider(type_.strip(), cible))
    return sortie


def poser(appeler, quoter, ident: str, type_: str, cible: str) -> dict:
    type_, cible = _valider(type_, cible)
    if cible.startswith("[["):
        return appeler("POST", f"/taches/{quoter(ident)}/liens/note", {"cible": cible})
    return appeler("POST", f"/taches/{quoter(ident)}/liens", {"type": TYPES[type_], "cible": cible})


def executer(a, appeler, quoter, source: str = "") -> list[str]:
    poser(appeler, quoter, a.id, a.type, a.cible)
    return [f"lien posé : {a.id} {a.type} {a.cible}"]


def apres_creation(ident: str, demandes: list[tuple[str, str]], appeler, quoter) -> list[str]:
    """Liens demandés, puis suggestions ; la tâche existe déjà : un échec se dit, il ne pousse pas à la recréer."""
    sortie = []
    for type_, cible in demandes:
        try:
            poser(appeler, quoter, ident, type_, cible)
            sortie.append(f"lien posé : {ident} {type_} {cible}")
        except ErreurCli as e:
            sortie.append(f"lien non posé ({type_} {cible}) : {e} ; réessayer : orch lier {ident} {type_} {cible}")
    try:
        p = appeler("GET", f"/rapprochement/taches/{quoter(ident)}/proches")
    except ErreurCli:
        return sortie
    p = p if isinstance(p, dict) else {}
    lignes = [f"- {c['id']} [{c.get('statut') or '?'}] {c['titre']}" for c in p.get("taches") or []]
    lignes += [f"- \"[[{n['chemin'][:-3]}]]\" {n['titre']}" for n in p.get("notes") or []]
    if lignes:
        sortie += [f"proches non liées (à relier si utile : orch lier {ident} voir-aussi|prerequis|alimente <cible>) :",
                   *lignes]
    return sortie
