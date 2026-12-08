"""Quota épuisé : comptes écartés jusqu'à leur reprise, bascule unique d'un tour sur un autre moteur.

Rôle : retenir quel harnais (compte) a épuisé son quota et jusqu'à quand (`etat/quotas.json`) ;
choisir un moteur de secours (crédits de la famille, équilibrage du mode intelligent, comptes
épuisés exclus) ; relancer UNE fois le tour échoué d'une tâche dont le moteur n'est pas imposé ; idem pour un
harnais absent du poste (exécutable introuvable).
Frontières : écrit la fiche par `sessions.changement` (reprise avec préambule, `moteur_impose` retiré),
remet l'envoi en tête de file ; ne lance aucun harnais lui-même ; l'attente d'un moteur imposé
reste à `reveil` (INV-EXEC-10).
Invariants portés : INV-QUOTA-1 (au plus une bascule par tour et par compte, journalisée, jamais
pour un moteur imposé).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import replace

from . import echecs, economie, fiches, langues, sessions

log = logging.getLogger(__name__)
SANS_HEURE_S = 1800  # un quota sans heure de reprise écarte le compte 30 minutes


class Quotas:
    def __init__(self, moteur):
        self.m = moteur
        self.fichier = moteur.config.donnees / "etat" / "quotas.json"
        try:
            lu = json.loads(self.fichier.read_text("utf-8"))
        except (OSError, ValueError):
            lu = {}
        self.epuises: dict[str, str] = {str(h): str(a) for h, a in lu.items()} if isinstance(lu, dict) else {}
        self.essais: dict[str, set[str]] = {}  # tâche -> harnais déjà essayés depuis le dernier succès
        moteur.roles.quota = self  # INV-QUOTA-1 : secours des tours de rôle (revues, personas)

    # --- comptes épuisés -------------------------------------------------------------------
    # INV-QUOTA-1 : un harnais peut porter des réserves distinctes (`[harnais.<nom>] pools`, ordre = priorité :
    # Antigravity sert d'abord les modèles Claude, puis les modèles Google, chacun avec son crédit) ;
    # la clé d'un compte épuisé est alors « harnais:réserve ».
    def pools(self, harnais: str) -> list[dict]:
        p = (self.m.config.harnais.get(harnais) or {}).get("pools")
        return [x for x in p if isinstance(x, dict) and x.get("nom")] if isinstance(p, list) else []

    def cle(self, harnais: str, modele: str = "") -> str:
        """Clé du compte : la réserve du modèle servi (la première non épuisée à défaut de modèle connu)."""
        pools = self.pools(harnais)
        if not pools:
            return harnais
        m = (modele or "").split("@")[0].lower()
        trouve = next((x for x in pools if m and (str(x["nom"]).lower() in m
                                                  or m in {str(v).lower() for v in (x.get("familles") or {}).values()})), None)
        if not trouve:
            trouve = next((x for x in pools if not self._epuise_cle(f"{harnais}:{x['nom']}")), pools[0])
        return f"{harnais}:{trouve['nom']}"

    def modele_pour(self, harnais: str, famille: str, exclure: set[str] | None = None) -> str:
        """Modèle d'une famille chez ce harnais : celui de la première réserve non épuisée (INV-QUOTA-1)."""
        conf = self.m.config.harnais.get(harnais) or {}
        excl = exclure or set()
        for x in self.pools(harnais):
            cle = f"{harnais}:{x['nom']}"
            if cle not in excl and not self._epuise_cle(cle) and (m := (x.get("familles") or {}).get(famille)):
                return str(m)
        return str((conf.get("familles") or {}).get(famille, ""))

    def noter(self, harnais: str, motif: str, modele: str = "") -> None:
        now = dt.datetime.now()
        jusqua = echecs.heure_reprise(motif, now) or now + dt.timedelta(seconds=SANS_HEURE_S)
        self.epuises[self.cle(harnais, modele)] = jusqua.isoformat(timespec="seconds")
        self._sauver()

    def epuise(self, harnais: str) -> bool:
        """Harnais inutilisable : son compte (ou toutes ses réserves) épuisé."""
        pools = self.pools(harnais)
        if pools:
            return all(self._epuise_cle(f"{harnais}:{x['nom']}") for x in pools)
        return self._epuise_cle(harnais)

    def _epuise_cle(self, cle: str) -> bool:
        a = self.epuises.get(cle)
        try:
            if a and dt.datetime.fromisoformat(a) > dt.datetime.now():
                return True
        except ValueError:
            pass
        if a:
            self.epuises.pop(cle, None)
            self._sauver()
        return False

    def _sauver(self) -> None:
        try:
            self.fichier.parent.mkdir(parents=True, exist_ok=True)
            fiches.ecrire_atomique(self.fichier, json.dumps(self.epuises))
        except OSError as e:
            log.warning("quotas non persistés : %s", e)

    def echeance(self, ident: str) -> tuple[str, dt.datetime] | None:
        """Tâche déplacée par un quota (`harnais_origine`) : ce moteur de départ et l'heure où son crédit
        revient, maintenant s'il est déjà revenu. None sinon, et pour une routine, dont la prochaine échéance
        est le nouvel essai (INV-QUOTA-1)."""
        try:
            fm = self.m.vault.tache(ident).fm
        except Exception:  # noqa: BLE001 — tâche disparue : rien à attendre
            return None
        origine = str(fm.get("harnais_origine") or "")
        if not origine or fm.get("nature") == "routine":
            return None
        cles = [f"{origine}:{x['nom']}" for x in self.pools(origine)] or [origine]
        fins = [dt.datetime.fromisoformat(self.epuises[c]) for c in cles if self._epuise_cle(c)] \
            if self.epuise(origine) else []
        return origine, min(fins, default=dt.datetime.now())

    def public(self) -> dict[str, str]:
        """Comptes épuisés et heure de reprise (jauge de l'interface)."""
        return {h: a for h, a in list(self.epuises.items()) if self._epuise_cle(h)}

    def _libre(self, h: str, exclure: set[str]) -> bool:
        pools = self.pools(h)
        if pools:
            return h not in exclure and any(f"{h}:{x['nom']}" not in exclure
                                            and not self._epuise_cle(f"{h}:{x['nom']}") for x in pools)
        return h not in exclure and not self.epuise(h)

    # --- secours ---------------------------------------------------------------------------
    def secours(self, famille: str, exclure: set[str]) -> tuple[str, str] | None:
        """Meilleur autre moteur : crédits de la famille d'abord, le moins tendu en tête (INV-ECO-1)."""
        cfg = self.m.config
        ordre = [*cfg.credits.get(famille, []), *cfg.harnais]
        eco = self.m.economie
        vus = [h for i, h in enumerate(ordre) if h not in ordre[:i] and h in self.m.registre
               and h in cfg.harnais and self._libre(h, exclure)
               and not self.m.roles.disponible(h)]
        if not vus:
            return None
        tensions = {h: eco.tension(h) for h in vus}
        # INV-ECO-2 : sans donnée de quota pour le premier secours configuré (`[credits]`),
        # on garde l'ordre déclaré au lieu de le faire passer derrière un secours dont le quota est lu.
        if tensions[vus[0]] is not None:
            mesures = [h for h in vus if tensions[h] is not None]
            h = min(mesures, key=lambda h: tensions[h][0])
        else:
            h = vus[0]
        return h, self.modele_pour(h, famille, exclure)

    # --- retour au harnais de départ (et descente préventive) -------------------------------
    def retour(self, ident: str):
        """Début d'un tour : une tâche non imposée descend d'emblée si son harnais courant est déjà su
        épuisé, et remonte vers son harnais de départ dès qu'un échelon amont a retrouvé son crédit
        (ex. codex -> agy à +5 h, puis -> claude samedi 16 h, INV-QUOTA-1). Un choix à la main l'emporte."""
        t = self.m.vault.tache(ident)
        origine = str(t.fm.get("harnais_origine") or "")
        actuel = str(t.fm.get("harnais") or self.m.config.moteur.harnais_defaut)
        impose_ = economie.impose(t.fm) or bool(t.fm.get("modele"))
        if not impose_ and self.m.config.economie.quota_bascule and self.epuise(actuel):
            famille = self.m.economie.decider(t).famille or self.m.config.economie.famille_defaut
            if choix := self.secours(famille, {actuel}):
                vers, _ = choix
                maj = sessions.changement(t, self.m.sessions, vers, None, self.m.config.moteur.harnais_defaut)
                maj.update(moteur_impose=None, harnais_origine=origine or actuel,
                           moteur_motif=f"bascule préventive sur quota épuisé : {actuel} -> {vers}")
                self.m.vault.modifier(ident, maj)
                return self.m.vault.tache(ident)
        if not origine:
            return t
        if economie.impose(t.fm) or origine == actuel:
            self.m.vault.modifier(ident, {"harnais_origine": None})
            return self.m.vault.tache(ident)
        famille = self.m.economie.decider(t).famille or self.m.config.economie.famille_defaut
        echelons = list(dict.fromkeys([origine, *self.m.config.credits.get(famille, [])]))
        amont = echelons[:echelons.index(actuel)] if actuel in echelons else [origine]
        cible = next((h for h in amont if h in self.m.registre and not self.epuise(h)
                      and self.m.roles.installe(h)), None)
        if not cible:
            return t
        maj = sessions.changement(t, self.m.sessions, cible, None, self.m.config.moteur.harnais_defaut)
        maj.update(moteur_impose=None, harnais_origine=None if cible == origine else origine,
                   moteur_motif=f"retour sur {cible} : quota rétabli ({actuel} -> {cible})")
        self.m.vault.modifier(ident, maj)
        log.warning("retour sur %s de %s : %s -> %s", cible, ident, actuel, cible)
        return self.m.vault.tache(ident)

    # --- bascule d'un tour de tâche ----------------------------------------------------------
    def basculer(self, ident: str, envoi, erreur: str | None, nom: str, arrete: bool, modele_tour: str = "") -> bool:
        """Fin d'un tour de tâche : sur quota épuisé ou harnais absent du poste d'un moteur non imposé,
        relance unique ailleurs."""
        absent = bool(erreur) and echecs.est_introuvable(erreur)
        if arrete or not erreur or not (absent or echecs.est_quota(erreur)):
            if erreur and not arrete and self.echeance(ident):
                # INV-QUOTA-1 : un remplaçant en échec reste « essayé », sinon les relances ne finiraient jamais.
                # Le harnais entier : en échec hors quota, une autre de ses réserves ne ferait pas mieux.
                self.essais.setdefault(ident, set()).update((nom, self.cle(nom, modele_tour)))
            else:
                self.essais.pop(ident, None)  # tour abouti ou autre échec : nouvelle chance au prochain quota
            return False
        if envoi.role not in ("", "tache"):
            return False
        if not absent:
            self.noter(nom, erreur, modele_tour)  # un harnais absent n'a pas de quota : `secours` l'écarte (disponible)
        essais = self.essais.setdefault(ident, set())
        essais.add(self.cle(nom, modele_tour))  # réserve épuisée écartée par `epuise`, pas le harnais entier
        try:
            t = self.m.vault.tache(ident)
        except Exception:  # noqa: BLE001 — tâche disparue : rien à relancer
            return False
        # Un modèle posé à la création (assistant Telegram, sous-tâche) n'impose rien à un harnais absent :
        # rien n'y tournera jamais ; seule la case « moteur imposé » retient (INV-MOTEUR-1).
        pose = str(t.fm.get("modele") or "")
        if (not self.m.config.economie.quota_bascule or self.m.ferme or economie.impose(t.fm)
                or (pose and not absent)):
            return False  # INV-QUOTA-1 : moteur imposé → attente de la reprise (INV-EXEC-10)
        familles = self.m.config.harnais.get(nom, {}).get("familles") or {}
        famille = (next((f for f, m in familles.items() if str(m) == pose), "") if pose else "") \
            or self.m.economie.decider(t).famille or self.m.config.economie.famille_defaut
        if not (choix := self.secours(famille, essais)):
            return False
        vers, modele = choix
        # Modèle laissé au curseur (`None`) : un modèle écrit vaudrait « posé à la main » ; sauf s'il
        # l'était déjà : il suit alors la famille sur le secours.
        maj = sessions.changement(t, self.m.sessions, vers, (modele or "") if pose else None,
                                  self.m.config.moteur.harnais_defaut)
        maj["moteur_impose"] = None  # bascule automatique : le curseur garde la main
        if not absent:  # INV-QUOTA-1 : harnais de départ retenu pour y revenir à la reprise du quota
            maj["harnais_origine"] = str(t.fm.get("harnais_origine") or "") or nom
        motif = "harnais non installé" if absent else "quota épuisé"
        maj["moteur_motif"] = f"bascule sur {motif} : {nom} -> {vers}"
        self.m.vault.modifier(ident, maj)
        self.m.annuler_reveil(ident)
        sur = f"{vers} ({modele})" if modele else vers
        action = langues.t("serveur.quota.relance_absent", sur=sur) if absent \
            else langues.t("serveur.quota.relance", sur=sur)
        journal = langues.t("serveur.quota.journal_absent", message=echecs.message(erreur), sur=sur) if absent \
            else langues.t("serveur.quota.journal", message=echecs.message(erreur), sur=sur)
        self.m._journaliser_echec(ident, erreur, journal)
        self.m.incidents.noter(ident, nom, erreur, action)
        self.m.files[ident].appendleft(replace(envoi, harnais=None, modele=None))
        self.m.publier("arbre")
        log.warning("bascule sur %s de %s : %s -> %s", motif, ident, nom, vers)
        return True
