"""Noms des sections et des clés de `config.toml` : anglais public, français interne.

Rôle : table de correspondance unique entre le nommage anglais du fichier (celui de `config.exemple.toml`)
et le nommage français des champs du code (jusqu'au palier 4b) ; lecture qui accepte les deux ;
migration d'un fichier existant ; nommage des écritures selon le fichier visé.
Frontières : ne charge aucune configuration (`config.py`), n'écrit que par `migrer_fichier` (copie
`config.toml.bak` d'abord) ; ne traduit ni les noms dynamiques (harnais, rôles, familles, conteneurs), ni les
valeurs (« libre », « aucun »…), ni le contenu des tables qui sont des données du vault (`vault.gabarit_tache`,
`vault.libelles`).
Invariants portés : INV-CONFIG-1 (les anciennes clés restent lues, la nouvelle l'emporte ; la migration ne perd
aucune clé et n'affiche aucune valeur).
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from .fiches import ecrire_atomique
from .verrou_config import sous_verrou_config

_ACTIF = {"actif": "active"}
_INTERV = {"intervalle_s": "interval_s"}
# section française : (section anglaise, {clé française : clé anglaise}) ; une clé absente garde son nom.
TABLE: dict[str, tuple[str, dict[str, str]]] = {
    "serveur": ("server", {}),
    "vault": ("vault", {"racine": "root", "taches": "tasks", "exclure": "exclude", "arrivee": "landing",
                        "projets": "projects", "contexte": "context", "statuts_ouverts": "open_statuses",
                        "statut_retour": "return_status", "gabarit_tache": "task_template", "libelles": "labels",
                        "verrou_paperclip": "paperclip_lock", "casquettes": "hats"}),
    "moteur": ("engine", {"simultanes_max": "max_concurrent", "sauts_max": "max_hops", "duree_max_s": "max_duration_s",
                          "poste_delai_min": "station_delay_min", "controle_duree_s": "check_duration_s",
                          "harnais_defaut": "default_harness"}),
    "simultanes": ("concurrency", {"garde_max": "max_guard", "marge_pct": "margin_pct", "plafond": "cap",
                                   "unite": "unit", **_INTERV}),
    "vigie": ("watchdog", {"lectures_max": "max_reads", **_INTERV}),
    "reprise": ("resume", {"max_par_jour": "max_per_day", "delai_min": "delay_min"}),
    "hygiene": ("hygiene", {"delai_h": "delay_h", "inactif_h": "idle_h", "tmp_inactif_h": "tmp_idle_h",
                            "corbeille_j": "trash_days"}),
    "fenetres": ("windows", {"bureau": "desktop"}),
    "workflow": ("workflow", {"max_allers_retours": "max_round_trips"}),
    "compactage": ("compaction", {"plafond": "cap", "fenetres": "windows", "ordres": "orders"}),
    "integration": ("integration", {"branche": "branch", "retard_h": "delay_h", "depot": "repository"}),
    "prudence": ("caution", {"niveau": "level"}),
    "harnais": ("harness", {}),
    "codespace": ("codespace", {}),
    "consignes": ("instructions", {"conteneur": "container"}),
    "synchro_config": ("config_sync", {"depot": "repository", "dossier": "folder", **_ACTIF}),
    "m365": ("m365", {**_ACTIF, "jeton": "token", "fuseau": "timezone", "chat_portee": "chat_scope",
                      "retrieval_portees": "retrieval_scopes"}),
    "economie": ("economy", {"famille_defaut": "default_family", "effort_defaut": "default_effort",
                             "effort_conception": "design_effort", "seuil_haut": "high_threshold",
                             "seuil_bas": "low_threshold", "proche_renouvellement": "near_renewal",
                             "ecart_bascule": "switch_gap", "quota_bascule": "switch_quota",
                             "quota_attente": "wait_quota"}),
    "credits": ("credits", {}),
    "moteurs_par_role": ("engines_by_role", {}),
    "apprendre": ("learning", _ACTIF),
    "rangement": ("filing", {"plafond": "cap", "natures_separees": "separate_kinds"}),
    "consigne": ("prompt", {"gabarit": "template"}),
    "liens": ("links", {}),
    "agents_cc": ("cc_agents", {"dossier": "folder", "rythme": "schedule"}),
    "recents": ("recent", {"jours": "days"}),
    "jardinage": ("gardening", {"rythme": "schedule", "heure": "hour", "jour": "day", "titre": "title",
                                "plafond": "cap", "recentes_jours": "recent_days"}),
    "validation": ("validation", {"boucles_max": "max_loops", "revue_harnais": "review_harness",
                                  "revue_modele": "review_model", "lecons": "lessons"}),
    "equipe": ("team", {"dossier": "folder", "default_agent": "default_agent"}),
    "alignement": ("alignment", {"externes": "external", "apres": "after"}),
    "notes": ("notes", {"exclure": "exclude"}),
    "archiviste": ("archivist", {"regles": "rules"}),
    "documents": ("documents", {"exclure": "exclude", "temporaires": "temporary"}),
    "mise_a_jour": ("update", {"branche": "branch", "distant": "remote"}),
    "etoile": ("star", {**_ACTIF, "depot": "repository", "seuil_h": "threshold_h", "report_jours": "postpone_days",
                        "essai": "trial"}),
    "conseil": ("council", {**_ACTIF, "harnais": "harness", "modele": "model", "delai_s": "delay_s",
                            "consigne": "prompt"}),
    "transformations": ("transformations", {"mandat_decoupage": "split_mandate",
                                            "mandat_contraction": "condense_mandate"}),
    "interface": ("interface", {"equipe": "team", "liens": "links", "alignement": "alignment",
                                "jardinage": "gardening", "moteurs": "engines", "conseil": "council",
                                "propositions": "proposals", "langue": "language", "vus": "seen",
                                "palier": "tier"}),
    "kanban": ("kanban", {"dossier": "folder"}),
    "messagerie": ("mail", {"adresse": "address", "mdp_variable": "password_variable",
                            "mdp_fichier": "password_file", "delai_s": "delay_s", "par_page": "per_page"}),
    "telegram": ("telegram", {**_ACTIF, "jeton_variable": "token_variable", "jeton_fichier": "token_file",
                              "discussions": "chats", "reception": "inbox", "conteneur": "container",
                              "titre_tri": "triage_title", "consigne": "prompt", "attente_s": "wait_s",
                              "transcription_modele": "transcription_model",
                              "transcription_variable": "transcription_variable",
                              "transcription_fichier": "transcription_file"}),
    "supervision": ("supervision", {"frequence": "frequency", "heure": "hour", "heures": "hours", "jour": "day",
                                    "inactif_j": "idle_days", "sans_tour_j": "no_turn_days", "ligne_j": "line_days",
                                    "ancienne_j": "old_days", "anciennes_min": "old_min",
                                    "profondeur_max": "max_depth", "finir_j": "wrap_up_days",
                                    "consigne": "prompt"}),
    "commandes": ("commands", {"rex_tache": "task_rex"}),
    "dictee": ("dictation", {"commande": "command"}),
    "lecteur": ("reader", {"dossiers": "folders", "lecteur": "reader"}),
    "reseau": ("network", {**_ACTIF, "intervalle_court_s": "short_interval_s", "duree_courte_s": "short_duration_s",
                           "intervalle_long_s": "long_interval_s", "delai_sonde_s": "probe_delay_s",
                           "hotes": "hosts"}),
    "executeurs": ("executors", {"ecoute": "listen", "delai_perte_s": "loss_delay_s"}),
    "distant": ("remote", {"appareils": "devices", "gestes": "gestures", "nom_hote": "host_name",
                           "certificat": "certificate", "cle": "key", "resume": "summary", "hors_ligne": "offline"}),
}
_HARNAIS = {"commande": "command", "dossier": "folder", "modeles": "models", "familles": "families",
            "modele_defaut": "default_model", "journal": "log"}
_ROLE = {"harnais": "harness", "modele": "model", "repli": "fallback", "repli_harnais": "fallback_harness",
         "repli_modele": "fallback_model", "famille": "family"}
_POOL = {"nom": "name", "familles": "families"}
_SEC_EN = {en: fr for fr, (en, _) in TABLE.items()}
_DYNAMIQUES = {"harnais": _HARNAIS, "moteurs_par_role": _ROLE}  # `<section>.<nom libre>` : clés communes


def _cles_fr_en(chemin_fr: tuple[str, ...]) -> dict[str, str]:
    """Clés françaises → anglaises de la table désignée par `chemin_fr` (noms de sections en français)."""
    if not chemin_fr or chemin_fr[0] not in TABLE:
        return {}
    if chemin_fr[0] in _DYNAMIQUES:
        if len(chemin_fr) == 2:
            return _DYNAMIQUES[chemin_fr[0]]
        return _POOL if chemin_fr[0] == "harnais" and len(chemin_fr) == 3 and chemin_fr[2] == "pools" else {}
    return TABLE[chemin_fr[0]][1] if len(chemin_fr) == 1 else {}


def _inverse(carte: dict[str, str]) -> dict[str, str]:
    return {en: fr for fr, en in carte.items()}


def _fusion(base: dict, dessus: dict) -> dict:
    """`dessus` l'emporte ; les tables se fusionnent en profondeur."""
    sortie = dict(base)
    for k, v in dessus.items():
        sortie[k] = _fusion(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return sortie


def _table_interne(valeur, chemin_fr: tuple[str, ...]):
    if isinstance(valeur, list):  # `pools` : liste de tables
        return [_table_interne(x, chemin_fr + ("pools",)) if isinstance(x, dict) else x for x in valeur]
    if not isinstance(valeur, dict):
        return valeur
    en_fr = _inverse(_cles_fr_en(chemin_fr))
    sortie: dict = {}
    for passe in (0, 1):  # anciens noms d'abord, nouveaux ensuite : le nouveau l'emporte
        for k, v in valeur.items():
            if (k in en_fr) != bool(passe):
                continue
            nom = en_fr.get(k, k)
            sous = chemin_fr + (nom,)
            if chemin_fr[:1] == ("harnais",) and len(chemin_fr) == 2 and nom == "pools":
                v = _table_interne(v, chemin_fr)
            elif isinstance(v, dict):
                v = _table_interne(v, sous if not chemin_fr else chemin_fr + (nom,))
            sortie[nom] = _fusion(sortie[nom], v) if isinstance(v, dict) and isinstance(sortie.get(nom), dict) else v
    return sortie


def vers_interne(brut: dict) -> dict:
    """Le contenu TOML dans le nommage interne (français), quel que soit celui du fichier."""
    sortie: dict = {}
    for passe in (0, 1):
        for k, v in brut.items():
            if (k in _SEC_EN and _SEC_EN[k] != k) != bool(passe):
                continue
            nom = _SEC_EN.get(k, k)
            v = _table_interne(v, (nom,)) if isinstance(v, dict) else v
            sortie[nom] = _fusion(sortie[nom], v) if isinstance(v, dict) and isinstance(sortie.get(nom), dict) else v
    return sortie


def lire(chemin: str | Path) -> dict:
    """TOML du fichier, nommage interne. Lève `OSError` ou `tomllib.TOMLDecodeError` comme `tomllib`."""
    return vers_interne(tomllib.loads(Path(chemin).read_text(encoding="utf-8")))


# ---- migration d'un fichier existant -------------------------------------------------------------------------

_ENTETE = re.compile(r"^(\ufeff?\s*\[\[?\s*)([A-Za-z0-9_.\-]+)(\s*\]\]?\s*(?:#.*)?)$")
_ENTETE_COMMENTE = re.compile(r"^(\s*#\s*\[\[?\s*)([A-Za-z0-9_.\-]+)(\s*\]\]?\s*)$")
_CLE = re.compile(r"^(\s*(?:#\s*)?)([A-Za-z_][A-Za-z0-9_]*)(\s*=)")
_REF = re.compile(r"\[([a-z_]+(?:\.[a-z_*]+)*)\]")  # `[section]` cité dans la prose d'un commentaire
_MOT = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)`|\b([a-z]+_[a-z0-9_]+)\b")  # clé citée : entre accents graves, ou avec « _ »


def _chemin_fr(composants: list[str]) -> tuple[str, ...]:
    tete = _SEC_EN.get(composants[0], composants[0])
    return (tete, *composants[1:])


def _entete_en(composants: list[str]) -> list[str]:
    fr = _chemin_fr(composants)
    sortie = [TABLE[fr[0]][0] if fr[0] in TABLE else fr[0]]
    for i in range(1, len(fr)):
        sortie.append(_cles_fr_en(fr[:i]).get(fr[i], fr[i]))
    return sortie


_POINTE = re.compile(r"\b([a-z_]+)\.([a-z_]+)\b")  # `section.clé` citée dans la prose


def _prose(ligne: str, carte: dict[str, str]) -> str:
    """Commentaire : les clés et sections citées prennent leur nom anglais (la prose elle-même est traduite à part)."""
    def mot(m: re.Match) -> str:
        nom = m.group(1) or m.group(2)
        return m.group(0).replace(nom, carte[nom]) if nom in carte else m.group(0)

    def ref(m: re.Match) -> str:
        comp = m.group(1).split(".")
        return "[" + ".".join(_entete_en(comp)) + "]" if comp[0] in TABLE else m.group(0)

    def pointe(m: re.Match) -> str:
        en, cles = TABLE.get(m.group(1), ("", {}))
        return f"{en}.{cles[m.group(2)]}" if m.group(2) in cles else m.group(0)  # `compactage.py` : un fichier, pas une clé
    return _REF.sub(ref, _MOT.sub(mot, _POINTE.sub(pointe, ligne)))


def _entetes(lignes: list[str]) -> list[tuple[str, ...] | None]:
    """Pour chaque ligne, le chemin (nom interne) de l'en-tête — actif ou commenté — qui la suit, sinon `None`."""
    reperes: list[tuple[str, ...] | None] = []
    multi = False
    for ligne in lignes:
        corps = ligne.rstrip("\r\n")
        m = None if multi else (_ENTETE.match(corps) or _ENTETE_COMMENTE.match(corps))
        comp = _chemin_fr(m.group(2).split(".")) if m else None
        reperes.append(comp if comp and comp[0] in TABLE else None)
        for marque in ('"""', "'''"):
            if corps.count(marque) % 2:
                multi = not multi
    suivant: list[tuple[str, ...] | None] = [None] * len(lignes)
    courant = None
    for i in range(len(lignes) - 1, -1, -1):
        if reperes[i]:
            courant = reperes[i]
        elif lignes[i].strip() and not lignes[i].lstrip().startswith("#"):
            courant = None  # une ligne de donnée coupe le bloc : le commentaire d'avant n'est plus celui d'un en-tête
        suivant[i] = courant
    return suivant


def migrer_texte(texte: str) -> str:
    """Le même fichier au nommage anglais : commentaires, ordre, fins de ligne et valeurs restitués tels quels."""
    lignes = texte.splitlines(keepends=True)
    suivant = _entetes(lignes)
    sortie: list[str] = []
    chemin: tuple[str, ...] = ()
    multi = False  # dans une chaîne `\"\"\"` ou `'''` : aucune ligne n'est un en-tête ni une clé
    for i, ligne in enumerate(lignes):
        corps = ligne.rstrip("\r\n")
        fin = ligne[len(corps):]
        if not multi:
            actif = _ENTETE.match(corps)
            commente = None if actif else _ENTETE_COMMENTE.match(corps)
            if commente and _chemin_fr(commente.group(2).split("."))[0] not in TABLE:
                commente = None
            if actif or commente:
                m = actif or commente
                comp = m.group(2).split(".")
                chemin = _chemin_fr(comp)
                ligne = m.group(1) + ".".join(_entete_en(comp)) + m.group(3) + fin
            else:
                carte = _cles_fr_en(chemin)
                m = _CLE.match(corps)
                if m and m.group(2) in carte:
                    ligne = m.group(1) + carte[m.group(2)] + corps[m.end(2):] + fin
                if corps.lstrip().startswith("#"):
                    ligne = _prose(ligne, {**_cles_fr_en(suivant[i] or ()), **carte})
                elif chemin[:1] == ("harnais",) and "{" in corps:  # `pools = [ { nom = …, familles = … } ]`
                    ligne = re.sub(r"\{\s*nom(\s*=)", r"{ name\1", ligne)
                    ligne = re.sub(r"(,\s*)familles(\s*=)", r"\1families\2", ligne)
        for marque in ('"""', "'''"):
            if corps.count(marque) % 2:
                multi = not multi
        sortie.append(ligne)
    return "".join(sortie)


@sous_verrou_config  # INV-INTERFACE-2 : une écriture de réglage ne s'intercale pas dans la migration
def migrer_fichier(chemin: Path) -> int:
    """Passe `config.toml` au nommage anglais. Renvoie le nombre de lignes changées (0 : rien à faire).
    INV-CONFIG-1 : copie `config.toml.bak` d'abord ; le fichier n'est remplacé que si son contenu, relu, est
    identique à l'ancien (aucune clé perdue). Ne montre aucune valeur."""
    try:
        ancien = chemin.read_bytes().decode("utf-8")
        avant = tomllib.loads(ancien)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return 0
    nouveau = migrer_texte(ancien)
    if nouveau == ancien:
        return 0
    try:
        apres = tomllib.loads(nouveau)
    except tomllib.TOMLDecodeError:
        return 0
    if vers_interne(avant) != vers_interne(apres):
        return 0
    copie = chemin.with_name(chemin.name + ".bak")
    n = 1
    while copie.exists():  # une sauvegarde plus ancienne n'est jamais écrasée
        n += 1
        copie = chemin.with_name(f"{chemin.name}.bak{n}")
    try:
        ecrire_atomique(copie, ancien)
        ecrire_atomique(chemin, nouveau)
    except OSError:  # un fichier en lecture seule reste lisible : l'ancien nommage continue de servir
        return 0
    return sum(a != b for a, b in zip(ancien.splitlines(), nouveau.splitlines(), strict=False))


# ---- écritures : le nom que le fichier emploie déjà ------------------------------------------------------------

def _corps(lignes: list[str], section: str) -> list[str]:
    """Lignes de `[section]` (nom tel qu'écrit dans le fichier), de son en-tête à la section suivante."""
    debut = next((i for i, x in enumerate(lignes) if re.match(rf"^﻿?\s*\[{re.escape(section)}\]\s*(#.*)?$", x.rstrip("\r\n"))), None)
    if debut is None:
        return []
    fin = next((j for j in range(debut + 1, len(lignes)) if lignes[j].lstrip().startswith("[")), len(lignes))
    return lignes[debut:fin]


def pour_fichier(texte: str, section: str) -> tuple[str, dict[str, str]]:
    """(nom de la section, {clé française : clé à écrire}) pour `section` (nommage interne, pointé) dans ce fichier.
    Le fichier garde son nommage : une section ou une clé déjà écrite en français reste en français ; une section
    ou une clé neuve s'écrit en anglais. L'ancien et le nouveau nom d'une même clé ne coexistent jamais (le nouveau
    l'emporterait à la lecture : l'écriture serait perdue)."""
    fr = tuple(section.split("."))
    en = (TABLE[fr[0]][0], *fr[1:]) if fr[0] in TABLE else fr
    lignes = texte.splitlines()
    corps_fr, corps_en = _corps(lignes, ".".join(fr)), _corps(lignes, ".".join(en))
    nom = ".".join(fr) if (corps_fr and not corps_en) else ".".join(en)
    corps = corps_en or corps_fr
    carte = _cles_fr_en(fr)
    presentes = {m.group(2) for x in corps[1:] if (m := _CLE.match(x)) and not x.lstrip().startswith("#")}
    return nom, {cle: (cle if (cle in presentes and en_ not in presentes) else en_) for cle, en_ in carte.items()}
