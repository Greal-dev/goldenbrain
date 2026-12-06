"""Volet « manager » : fil commun de l'assistant, lu et écrit depuis l'interface comme depuis Telegram.

Rôle : journal du fil (instructions de l'utilisateur, réponses de l'assistant, choix et gestes à boutons),
entrée d'une instruction tapée dans le volet, bouton Confirmer / Annuler / choix pressé dans le volet.
Frontières : l'assistant reste la tâche permanente du connecteur (`Connecteur.tache_tri`) : même
conversation, même entête (`telegram_assistant.entete`), mêmes gestes (`telegram_assistant.trancher`) ;
aucun appel direct à Telegram ici : ce qui naît dans le volet part par la file de `miroir` ; état dans
`<donnees>/etat/manager.json`, jamais dans le vault.
Invariants portés : INV-MANAGER-1 (un seul fil pour les deux canaux), INV-MANAGER-2 (un journal, chaque
message une fois, avec son canal d'origine), INV-TELEGRAM-3 (un geste n'est appliqué que sur un bouton
humain, une seule fois), INV-TELEGRAM-4 (nature posée par le code),
INV-PALIER-2 (échange contextualisé depuis une carte Kanban via `tache`), INV-VAULT-3.
"""

from __future__ import annotations

import datetime as dt
import json

from . import economie, fiches, langues, miroir, recent, sessions
from . import telegram_assistant as assistant
from .vault import Conflit, Invalide, NonTrouve

MESSAGES_MAX = 200  # le volet montre le fil récent ; la conversation complète reste celle de la tâche


class Fil:
    def __init__(self, conn):
        self.conn = conn
        self.chemin = conn.config.donnees / "etat" / "manager.json"
        try:
            etat = json.loads(self.chemin.read_text("utf-8"))
        except (OSError, ValueError):
            etat = {}
        self.etat = etat if isinstance(etat, dict) and isinstance(etat.get("messages"), list) \
            else {"n": 0, "messages": []}

    def _sauver(self) -> None:
        self.etat["messages"] = self.etat["messages"][-MESSAGES_MAX:]
        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        fiches.ecrire_atomique(self.chemin, json.dumps(self.etat, ensure_ascii=False))

    def prochain(self) -> int:
        return int(self.etat.get("n", 0)) + 1

    def ajouter(self, de: str, texte: str, canal: str, **extra) -> dict:
        """`de` : `vous` ou `manager` ; `canal` : `volet`, `telegram` ou `systeme` (l'assistant, une autre
        tâche) ; publié en direct (SSE). INV-MANAGER-2 : un message Telegram (`ref` = discussion:message)
        relu après une coupure n'est pas inscrit deux fois."""
        ref = extra.get("ref")
        if ref and (deja := next((x for x in self.etat["messages"] if x.get("ref") == ref), None)):
            return deja
        n = self.prochain()
        m = {"n": n, "de": de, "texte": texte, "canal": canal,
             "quand": dt.datetime.now().isoformat(timespec="seconds"), **extra}
        self.etat["n"] = n
        self.etat["messages"].append(m)
        self._sauver()
        self.conn.moteur.publier("manager", message=m)
        return m

    def clore(self, cle: str, issue: str) -> None:
        """Choix ou geste tranché (d'un canal ou de l'autre) : ses boutons tombent dans le volet."""
        for m in self.etat["messages"]:
            if m.get("cle") == cle and not m.get("issue"):
                m["issue"] = issue
                self._sauver()
                self.conn.moteur.publier("manager", message=m)

    def _etat_moteur(self, ident: str) -> tuple[bool, str, str, str]:
        m = self.conn.moteur
        if not ident:
            c = m.roles.choisir("tri")
            eff = f"{c.harnais} · {c.modele}" if c and c.modele else (c.harnais if c else "")
            return True, "", "", eff
        try:
            t = m.vault.tache(ident)
        except NonTrouve:
            return True, "", "", ""
        fm = t.fm
        impose = economie.impose(fm) or bool(fm.get("modele"))
        dec = m.economie.decider(t)
        eff = f"{dec.harnais} · {dec.modele}" if dec.modele else dec.harnais
        if not impose:
            return True, "", "", eff
        return False, str(fm.get("harnais") or ""), str(fm.get("modele") or ""), eff

    def public(self) -> dict:
        ident = str(self.conn.etat.get("tache_tri") or "")
        auto, harnais, modele, effectif = self._etat_moteur(ident)
        actif = bool(ident) and (ident in self.conn.moteur.actifs or ident in self.conn.moteur.tours)
        return {"messages": self.etat["messages"], "tache": ident or None,
                "en_cours": actif, "telegram": bool(self.conn.cfg.actif),
                "auto": auto, "harnais": harnais, "modele": modele, "effectif": effectif}

    def moteur(self, harnais: str | None = None, modele: str | None = None, auto: bool = False) -> dict:
        """Change l'assistant IA ou le modèle du manager, ou active le mode automatique (`auto=True`)."""
        ident = self.conn.tache_tri()
        m = self.conn.moteur
        if auto or (harnais == "" and not modele):
            if ident in m.actifs or ident in m.tours:
                raise Conflit(langues.t("serveur.moteur.seance_en_cours"))
            m.vault.modifier(ident, {"modele": None, "moteur_impose": None})
            t = m.vault.tache(ident)
            fam = m.economie.decider(t).famille or m.config.economie.famille_defaut
            echelons = list(dict.fromkeys([*m.config.credits.get(fam, []), m.config.moteur.harnais_defaut]))
            dispo = [h for h in echelons if h in m.registre and m.roles.installe(h)]
            origine = dispo[0] if dispo else m.config.moteur.harnais_defaut
            cible = next((h for h in dispo if not m.quota.epuise(h)), origine)
            maj = sessions.changement(t, m.sessions, cible if cible != m.config.moteur.harnais_defaut else "",
                                      None, m.config.moteur.harnais_defaut)
            maj.update(modele=None, moteur_impose=None, harnais_origine=origine if cible != origine else None,
                       moteur_motif="mode automatique du manager")
            m.vault.modifier(ident, maj)
            m.liberer(ident)
        else:
            m.changer_moteur(ident, harnais, modele)
        self.conn._sauver()
        etat = self.public()
        m.publier("manager", moteur={k: etat[k] for k in ("auto", "harnais", "modele", "effectif")})
        return etat

    def instruction(self, texte: str, tache: str | None = None) -> dict:
        """INV-TELEGRAM-4 : ce que l'utilisateur tape dans le volet est une instruction (code, pas agent)."""
        texte = texte.strip()
        if not texte:
            raise Invalide(langues.t("serveur.manager.message_vide"))
        if texte == assistant.NOUVEAU:
            m = self.ajouter("vous", texte, "volet")
            reponse = self.ajouter("manager", assistant.nouveau_fil(self.conn), "systeme")["texte"]
            miroir.reproduire(self.conn, miroir.depuis_volet(texte))
            miroir.reproduire(self.conn, reponse)
            return m
        visee = self.conn.moteur.vault.tache(tache.strip()) if (tache and tache.strip()) else None  # INV-VAULT-3
        extra = {"tache": visee.id, "tache_titre": visee.titre} if visee else {}
        attente = self.conn.etat.get("attente")
        # INV-MANAGER-2 : une question en attente se répond d'un canal ou de l'autre ; INV-PALIER-2 : un message écrit
        # depuis la carte d'une autre tâche ne répond pas à sa place.
        if attente and (not visee or visee.id == attente):
            self.conn.moteur.soumettre(attente, f"[Réponse du volet]\n[instruction] {texte}", humain=True)
            self.conn.etat.pop("attente", None)
            recent.geste_humain(self.conn.moteur, attente, hors=self.conn.etat.get("tache_tri"))  # INV-RECENT-2
            return self._du_volet(texte, **extra)
        ident = self.conn.tache_tri()
        # INV-MANAGER-1 : même tâche, même entête que Telegram ; seule l'étiquette du canal change.
        resume = self.conn.etat.get("resume", "")  # `entete` le consomme (pop) : à rendre si soumettre échoue
        ancienne = self.conn.etat.get("derniere")
        if visee:
            self.conn.etat["derniere"] = visee.id  # INV-PALIER-2 : la carte visée devient la dernière évoquée
        lignes = [*assistant.entete(self.conn, ident, texte), "[Instruction du volet]"]
        if visee:
            lignes.append(f"[Tâche visée depuis le Kanban] {visee.id} — {visee.titre}")
        lignes.append(f"[instruction] {texte}")
        try:
            self.conn.moteur.soumettre(ident, "\n".join(lignes), humain=True)
        except Exception:
            if resume:
                self.conn.etat["resume"] = resume
            if visee:
                if ancienne is None:
                    self.conn.etat.pop("derniere", None)
                else:
                    self.conn.etat["derniere"] = ancienne
            raise
        # Journalisé après soumettre : un échec ne laisse pas de doublon au renvoi (tour asynchrone, la réponse suit).
        return self._du_volet(texte, **extra)

    def _du_volet(self, texte: str, **extra) -> dict:
        """INV-MANAGER-2 : inscrit une fois, puis reproduit sur Telegram, préfixé « (depuis GoldenBrain) »."""
        m = self.ajouter("vous", texte, "volet", **extra)
        miroir.reproduire(self.conn, miroir.depuis_volet(texte))
        self.conn._sauver()
        return m

    def bouton(self, n: int, choix: str) -> dict:
        m = next((x for x in self.etat["messages"] if x.get("n") == n and x.get("cle")), None)
        if not m or m.get("issue"):
            raise Conflit(langues.t("serveur.telegram_assistant.choix_inactif"))
        texte, message = assistant.trancher(self.conn, m["cle"], choix)
        if message is None:
            raise Conflit(texte)
        miroir.retirer_clavier(self.conn, m["cle"])  # INV-MANAGER-2 : le même choix tombe sur Telegram
        if message:  # Valider / Renvoyer d'un compte rendu : rien à dire à l'assistant
            self.conn.moteur.soumettre(self.conn.tache_tri(), message, humain=True)
        return {"texte": texte}
