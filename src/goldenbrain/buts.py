"""But d'une séance confiée : champ `but:` de la fiche, premier envoi `/goal`, règles de proactivité.

Rôle : lire et poser le but d'une tâche (une ligne : le but et son critère d'achèvement vérifiable, clé gérée
`but`) ou d'un projet (`but:` de son `contexte.md`, écrit par l'utilisateur) ; confronter la fiche au but : une tâche
terminée par son agent dont le but n'est pas confirmé par l'utilisateur (`but_verifie`) reste à vérifier ; au premier tour d'une conversation neuve, faire précéder la mission de `/goal <but>` (harnais qui
connaît `/goal`) ou placer le but en tête de la mission (les autres) ; porter la règle de proactivité des
agents et celle des lanceurs (Manager, chat de projet).
Frontières : aucune écriture hors `Vault.modifier` ; aucun HTTP ; la file est celle du moteur, ordre conservé.
Invariants portés : INV-BUT-1, INV-BUT-2, INV-BUT-3.
"""

from __future__ import annotations

from dataclasses import replace

from . import commandes, fiches, langues
from .vault import Invalide, aujourdhui

CLE = "but"
VERIFIE = "but_verifie"  # INV-BUT-3 : jour où l'utilisateur a confirmé que le but est tenu
MAX = 300  # une ligne lisible sur la fiche ; au-delà, c'est une mission, pas un but

# INV-BUT-2 : consigne des lanceurs (Manager, managers intermédiaires du chat de projet), en français comme
# la consigne du Manager (`consigne_tri.TRI`) et les gestes du pilotage.
LANCEUR = """[But et proactivité] Toute tâche que tu confies (`orch creer … --lancer --mission`, `orch deleguer`) \
porte un but : formuler un but d'une ligne avec son critère d'achèvement vérifiable (« <but> — atteint quand \
<critère> ») et le passer par `--but "…"`. Quand un agent te pose une question, répondre soi-même au réversible \
et sans enjeu (choix technique, ordre, formulation, option par défaut raisonnable) en notant l'hypothèse ; ne \
remonte à l'utilisateur que l'irréversible, ce qui engage de l'argent, un tiers, une publication ou une décision \
de fond, en UNE question groupée avec ta recommandation."""


def ligne(texte) -> str:
    """Le but sur une seule ligne, espaces resserrés ; vide = pas de but."""
    s = " ".join(str(texte or "").split())
    if len(s) > MAX:
        raise Invalide(langues.t("serveur.but.trop_long", n=MAX))
    return s


def lire(fm: dict) -> str:
    return " ".join(str(fm.get(CLE) or "").split())


def champ(texte) -> dict:
    """Clé à poser à la création ; rien si le but est vide."""
    return {CLE: s} if (s := ligne(texte)) else {}


def poser(vault, ident: str, texte) -> None:
    """INV-VAULT-1 : la clé `but` change (vide = retirée), ligne à ligne ; un autre but efface la confirmation
    (INV-BUT-3 : elle portait sur l'ancien)."""
    nouveau = ligne(texte)
    maj = {CLE: nouveau or None}
    if nouveau != lire(vault.tache(ident).fm):
        maj[VERIFIE] = None
    vault.modifier(ident, maj)


def a_verifier(vault, t) -> bool:
    """INV-BUT-3 : tâche terminée par son agent, au but non confirmé par l'utilisateur. Une tâche mise à `fait`
    à la main (sans session) est déjà validée : l'utilisateur est son propre validateur."""
    return bool(lire(t.fm)) and vault.a_valider(t) and not str(t.fm.get(VERIFIE) or "").strip()


def confirmer(vault, ident: str) -> None:
    """INV-BUT-3 : geste humain « le but est tenu » ; ne change aucun statut."""
    t = vault.tache(ident)
    if not lire(t.fm):
        raise Invalide(langues.t("serveur.but.aucun"))
    vault.modifier(ident, {VERIFIE: aujourdhui().isoformat()})


def du_projet(vault, t) -> str:
    """INV-BUT-3 : `but:` du `contexte.md` du projet d'une tâche de pilotage (chat de projet) ; vide sinon."""
    if not t.pilotage or t.conteneur not in vault.index()[1]:
        return ""
    chemin = vault.racine / t.conteneur / vault.cfg.contexte
    return lire(fiches.frontmatter(fiches.lire(chemin))) if chemin.is_file() else ""


def consigne() -> str:
    """INV-BUT-2 : règle de proactivité, jointe à la consigne de tout agent lancé par GoldenBrain."""
    return "\n" + langues.t("serveur.but.consigne")


def preceder(moteur, ident: str, envoi, t, nom: str, session, choix):
    """INV-BUT-1 : premier tour d'une conversation neuve d'une tâche qui porte un but. Harnais qui connaît
    `/goal` : ce tour envoie `/goal <but>` seul (INV-COMMANDES-2) et la mission repart en tête de file, juste
    après ; sinon le but est placé en tête de la mission. Rend l'envoi du tour."""
    b = lire(t.fm) or du_projet(moteur.vault, t)
    if (not b or session or choix or envoi.mandat or envoi.pour or getattr(envoi, "but_pose", False)
            or commandes.native(nom, envoi.texte)):
        return envoi
    envoi.but_pose = True  # une seule fois, même si le tour du but échoue avant d'ouvrir une session
    if "goal" not in commandes.HARNAIS.get(nom, {}):
        tete = replace(envoi, texte=langues.t("serveur.but.tete", but=b) + "\n\n" + envoi.texte)
        tete.but_pose = True
        return tete
    moteur.files[ident].appendleft(envoi)
    goal = replace(envoi, texte=f"/goal {b}", reply_to="")
    goal.but_pose = goal.but_goal = True
    return goal


def sans_fiche(envoi, final, erreur) -> bool:
    """Le tour `/goal` réussi n'a rendu aucune fiche : ni statut ni relance de fiche, la mission suit
    (INV-EXEC-12) ; en échec, il se conclut comme tout tour."""
    return bool(getattr(envoi, "but_goal", False)) and not erreur and fiches.analyser_rendu(final or "") is None
