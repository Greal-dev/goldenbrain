"""Commande `gb` : la même application, pour le terminal et pour les agents."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config, liens, plateforme, rangement
from .cerveau import Erreur

AIDE = """gb — GoldenBrain Zéro : tâches, notes et agents d'un second cerveau.

Lire
  gb recents [--nombre N]               tâches par dernière activité, la plus récente d'abord
  gb aujourdhui                         ce qui attend, tourne, arrive à échéance
  gb importantes                        tâches marquées d'une étoile
  gb favoris                            fichiers marqués favoris
  gb arbre [niveau] [--profondeur N]    niveaux et nombre de tâches ouvertes
  gb taches [niveau] [--closes]         tâches du niveau et des niveaux inférieurs
  gb tache <id>                         brief et registre d'une tâche
  gb notes [niveau]                     notes du niveau
  gb chercher <texte>                   tâches et notes
  gb ouvrir <chemin>                    ouvre sur le poste un fichier ou un dossier (jamais un exécutable)
Écrire
  gb creer <niveau> "<titre>" --fini "<critère de fin>" [--fini …] --etape "<étape>" [--etape …]
                                        [--corps TEXTE|-] [--echeance AAAA-MM-JJ] [--priorite haute|basse]
                                        [--routine "quotidien 08:00"] [--automatisation "commande"]
                                        [--parent <id de la tâche mère>]
  gb cocher [<id>] fini|deroule <n>     coche une case de la Definition of Done ou du déroulé (--non : décoche)
  gb etat [<id>] "<texte>"              réécrit la zone État de la tâche
  gb statut [<id>] <valeur>             change le statut (« terminé » exige la Definition of Done cochée)
  gb importante [<id>] [--non]          marque la tâche d'une étoile (--non : la retire)
  gb favori <chemin> [--non]            marque un fichier favori (--non : le retire)
  gb reporter <id> [AAAA-MM-JJ]         cache la tâche des listes jusqu'à cette date ; sans date : lève le report
  gb valider <id>                       valide une tâche terminée : registre versé à l'historique, fichier archivé
  gb projet <niveau> "<nom>" [--objectif TEXTE|-]   crée un projet : un dossier et sa fiche
  gb deplacer <id|chemin> <niveau>      range une tâche (avec ses sous-tâches et sa conversation), une note ou un
                                        document dans un autre projet ; les liens suivent (--confirmer : fichier protégé)
  gb supprimer <id|chemin>              met une tâche, une note ou un document à la corbeille (réservé à l'utilisateur)
  gb registre [<id>] "<une ligne>"      consigne une action (200 caractères au plus)
  gb modifier <id> [--echeance …] [--routine …] [--automatisation …] [--priorite haute|basse|""]
                                        [--occurrence tache|""]   (tache : une sous-tâche datée par occurrence)
  gb corriger <id> "<passage exact>" "<nouveau passage>"   retouche le texte d'une tâche (procédure d'une routine…)
  gb note <niveau> "<titre>" [--contenu TEXTE|-]
  gb lien <niveau> "<titre>" <adresse>   range un site comme un fichier (https://…), qui s'ouvre d'un clic
Piloter
  gb lancer <id> ["consigne"] [--profil P] [--modele M] [--attendre]    confie la tâche à un harnais
  gb parler <niveau> "message" [--profil P] [--modele M] [--attendre]   parle au responsable d'un niveau
  gb modeles <profil>                   modèles proposés par un profil
  gb automatiser <id>                   exécute l'automatisation de la tâche
  gb stop <id|d:niveau>                 arrête l'exécution en cours
  gb profils                            profils de harnais, défaut, épuisés
  gb defaut <profil>                    choisit le profil par défaut
  gb reactiver <profil>                 lève l'épuisement d'un profil
Système
  gb init <chemin du cerveau> [--forcer]   détecte les conventions, écrit la configuration
  gb servir                             interface web et routines
  gb routines [pause|reprise]           état et prochaines occurrences ; suspend ou reprend tous les déclenchements
  gb occurrence <id>                    lance maintenant une occurrence d'une routine (essai, rattrapage)
  gb interrompues                       exécutions coupées par un arrêt du service
  gb reprendre <n> [--ecarter]          relance (ou écarte) l'exécution interrompue n° n
  gb appareils                          téléphones associés à l'accès distant
  gb appareil ajouter ["<nom>"]         code d'association d'un téléphone (deux minutes, une fois)
  gb appareil revoquer <nom>|--tous     coupe aussitôt l'accès d'un téléphone, ou de tous
  gb redemarrer [--maintenant]          redémarre le service quand plus rien ne tourne (jamais pendant un travail)
  gb menage                             purge conversations et brouillons périmés
  gb alleger [niveau] [--appliquer]     relève (ou retire) les propriétés de tâches vides ou qui redisent leur dossier
  gb indexer                            relève maintenant l'index des documents des racines miroir

<id> : chemin relatif de la tâche, ou son nom de fichier s'il est unique.
<niveau> : chemin relatif d'un dossier ; . pour la racine.
Dans une exécution, $GB_TACHE désigne la tâche courante : l'<id> devient facultatif.
Dans une conversation, un message qui commence par « / » est une commande : /harnais, /model, /nouveau,
/stop, /aide sont traitées par l'application ; toute autre est transmise au harnais (ex. /compact).
Fichiers de travail éphémères : dans $GB_BROUILLON, jamais dans le cerveau.
"""


def _niveau(v: str) -> str:
    return "" if v in (".", "/", "racine") else plateforme.barres(v).strip("/")


def _fichier_a_deplacer(cer, arg: str) -> dict | None:
    """Note ou document désigné par son chemin, ici ou en ligne ; None : c'est une tâche."""
    arg = plateforme.barres(arg)
    if (cer.resoudre(arg)).is_file():
        return None if cer.dans_dossier_de_taches(arg) else {"chemin": arg, "source": "cerveau"}
    if "." in os.path.basename(arg) and not arg.endswith(".md"):
        d, _, nom = arg.rpartition("/")
        for i in range(len(cer.miroirs)):
            if any(x[0] == nom for x in cer.index.fichiers(i, d)):
                return {"chemin": arg, "source": f"miroir:{i}"}
    return None


def _url(app) -> str:
    s = app.cfg["serveur"]
    return os.environ.get("GB_URL") or f"http://{s['hote']}:{s['port']}"


def _http(app, methode: str, route: str, corps: dict | None = None, delai: float = 10):
    donnees = json.dumps(corps or {}).encode() if methode != "GET" else None
    r = urllib.request.Request(_url(app) + "/api/" + route, data=donnees, method=methode,
                               headers={"X-GB": "1", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=delai) as rep:
            return json.loads(rep.read())
    except urllib.error.HTTPError as e:
        try:
            message = json.loads(e.read()).get("erreur", str(e))
        except ValueError:
            message = str(e)
        raise Erreur(message)


def _serveur_actif(app) -> bool:
    try:
        _http(app, "GET", "etat", delai=1.5)
        return True
    except (OSError, Erreur, ValueError):
        return False


def _occupe(etat: dict) -> bool:
    """Un redémarrage couperait une exécution, ou perdrait un vocal en attente de transcription."""
    return bool(etat["actives"] or (etat.get("telegram") or {}).get("vocaux")
                or etat.get("dictees_en_cours"))


def _signaler(app):
    try:
        _http(app, "POST", "signal", delai=0.8)
    except (OSError, Erreur, ValueError):
        pass


def _ligne(t: dict) -> str:
    marques = ("▶ " if t.get("active") else "") + ("↻ " if t.get("routine_active") else "")
    echeance = f"  ⏱ {t['echeance']}" if t["echeance"] else ""
    return f"[{t['libelle']}] {marques}{t['titre']}{echeance}\n    {t['id']}"


def _id(ident: str | None, app) -> str:
    ident = ident or os.environ.get("GB_TACHE")
    if not ident:
        raise Erreur("identifiant de tâche requis (ou variable GB_TACHE)")
    return app.cerveau.id_tache(ident)


def _texte(valeur: str | None) -> str:
    return sys.stdin.read() if valeur == "-" else (valeur or "")


def _piloter(app, cible: str, texte: str, profil: str | None, attendre: bool,
             modele: str | None = None) -> int:
    """Passe par le serveur s'il tourne (il tient les processus), sinon exécute sur place."""
    route = "conversation?cible=" + urllib.request.quote(cible, safe="")
    if _serveur_actif(app):
        depuis = len(_http(app, "GET", route)["evenements"])
        r = _http(app, "POST", "message", {"cible": cible, "texte": texte, "profil": profil,
                                           **({"origine": "agent"} if os.environ.get("GB_CIBLE") else {}),
                                           **({"modele": modele} if modele is not None else {})})
        print(f"Lancé avec le profil {r['profil']}.", file=sys.stderr)
        if not attendre:
            return 0
        while True:
            time.sleep(2)
            conv = _http(app, "GET", route, delai=30)
            if not conv["active"]:
                break
        evs = conv["evenements"][depuis:]
    else:
        depuis = len(app.executions.conversation(cible)["evenements"])
        app.executions.message(cible, texte, profil, attendre=True, modele=modele)
        evs = app.executions.conversation(cible)["evenements"][depuis:]
    code = 0
    for ev in evs:
        if ev["t"] == "texte":
            print(ev["texte"])
        elif ev["t"] in ("erreur", "systeme") and ev["texte"]:
            print(f"[{ev['t']}] {ev['texte']}", file=sys.stderr)
        elif ev["t"] == "fin":
            code = ev.get("code") or 0
            for f in ev.get("fichiers", []):
                print(f"[fichier {f['etat']}] {f['chemin']}", file=sys.stderr)
    return 1 if code else 0


def _analyseur() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gb", add_help=False)
    sp = p.add_subparsers(dest="commande")

    def cmd(nom, *arguments):
        s = sp.add_parser(nom, add_help=False)
        for noms, options in arguments:
            s.add_argument(noms, **options)

    def pos(n, **k):
        return n, k

    def opt(n, **k):
        return n, {"default": None, **k}

    def drapeau(n):
        return n, {"action": "store_true"}

    def plusieurs(n):
        return n, {"action": "append", "default": []}
    cmd("init", pos("chemin"), drapeau("--forcer"))
    cmd("servir")
    cmd("aujourdhui")
    cmd("recents", opt("--nombre", type=int))
    cmd("importantes")
    cmd("favoris")
    cmd("favori", pos("chemin"), drapeau("--non"))
    cmd("importante", pos("id", nargs="?"), drapeau("--non"))
    cmd("reporter", pos("id"), pos("date", nargs="?", default=""))
    cmd("arbre", pos("niveau", nargs="?", default=""), opt("--profondeur", type=int))
    cmd("taches", pos("niveau", nargs="?", default=""), drapeau("--closes"), drapeau("--json"))
    cmd("tache", pos("id"), drapeau("--json"))
    cmd("notes", pos("niveau", nargs="?", default=""))
    cmd("chercher", pos("texte", nargs="+"))
    cmd("creer", pos("niveau"), pos("titre"), opt("--corps"), opt("--echeance"), opt("--routine"),
        opt("--automatisation"), opt("--parent"), opt("--priorite"), plusieurs("--fini"), plusieurs("--etape"))
    cmd("cocher", pos("arguments", nargs="+"), drapeau("--non"))
    cmd("etat", pos("arguments", nargs="+"))
    cmd("valider", pos("id"))
    cmd("supprimer", pos("id"))
    cmd("projet", pos("niveau"), pos("nom"), opt("--objectif"))
    cmd("deplacer", pos("id"), pos("niveau"), drapeau("--confirmer"))
    cmd("statut", pos("arguments", nargs="+"))
    cmd("registre", pos("arguments", nargs="+"))
    cmd("modifier", pos("id"), opt("--echeance"), opt("--routine"), opt("--automatisation"), opt("--priorite"),
        opt("--occurrence"))
    cmd("corriger", pos("id"), pos("ancien"), pos("nouveau"))
    cmd("note", pos("niveau"), pos("titre"), opt("--contenu"))
    cmd("lien", pos("niveau"), pos("titre"), pos("adresse"))
    cmd("lancer", pos("id"), pos("consigne", nargs="?", default=""), opt("--profil"), opt("--modele"),
        drapeau("--attendre"))
    cmd("parler", pos("niveau"), pos("message"), opt("--profil"), opt("--modele"), drapeau("--attendre"))
    cmd("modeles", pos("profil"))
    cmd("indexer")
    cmd("ouvrir", pos("chemin"))
    cmd("alleger", pos("niveau", nargs="?", default=""), drapeau("--appliquer"))
    cmd("routines", pos("action", nargs="?", default=""))
    cmd("occurrence", pos("id"))
    cmd("interrompues")
    cmd("reprendre", pos("numero", type=int), drapeau("--ecarter"))
    cmd("appareils")
    cmd("appareil", pos("action"), pos("nom", nargs="?", default=""), drapeau("--tous"))
    cmd("redemarrer", drapeau("--maintenant"))
    cmd("automatiser", pos("id"))
    cmd("stop", pos("cible"))
    cmd("profils")
    cmd("defaut", pos("profil"))
    cmd("reactiver", pos("profil"))
    cmd("menage")
    return p


def main(argv: list[str] | None = None) -> int:
    plateforme.console_utf8()
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("aide", "-h", "--help", "help"):
        print(AIDE)
        return 0
    try:
        args = _analyseur().parse_args(argv)
    except SystemExit:
        print("Commande non reconnue. `gb aide` liste les commandes.", file=sys.stderr)
        return 2
    try:
        return _executer(args) or 0
    except Erreur as e:
        print(f"gb : {e}", file=sys.stderr)
        return 1
    except PermissionError as e:
        if not plateforme.fichier_occupe(e):
            raise
        print("gb : fichier ouvert dans un autre programme : fermez-le, puis recommencez", file=sys.stderr)
        return 1


def _executer(args) -> int | None:
    c = args.commande
    if c == "init":
        racine = Path(args.chemin).expanduser().resolve()
        if not racine.is_dir():
            raise Erreur(f"dossier introuvable : {racine}")
        chemin = config.ecrire_config_initiale(racine, forcer=args.forcer)
        print(f"Configuration écrite : {chemin}\nVérifiez-la, puis : gb servir")
        return 0
    from .api import Application, servir
    app = Application()
    cer, ex = app.cerveau, app.executions
    if c == "servir":
        servir(app)
    elif c == "aujourdhui":
        a = _http(app, "GET", "aujourdhui") if _serveur_actif(app) else app.aujourdhui()
        for cle, titre in (("attente", "Attend ma réponse"), ("a_valider", "À valider"), ("actives", "En cours d'exécution"),
                           ("echeances", "Échéances"), ("routines", "Routines")):
            if a[cle]:
                print(f"\n== {titre} ==")
                for t in a[cle]:
                    print(_ligne(t))
        if a["a_trier"]:
            print("\n== Fichiers à trier ==")
            for f in a["a_trier"]:
                print(f"{f['chemin']}  ({f['titre']})")
    elif c == "importantes":
        for t in app.importantes()["taches"]:
            print(_ligne(t))
    elif c == "favoris":
        for f in app.favoris.liste()["fichiers"]:
            print(f["chemin"] + ("  (en ligne)" if f["source"].startswith("miroir:") else "")
                  + ("  (introuvable)" if f["absent"] else ""))
    elif c == "favori":
        source = next((f["source"] for f in app.favoris.liste()["fichiers"] if f["chemin"] == args.chemin.strip("/")), None) \
            if args.non else (_fichier_a_deplacer(cer, args.chemin) or {}).get("source")
        r = app.favoris.marquer(args.chemin, source or "cerveau", not args.non)
        print(f"{'Favori' if r['favori'] else 'Retiré des favoris'} : {r['chemin']}")
        _signaler(app)
    elif c == "reporter":
        t = cer.modifier_tache(_id(args.id, app), {"reporte": args.date})
        print(f"{t['titre']} : " + (f"reportée au {t['reporte']}" if t["reporte"] else "report levé"))
        _signaler(app)
    elif c == "importante":
        t = cer.modifier_tache(_id(args.id, app), {"importante": "" if args.non else "oui"})
        print(f"{'★' if t['importante'] else '☆'} {t['titre']}")
        _signaler(app)
    elif c == "recents":
        for t in app.recents(limite=args.nombre or 20)["taches"]:
            print(f"{t['activite'][:16].replace('T', ' ')}  " + _ligne(t))
    elif c == "arbre":
        cible = _niveau(args.niveau)

        def trouver(n):
            if n["chemin"] == cible:
                return n
            for e in n["enfants"]:
                r = trouver(e)
                if r:
                    return r

        def afficher(n, prof):
            print(f"{'  ' * prof}{n['nom']}  ({n['ouvertes_total']})")
            if args.profondeur is None or prof < args.profondeur:
                for e in n["enfants"]:
                    afficher(e, prof + 1)
        n = trouver(cer.arbre())
        if not n:
            raise Erreur(f"niveau introuvable : {cible}")
        afficher(n, 0)
    elif c == "taches":
        n = app.niveau(_niveau(args.niveau))

        def garde(ts):
            return [t for t in ts if args.closes or t["groupe"] != "clos"]
        if args.json:
            print(json.dumps({"taches": garde(n["taches"]), "sous_taches": garde(n["sous_taches"])},
                             ensure_ascii=False, indent=1))
            return 0
        print(f"== {n['nom']} — niveau {n['role']} ==")
        for t in garde(n["taches"]):
            print(_ligne(t))
        sous = garde(n["sous_taches"])
        if sous:
            print("\n== Niveaux inférieurs ==")
            for t in sous:
                print(_ligne(t))
    elif c == "tache":
        t = app.tache(args.id)
        if args.json:
            print(json.dumps(t, ensure_ascii=False, indent=1))
            return 0
        print(f"{t['titre']}\n{t['id']}\nStatut : {t['libelle']} ({t['statut']})"
              + (f" · échéance {t['echeance']}" if t["echeance"] else "")
              + (f" · routine {t['routine']}" if t["routine"] else "")
              + (f"\nAutomatisation : {t['automatisation']}" if t["automatisation"] else ""))
        print("\n" + t["corps"].strip())
        if t["registre"]:
            print("\n== Registre ==")
            for r in t["registre"]:
                print(f"{r['date']} · {r['auteur']} · {r['texte']}")
    elif c == "notes":
        for n in cer.niveau(_niveau(args.niveau))["notes"]:
            print(f"{n['modifie'][:10]}  {n['chemin']}")
    elif c == "chercher":
        r = cer.recherche(" ".join(args.texte))
        for t in r["taches"]:
            print(_ligne(t))
        for n in r["notes"]:
            print(f"[note] {n['chemin']}")
    elif c == "creer":
        champs = {k: getattr(args, k) for k in ("echeance", "routine", "automatisation", "parent", "priorite")
                  if getattr(args, k)}
        t = cer.creer_tache(_niveau(args.niveau), args.titre, _texte(args.corps), fini=args.fini,
                            etapes=args.etape, **champs)
        _signaler(app)
        print(t["id"])
    elif c == "cocher":
        a = args.arguments          # [<id>] fini|deroule <n>  (n compté à partir de 1)
        if len(a) not in (2, 3) or a[-2] not in ("fini", "deroule") or not a[-1].isdigit():
            raise Erreur("gb cocher [<id>] fini|deroule <numéro>")
        t = cer.cocher(_id(a[0] if len(a) == 3 else None, app), a[-2], int(a[-1]) - 1, not args.non)
        print(f"Fini quand : {t['fini_faits']}/{t['fini_total']} · Déroulé : {t['etapes_faites']}/{t['etapes_total']}")
        _signaler(app)
    elif c == "etat":
        a = args.arguments
        if len(a) > 2:
            raise Erreur('gb etat [<id>] "<texte>" — mettez le texte entre guillemets')
        cer.ecrire_zone(_id(a[0] if len(a) == 2 else None, app), "etat", _texte(a[-1]))
        print("État mis à jour.")
        _signaler(app)
    elif c == "valider":
        valide = app.cfg["taches"]["roles"].get("valide")
        if not valide:
            raise Erreur("aucun statut de validation configuré")
        r = cer.modifier_tache(args.id, {"statut": valide})
        a = r.get("archivee") or {}
        print(f"Validée : {a.get('lignes', 0)} ligne(s) versée(s) dans {a.get('historique')}"
              + (f" ; fichier archivé dans {a['archive']}" if a.get("archive") else ""))
        _signaler(app)
    elif c == "deplacer":
        niveau, fichier = _niveau(args.niveau), _fichier_a_deplacer(cer, args.id)
        if fichier:
            corps = {**fichier, "niveau": niveau, "confirmer": args.confirmer}
            r = _http(app, "POST", "deplacement", corps, delai=90) if _serveur_actif(app) else ex.deplacer_fichier(**corps)
        else:
            ident = cer.id_tache(args.id)       # le service sait si un agent y travaille
            r = _http(app, "POST", "deplacement", {"id": ident, "niveau": niveau}, delai=40) if _serveur_actif(app) \
                else ex.deplacer_tache(ident, niveau)
        print(r.get("id") or r["chemin"])
    elif c == "projet":
        r = rangement.creer_projet(cer, _niveau(args.niveau), args.nom, _texte(args.objectif))
        _signaler(app)
        print(r["chemin"])
    elif c == "supprimer":
        if os.environ.get("GB_CIBLE"):
            raise Erreur("la suppression est réservée à l'utilisateur : propose-la-lui")
        f = _fichier_a_deplacer(cer, args.id)
        if f:
            if cer.classe(f["chemin"])["protege"]:
                raise Erreur("fichier de données protégé : supprimez-le depuis l'interface, qui demande confirmation")
            r = _http(app, "POST", "suppression", f, delai=40) if _serveur_actif(app) else ex.supprimer_fichier(**f)
            print(f"À la corbeille : {r['chemin']}")
            return 0
        ident = cer.id_tache(args.id)        # le service sait si un agent y travaille
        r = _http(app, "POST", "suppression", {"id": ident}, delai=40) if _serveur_actif(app) else ex.supprimer_tache(ident)
        print(f"À la corbeille : {r['titre']}")
    elif c in ("statut", "registre"):
        a = args.arguments
        if len(a) > 2:
            raise Erreur(f"gb {c} [<id>] <valeur> — mettez le texte entre guillemets")
        ident = _id(a[0] if len(a) == 2 else None, app)
        if c == "statut":
            t = cer.modifier_tache(ident, {"statut": a[-1]})
            print(f"{t['id']} : {t['libelle']}")
        else:
            cer.registre(ident, a[-1], os.environ.get("GB_PROFIL") or "moi")
            print("Consigné.")
        _signaler(app)
    elif c == "modifier":
        champs = {k: getattr(args, k) for k in ("echeance", "routine", "automatisation", "priorite", "occurrence")
                  if getattr(args, k) is not None}
        t = cer.modifier_tache(args.id, champs)
        _signaler(app)
        print(t["id"])
    elif c == "corriger":
        print(cer.corriger(args.id, args.ancien, args.nouveau)["id"])
        _signaler(app)
    elif c == "note":
        r = cer.creer_note(_niveau(args.niveau), args.titre, _texte(args.contenu))
        _signaler(app)
        print(r["chemin"])
    elif c == "lien":
        r = cer.creer_lien(_niveau(args.niveau), args.titre, args.adresse)
        _signaler(app)
        print(r["chemin"])
    elif c == "lancer":
        ident = cer.id_tache(args.id)
        return _piloter(app, "t:" + ident, args.consigne or "Traite la tâche.", args.profil, args.attendre,
                        args.modele)
    elif c == "parler":
        return _piloter(app, "d:" + _niveau(args.niveau), args.message, args.profil, args.attendre,
                        args.modele)
    elif c == "modeles":
        from . import harnais
        for m in harnais.modeles(app.cfg, args.profil):
            print(m["id"] + ("" if m["libelle"] == m["id"] else f"  ({m['libelle']})"))
    elif c == "interrompues":
        a = _http(app, "GET", "aujourdhui") if _serveur_actif(app) else app.aujourdhui()
        for e in a["interrompues"]:
            print(f"{e['i'] + 1}. {e['quand'][:16].replace('T', ' ')}  {e['titre']}  ({e['cible']})\n     {e['texte'][:140]}")
        if not a["interrompues"]:
            print("Aucune exécution interrompue.")
    elif c == "reprendre":
        corps = {"i": args.numero - 1, "action": "ecarter" if args.ecarter else "relancer"}
        _http(app, "POST", "reprise", corps) if _serveur_actif(app) else ex.reprendre(corps["i"], corps["action"])
        print("Écartée." if args.ecarter else "Relancée.")
    elif c == "appareils":
        a = _http(app, "GET", "appareils") if _serveur_actif(app) else app.appareils_du_poste()
        print("Accès distant : " + (f"ouvert sur {a['adresse']}" if a["actif"] else "fermé"))
        for x in a["appareils"]:
            print(f"{x['nom']}  (associé le {x['cree']}, vu le {x['vu']})")
        if not a["appareils"]:
            print("Aucun appareil associé.")
    elif c == "appareil":
        if args.action == "revoquer":
            if bool(args.nom) == args.tous:
                raise Erreur("gb appareil revoquer <nom>, ou --tous")
            n = app.appareils.revoquer(args.nom, args.tous)     # le fichier fait foi, serveur en marche ou non
            if args.tous and _serveur_actif(app):               # le code en cours vit dans le service
                _http(app, "POST", "appareils/revoquer", {"tous": True})
            _signaler(app)
            print(f"{n} appareil(s) révoqué(s) : accès coupé.")
        elif args.action == "ajouter":
            if not _serveur_actif(app):
                raise Erreur("le service doit tourner pour associer un appareil")
            r = _http(app, "POST", "appareils", {"nom": args.nom})
            print(f"Sur le téléphone, ouvrez {r['adresse']}\nou saisissez le code {r['code']} sur la page d'accueil "
                  f"(valable {r['expire_s']} secondes, une fois).")
        else:
            raise Erreur("gb appareil ajouter|revoquer")
    elif c == "redemarrer":
        while not args.maintenant and _serveur_actif(app) and _occupe(_http(app, "GET", "etat")):
            print("Des exécutions ou des transcriptions sont en cours : j'attends leur fin (Ctrl+C pour renoncer, --maintenant pour forcer).")
            time.sleep(20)
        if not plateforme.redemarrer_service() and (plateforme.WINDOWS or plateforme.MACOS):
            raise Erreur("le service n'est pas installé pour cette session : voir « Installation » dans README.md")
        print("Service redémarré.")
    elif c == "occurrence":
        ident = cer.id_tache(args.id)
        r = _http(app, "POST", "occurrence", {"id": ident}) if _serveur_actif(app) else ex.routine(ident, attendre=True)
        print(f"Occurrence lancée ({r['mode']}) : {r['cible'][2:]}")
    elif c == "routines":
        if args.action in ("pause", "reprise"):
            app.etat.modifier(lambda d: d.__setitem__("routines_en_pause", args.action == "pause"))
            _signaler(app)
        elif args.action:
            raise Erreur("gb routines [pause|reprise]")
        a = app.aujourdhui()
        print("Routines : " + ("EN PAUSE (aucun déclenchement)" if a["routines_en_pause"] else "actives"))
        for t in a["routines"]:
            print(f"{t['prochaine'].replace('T', ' ')}  {t['routine']:<18} {t['titre'][:70]}")
    elif c == "alleger":
        bilan = cer.alleger(_niveau(args.niveau), appliquer=args.appliquer)
        compte: dict[str, int] = {}
        for b in bilan:
            for cle in b["retirees"]:
                compte[cle] = compte.get(cle, 0) + 1
        print(("Retiré" if args.appliquer else "À retirer (simulation ; --appliquer pour écrire)")
              + f" : {sum(compte.values())} ligne(s) dans {len(bilan)} tâche(s).")
        for cle, n in sorted(compte.items(), key=lambda x: -x[1]):
            print(f"  {cle:<20} {n}")
        if args.appliquer:
            _signaler(app)
    elif c == "ouvrir":
        base = os.environ.get("GB_TACHE") or ""
        chemin = args.chemin if args.chemin.startswith("~") else os.path.abspath(args.chemin)
        ref = chemin if os.path.exists(os.path.expanduser(chemin)) else args.chemin
        print(liens.ouvrir(app.cerveau, ref, base)["message"])
    elif c == "indexer":
        for i, m in enumerate(cer.index.miroirs):
            print(f"{m['racine']} : {cer.index.relever(i)} documents")
        _signaler(app)
    elif c == "automatiser":
        ident = cer.id_tache(args.id)
        if _serveur_actif(app):
            _http(app, "POST", "automatisation", {"id": ident})
            print("Automatisation lancée.")
        else:
            ex.automatiser(ident, attendre=True)
            print(app.tache(ident)["registre"][-1]["texte"])
    elif c == "stop":
        cible = args.cible if args.cible[:2] in ("t:", "d:") else "t:" + cer.id_tache(args.cible)
        if _serveur_actif(app):
            _http(app, "POST", "stop", {"cible": cible})
        print("Arrêt demandé.")
    elif c == "profils":
        for i, pr in enumerate(app.etat_general()["profils"], 1):
            etat = "non installé" if not pr["installe"] else (
                f"épuisé jusqu'au {pr['epuise_jusqua'][:16].replace('T', ' ')}" if pr["epuise_jusqua"]
                else "disponible")
            print(f"{i}. {pr['id']:<14} {pr['libelle']:<14} {etat}"
                  + ("  ← défaut" if pr["defaut"] else "") + ("" if pr["verifie"] else "  (format non vérifié)"))
    elif c == "defaut":
        app.regler_profils(defaut=args.profil)
        _signaler(app)
        print(f"Profil par défaut : {args.profil}")
    elif c == "reactiver":
        app.regler_profils(reactiver=args.profil)
        _signaler(app)
        print(f"Profil réactivé : {args.profil}")
    elif c == "menage":
        print(json.dumps(ex.menage(), ensure_ascii=False))
    return 0
